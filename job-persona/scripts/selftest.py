#!/usr/bin/env python3
"""selftest —— job-persona 断言式自测,必须全绿

不依赖网络/浏览器;全程用 JOB_PERSONA_DIR 临时目录,绝不碰真实档案
~/.job-persona/profile.json。改动 persona.py / SKILL.md / reply-playbook.md
后必须跑本文件并补对应断言。
"""
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PERSONA = os.path.join(HERE, "persona.py")
PLAYBOOK = os.path.join(HERE, "..", "references", "reply-playbook.md")
SKILL = os.path.join(HERE, "..", "SKILL.md")

FAILS = []
PASSED = 0


def check(name, cond):
    global PASSED
    print(("  ✓ " if cond else "  ✗ ") + name)
    if cond:
        PASSED += 1
    else:
        FAILS.append(name)


def run(args, stdin=None, persona_dir=None):
    env = dict(os.environ)
    env.pop("JOB_PERSONA_DIR", None)
    if persona_dir:
        env["JOB_PERSONA_DIR"] = persona_dir
    r = subprocess.run([sys.executable, PERSONA] + args,
                       input=stdin, capture_output=True, text=True, env=env)
    return r


def put(obj, persona_dir):
    return run(["put"], stdin=json.dumps(obj, ensure_ascii=False), persona_dir=persona_dir)


def main():
    print("== 源码断言(不跑脚本) ==")
    src = open(PERSONA, encoding="utf-8").read()
    for key in ["industries", "company", "work_style", "career_goal",
                "red_lines", "contact_window", "search_keywords", "salary_note"]:
        check(f"DEFAULT 含新维度键 {key}", f'"{key}"' in src)
    check("summary 键列表含 search_keywords",
          '"red_lines", "contact_window", "search_keywords"' in src)
    check("pref_missing 存在且独立口径", "def pref_missing" in src)
    pb = open(PLAYBOOK, encoding="utf-8").read()
    check("playbook 有「缺维度不编造」规则", "缺维度不编造" in pb)
    check("playbook 字段表含新维度", "work_style" in pb and "red_lines" in pb)
    sk = open(SKILL, encoding="utf-8").read()
    check("SKILL 登记问卷节", "偏好采集问卷" in sk)
    check("SKILL 登记关键词分析节", "简历搜索关键词分析" in sk)
    check("SKILL 登记新 CLI(prefs-missing/keywords)",
          "prefs-missing" in sk and "keywords" in sk)
    check("SKILL 含个人信息红线", "不进 git" in sk or "不公开发布" in sk)

    print("== 空档案(空临时目录) ==")
    with tempfile.TemporaryDirectory() as d:
        r = run(["completeness"], persona_dir=d)
        j = json.loads(r.stdout)
        check("空档案 complete=false,三要素缺",
              j["complete"] is False and len(j["missing"]) == 3)
        check("空档案 prefs_missing=12 项(11 偏好+contact_policy 未确认)",
              len(j["prefs_missing"]) == 12)
        r = run(["prefs-missing"], persona_dir=d)
        j2 = json.loads(r.stdout)
        check("prefs-missing 输出 core_missing=三要素", len(j2["core_missing"]) == 3)
        r = run(["keywords"], persona_dir=d)
        kw = json.loads(r.stdout)
        check("空档案 keywords.words=[] 且 confirmed=false",
              kw["words"] == [] and kw["confirmed"] is False)

    print("== put 新维度 → get/summary/prefs-missing 回读 ==")
    with tempfile.TemporaryDirectory() as d:
        full = {
            "background": "5年AI产品经理", "tone": "直接、礼貌",
            "voice_samples": ["您好,我对这个岗位很感兴趣"],
            "expect": {"roles": ["AI产品经理"], "cities": ["上海"],
                       "salary": "15-20K", "salary_note": "×13薪"},
            "status": "在职看机会", "arrive": "一个月内",
            "industries": {"liked": ["AI"], "excluded": ["房产中介"]},
            "company": {"size": "大厂", "stage": "", "nature": ""},
            "work_style": {"weekend": "必须双休", "overtime": "接受适度",
                           "remote": "坐班优先", "travel": "接受短期出差"},
            "career_goal": "一年内深耕AI产品落地",
            "red_lines": ["单休", "无社保"],
            "contact_window": "工作日18:30后",
            "search_keywords": {"words": ["AI产品经理", "产品经理"],
                                "source": "resume-analysis", "confirmed": True,
                                "note": ""},
            "contact_policy": {"granted": ["简历", "微信"], "require_match": True,
                               "confirmed": True, "note": ""},
        }
        put(full, d)
        j = json.loads(run(["get"], persona_dir=d).stdout)
        check("get 回读 industries 一致",
              j["industries"] == full["industries"])
        check("get 回读 work_style 一致", j["work_style"] == full["work_style"])
        check("get 回读 expect.salary_note", j["expect"]["salary_note"] == "×13薪")
        check("get 回读 search_keywords 一致",
              j["search_keywords"] == full["search_keywords"])
        s = json.loads(run(["summary"], persona_dir=d).stdout)
        check("summary 含全部新维度键",
              all(k in s for k in ["industries", "company", "work_style",
                                   "career_goal", "red_lines",
                                   "contact_window", "search_keywords"]))
        check("summary 不含 resume_text", "resume_text" not in s)
        c = json.loads(run(["completeness"], persona_dir=d).stdout)
        check("三要素齐 → complete=true", c["complete"] is True)
        check("偏好齐 → prefs_missing=[]", c["prefs_missing"] == [])
        cp = json.loads(run(["contact-policy"], persona_dir=d).stdout)
        check("contact-policy:确认后 granted 生效、手机号未勾",
              cp["grant_effective"] == {"简历": True, "微信": True, "手机号": False}
              and cp["confirmed"] is True)
        kw = json.loads(run(["keywords"], persona_dir=d).stdout)
        check("keywords 输出确认后的词集", kw["words"][0] == "AI产品经理"
              and kw["confirmed"] is True)

    print("== 口径分离:三要素齐而偏好空 ==")
    with tempfile.TemporaryDirectory() as d:
        put({"background": "x", "tone": "y", "voice_samples": ["z"]}, d)
        c = json.loads(run(["completeness"], persona_dir=d).stdout)
        check("complete=true 且 prefs_missing 非空",
              c["complete"] is True and len(c["prefs_missing"]) == 12)

    print("== 老档案兼容与嵌套合并 ==")
    with tempfile.TemporaryDirectory() as d:
        put({"name": "孙先生", "expect": {"roles": ["猎头顾问"]},
             "background": "b"}, d)
        j = json.loads(run(["get"], persona_dir=d).stdout)
        check("老档案读入不报错,既有字段保留",
              j["name"] == "孙先生" and j["expect"]["roles"] == ["猎头顾问"])
        check("老档案新维度补默认空值",
              j["search_keywords"]["words"] == [] and j["work_style"]["weekend"] == "")
        put({"work_style": {"overtime": "不接受常态化加班"}}, d)
        j = json.loads(run(["get"], persona_dir=d).stdout)
        check("嵌套 dict 局部 put 不丢兄弟键",
              j["work_style"]["overtime"] == "不接受常态化加班"
              and j["work_style"]["weekend"] == "")
        put({"search_keywords": {"words": ["产品运营"]}}, d)
        j = json.loads(run(["get"], persona_dir=d).stdout)
        check("search_keywords 局部合并保留其余键",
              j["search_keywords"]["words"] == ["产品运营"]
              and j["search_keywords"]["confirmed"] is False)

    print("== set-resume ==")
    with tempfile.TemporaryDirectory() as d:
        r = run(["set-resume"], stdin="简历全文测试", persona_dir=d)
        j = json.loads(run(["get"], persona_dir=d).stdout)
        check("set-resume 写入并回读", j["resume_text"] == "简历全文测试")

        print("== 匹配判定 match-rules v2(jd-gate-matching:宽门×JD严判) ==")

    import persona as pmod  # noqa: E402

    for k in ("title_gate", "gate_combos", "title_exclude", "title_edge",
              "jd_include", "jd_exclude", "salary_floor", "jd_min_hits",
              "confirmed"):
        check(f"DEFAULT.match_rules v2 含 {k}", k in pmod.DEFAULT.get("match_rules", {}))
    check("DEFAULT.jd_min_hits 默认 2",
          pmod.DEFAULT["match_rules"]["jd_min_hits"] == 2)
    check("DEFAULT 不含 v1 老键(title_include/title_combos)",
          "title_include" not in pmod.DEFAULT["match_rules"]
          and "title_combos" not in pmod.DEFAULT["match_rules"])

    # v1→v2 迁移:老 title_include/title_combos 的词并入宽门,语境要求移交 JD 层
    _V1 = {"title_include": ["AI产品经理", "提示词工程师"],
           "title_combos": [{"title_any": ["产品经理"], "context_any": ["AI", "智能"]}],
           "jd_include": ["大模型", "AIGC"], "salary_floor": "6000"}
    m1 = pmod._migrate_rules(_V1)
    check("迁移:老键词并入 title_gate 且老键消失",
          "AI产品经理" in m1["title_gate"] and "产品经理" in m1["title_gate"]
          and "title_include" not in m1 and "title_combos" not in m1)
    check("迁移:幂等(再迁一次结果不变)",
          pmod._migrate_rules(m1) == {**m1})
    check("迁移:jd_min_hits 补默认 2", m1["jd_min_hits"] == 2)
    F = pmod.match_eval
    v, _ = F("产品经理", "9-14K", "负责大模型与AIGC智能体产品", "", rules=_V1)
    check("v1 规则直接调 match_eval 也走新语义(迁移后宽门+JD≥2→通过)",
          v == "pass")
    v, r = F("产品经理", "9-14K", "", "", rules=_V1)
    check("v1 规则:无 JD → 边缘待采样(语境要求已取消)", v == "edge" and "待采样" in r)

    _RULES = {
        "title_gate": ["AI产品经理", "产品经理", "新媒体运营", "猎头顾问"],
        "gate_combos": [],
        "title_exclude": ["校招", "应届", "保险"],
        "title_edge": ["总监", "首席"],
        "jd_include": ["大模型", "AIGC", "智能体", "用户增长", "私域"],
        "jd_exclude": ["单休", "无社保"],
        "salary_floor": "6000",
        "jd_min_hits": 2,
    }
    for name, args, want, frag in [
        ("2027校招岗→排除层最优先", ("数字化产品经理（2027校招）", "1.2-1.5万", "", ""), "exclude", None),
        ("宽门命中+JD≥2信号→通过", ("新媒体运营", "6-10K", "负责用户增长与私域运营", ""), "pass", None),
        ("宽门命中+JD仅1信号→边缘", ("新媒体运营", "6-10K", "负责用户增长", ""), "edge", "信号不足"),
        ("宽门命中+JD零信号→边缘", ("新媒体运营", "6-10K", "负责日常事务处理", ""), "edge", "无强信号"),
        ("宽门命中但无JD→边缘待采样", ("产品经理", "9-14K", "", ""), "edge", "待采样"),
        ("宽门命中+JD红旗→排除", ("AI产品经理", "9-14K", "本岗位单休", ""), "exclude", None),
        ("公司名命中保险→排除", ("寿渠产品经理", "1-1.5万", "", "中国平安人寿保险"), "exclude", None),
        ("薪资低于底线→排除(宽门+JD足额也不行)", ("AI产品经理", "5-8千", "大模型AIGC智能体", ""), "exclude", None),
        ("面议不按薪资排除", ("AI产品经理", "面议", "大模型AIGC智能体", ""), "pass", None),
        ("未过宽门的总监→边缘(JD信号救不了)", ("运营总监", "2-3万·14薪", "用户增长 私域", ""), "edge", "级别词"),
        ("未命中宽门普通岗→边缘", ("机械工程师", "8-12K", "机械设计", ""), "edge", "未命中宽门"),
    ]:
        v, r = F(*args, rules=_RULES)
        check(f"match_eval:{name}({v})",
              v == want and (frag is None or frag in r))
        v, r = F("任意岗", "", "", "", rules={})
        check("无宽门词表→全边缘安全默认", v == "edge" and "安全默认" in r)
        v, r = F("新媒体运营", "6-10K", "负责用户增长", "", rules={**_RULES, "jd_min_hits": 1})
    check("jd_min_hits=1 → 单信号即通过(阈值可调)", v == "pass")
    check("jd_min_hits 脏值回退 2", pmod._jd_min_hits({"jd_min_hits": "x"}) == 2
          and pmod._jd_min_hits({}) == 2)
    v, r = F("新媒体运营", "6-10K", "负责用户增长与私域运营", "", rules=_RULES)
    check("通过理由含「标题词+JD信号」(端到端验收锚点)",
          v == "pass" and "标题「新媒体运营」+JD信号" in r and "+" in r)
    for txt, want in [("9-14K", 9000), ("8000-14000元", 8000), ("1.2-1.5万", 12000),
                      ("8千-1.2万", 8000), ("2-3万·14薪", 20000), ("面议", None), ("", None)]:
        got = pmod._salary_floor_value(txt)
        check(f"薪资解析 {txt!r} → {want}", (None if got is None else int(got)) == want)
    with tempfile.TemporaryDirectory() as d2:
        env2 = dict(os.environ)
        env2["JOB_PERSONA_DIR"] = d2
        r1 = subprocess.run([sys.executable, PERSONA, "match-eval"],
                            input='{"title":"AI产品经理"}', capture_output=True,
                            text=True, env=env2)
        check("空档案 CLI match-eval → 边缘(安全默认)", '"edge"' in r1.stdout)
        r2 = subprocess.run([sys.executable, PERSONA, "match-rules"],
                            capture_output=True, text=True, env=env2)
        check("CLI match-rules 输出 v2 规则 JSON(title_gate/jd_min_hits)",
              '"title_gate"' in r2.stdout and '"jd_min_hits"' in r2.stdout)
        # 档案级迁移:put v1 老键 → match-rules 读出即 v2(r2 是 put 之前的空档案输出)
        put({"match_rules": {"title_include": ["AI产品经理"],
                             "title_combos": [{"title_any": ["运营"],
                                               "context_any": ["用户"]}],
                             "salary_floor": "4000", "confirmed": True}}, d2)
        mr = json.loads(subprocess.run([sys.executable, PERSONA, "match-rules"],
                                       capture_output=True, text=True, env=env2).stdout)
        check("档案级迁移:load 后老键并入 title_gate、jd_min_hits 就位、其余键保留",
              "AI产品经理" in mr["title_gate"] and "运营" in mr["title_gate"]
              and "title_include" not in mr and mr["jd_min_hits"] == 2
              and mr["salary_floor"] == "4000" and mr["confirmed"] is True)

    # ---- contact-policy(2026-09-15:人设多选一次,平台点交换按钮)----
    check("DEFAULT 含 contact_policy 全键(granted/require_match/confirmed/note)",
          all(k in pmod.DEFAULT.get("contact_policy", {})
              for k in ("granted", "require_match", "confirmed", "note")))
    check("contact_policy 在 DICT_KEYS 内(嵌套合并,老档案兼容)",
          "contact_policy" in pmod.DICT_KEYS)
    check("grant_effective:未确认一律 False(保守;显式传参,不读真实档案)",
          not pmod.grant_effective("简历", {"contact_policy": {"confirmed": False,
                                                                "granted": ["简历"]}})
          and not pmod.grant_effective("微信", {"contact_policy": {"confirmed": False,
                                                                    "granted": ["微信"]}}))
    check("grant_effective:确认后按勾选项,非法项忽略",
          pmod.grant_effective("简历", {"contact_policy": {"confirmed": True,
                                                           "granted": ["简历", "外星人"]}})
          and not pmod.grant_effective("手机号", {"contact_policy": {"confirmed": True,
                                                                     "granted": ["简历"]}}))
    check("pref_missing 含 contact_policy 未确认项",
          any("contact_policy" in m for m in pmod.pref_missing(
              {"contact_policy": {"confirmed": False}}))
          and not any("contact_policy" in m for m in pmod.pref_missing(
              {"contact_policy": {"confirmed": True}})))
    with tempfile.TemporaryDirectory() as d3:
        env3 = dict(os.environ)
        env3["JOB_PERSONA_DIR"] = d3
        r3 = subprocess.run([sys.executable, PERSONA, "contact-policy"],
                            capture_output=True, text=True, env=env3)
        check("CLI contact-policy 输出结构(grant_effective 三项+未确认警示)",
              '"grant_effective"' in r3.stdout and '"简历"' in r3.stdout
              and "未确认" in r3.stdout)
    check("档案不存联系方式明文值(DEFAULT 无 wechat/phone 字段)",
          "wechat" not in json.dumps(pmod.DEFAULT) and "phone" not in json.dumps(pmod.DEFAULT))

    print(f"\n通过 {PASSED} / {PASSED + len(FAILS)}")
    if FAILS:
        print("✗ 未通过:")
        for f in FAILS:
            print("  - " + f)
        return 1
    print("全绿 ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
