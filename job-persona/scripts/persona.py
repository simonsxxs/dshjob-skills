#!/usr/bin/env python3
"""persona.py —— 人设档案读写 + CLI(job-persona skill)

profile.json 存的是「求职者本人」的画像:各平台 skill 的自动回复按它拟稿才像本人;
简历全文也落在这里(resume_text),供匹配复核与回复上下文用。
2026-09-14 persona-preferences:扩六组求职偏好维度 + 简历搜索关键词
(search_keywords,各平台搜索/轮换投递的默认关键词真源)。

档案存 ~/.job-persona/profile.json(不放 skill 目录,平台无关共享);
测试可用环境变量 JOB_PERSONA_DIR 改到临时目录,避免污染真实档案。

⚠️ 含个人信息,不进 git,不公开发布。

CLI(平台 skill 跨 skill 调用的唯一入口,不做代码级 import):
  persona.py get             → 完整档案 JSON(含 resume_text)
  persona.py summary         → 人设摘要 JSON(不含 resume_text;含全部偏好维度+搜索关键词)
  persona.py completeness    → {"complete","missing","prefs_missing","has_resume","path"}
                               complete 只看三要素(background/voice_samples/tone);
                               prefs_missing 是偏好维度缺项,独立口径,不影响 complete
  persona.py prefs-missing   → {"prefs_missing":[...],"core_missing":[...]}
  persona.py match-rules      → 匹配规则词表 v2 {title_gate,gate_combos,jd_include,
                                jd_exclude,title_exclude,title_edge,salary_floor,
                                jd_min_hits,...}(标题宽门×JD严判,jd-gate-matching)
  persona.py match-eval       → stdin {"title","salary","jd","company"} → {"verdict","reason"}
                                (verdict ∈ pass|edge|exclude;平台 skill 采集/投递判定用)
  persona.py keywords        → 搜索关键词集 {"words":[...],"source":"","confirmed":bool,"note":""}
  persona.py contact-policy  → 联系资料授予偏好 {granted,require_match,confirmed,
                                grant_effective{简历,微信,手机号},unconfirmed_note}
                                (contact-policy:人设多选确认一次,全平台遵循;
                                授予动作=平台点交换按钮,档案不存联系方式明文)
  persona.py set-resume      → stdin 读简历全文,写入 resume_text;stdout {"ok":true}
  persona.py put             → stdin 读档案 JSON(可只传部分字段,嵌套 dict 就地合并)写回
"""

import copy
import json
import os
import re
import sys

DATA_DIR = os.path.expanduser(os.environ.get("JOB_PERSONA_DIR") or "~/.job-persona")
PROFILE_PATH = os.path.join(DATA_DIR, "profile.json")

DEFAULT = {
    "name": "",            # 姓名称呼(HR 怎么称呼你)
    "background": "",      # 身份背景一句话(如:5年AI产品经理,做过外呼机器人)
    "years": "",           # 工作年限
    "skills": [],          # 核心技能
    "highlights": [],      # 项目/经历亮点(回复时可引用)
    # ---- A 求职方向 ----
    "expect": {
        "roles": [],       # 期望岗位(如:AI产品经理/产品运营,可多个)
        "cities": [],      # 期望城市(可多个)
        "salary": "",      # 期望薪资口径(如:15-20K,可谈)
        "salary_note": "", # 薪酬补充说明(如:×13薪含绩效;当前薪资不主动说)
    },
    "industries": {"liked": [], "excluded": []},
    # 行业偏好/排除(如 liked:AI/SaaS;excluded:房产中介/培训销售)
    "company": {"size": "", "stage": "", "nature": ""},
    # 公司偏好:规模(大厂/中小皆可)/阶段(成熟/创业)/性质(国企/外企/民营不限)
    # ---- B 薪酬到岗(expect.salary 见上)----
    "status": "",          # 在职状态(在职看机会/离职随时到岗)
    "arrive": "",          # 到岗时间(如:两周内/随时/一个月)
    # ---- C 工作方式 ----
    "work_style": {
        "weekend": "",     # 双休要求(必须双休/可接受大小周/不限)
        "overtime": "",    # 加班接受度(接受适度加班/不接受常态化加班)
        "remote": "",      # 远程/坐班(可远程/坐班优先/都可)
        "travel": "",      # 出差接受度(接受短期出差/不接受出差)
    },
    # ---- D 职业叙事 ----
    "career_goal": "",     # 短期职业目标一句话(如:一年内深耕AI产品落地)
    "qa": [],              # 常见问答 [{"q":"为什么离职","a":"..."}]
    "never_say": [],       # 禁区:不承诺/不说的事(如不承诺具体薪资数字)
    # ---- E 雷区 ----
    "red_lines": [],       # 绝不接受的条件(如:单休/无社保/纯电销岗)
    # ---- F 沟通 ----
    "contact_window": "",  # 方便接电话/面试的时间窗(如:工作日12:00-13:00、18:30后)
    # ---- 搜索关键词(各平台搜索/轮换投递的默认真源)----
    "search_keywords": {
        "words": [],       # 有序关键词(轮换顺序即此顺序;词1投完切词2)
        "source": "",      # 来源:resume-analysis(简历分析)/user(用户补充)/resume-analysis+user
        "confirmed": False,# 用户是否确认过(默认用分析结果,确认后 confirmed=true)
        "note": "",        # 备注(排除词、某平台特化调整等)
    },
    # ---- 匹配规则(match-rules v2,jd-gate-matching 2026-09-15:标题宽进细拆
    #      + JD 严判把关;人设定规则、平台只执行)----
    "match_rules": {
        "title_gate": [],      # 标题宽门词(拆细):命中即进 JD 判定,不再直接通过
        "gate_combos": [],     # 特例组合 [{"title_any":[...],"context_any":[...]}]
                               # (默认空;常规语境判断已移交 JD 层)
        "title_exclude": [],   # 岗位名(或公司名)命中即排除
        "title_edge": [],      # 级别词(总监/首席/专家;未过宽门的)标边缘不自动投
        "jd_include": [],      # JD 强信号(命中数 ≥ jd_min_hits 才通过)
        "jd_exclude": [],      # JD 红旗词,命中即排除
        "salary_floor": "",    # 薪资下限底线(元/月,如 "6000";面议/解析失败不排除)
        "jd_min_hits": 2,      # JD 通过阈值(强信号命中数;默认 2,可调 1 更宽松)
        "confirmed": False,    # 用户是否确认过词表
        "note": "",
    },
    # ---- 联系资料授予(contact-policy,2026-09-15:人设多选一次,平台点按钮)----
    # 授予动作 = 点击各平台自带的交换按钮(如智联索要简历卡「同意」),
    # 联系方式内容由平台账号资料自带 —— 本档案不存微信号/手机号明文。
    "contact_policy": {
        "granted": [],         # 已确认可自动点交换按钮的资料项(多选):
                               # 取值 ∈ {"简历","微信","手机号"} 的子集
        "require_match": True, # 自动给仅限关联岗位「匹配状态==通过」
        "confirmed": False,    # 人设阶段多选确认过才 true(确认只做一次,
                               # 运行期不再逐条人工确认)
        "note": "",
    },
    # ---- 像本人三要素(complete 口径只看这三项)----
    "tone": "",            # 语气风格(如:直接、礼貌、不绕弯)
    "voice_samples": [],   # 本人话术示例 3~5 条(像本人的关键素材)
    "resume_text": "",     # 简历全文(本地文件或平台在线简历抓取)
}

# 嵌套 dict 字段:put/load 就地合并,不整段覆盖(老档案/局部更新不丢兄弟键)
DICT_KEYS = tuple(k for k, v in DEFAULT.items() if isinstance(v, dict))


def _merge(p, got):
    for k, v in got.items():
        if k in DICT_KEYS and isinstance(v, dict) and isinstance(p.get(k), dict):
            p[k].update(v)
        else:
            p[k] = v


def load():
    """读 profile.json,缺文件/缺字段用 DEFAULT 补齐(嵌套 dict 逐键合并)。
    match_rules 老键(v1)读取时就地迁移为 v2(见 _migrate_rules)。"""
    p = copy.deepcopy(DEFAULT)
    try:
        with open(PROFILE_PATH, encoding="utf-8") as f:
            got = json.load(f)
        _merge(p, got)
    except FileNotFoundError:
        pass
    except json.JSONDecodeError as e:
        raise SystemExit(f"✗ profile.json 不是合法 JSON: {e}")
    p["match_rules"] = _migrate_rules(p.get("match_rules") or {})
    return p


def save(p):
    # 写回前同样做 v1→v2 迁移:put 落盘后档案即纯 v2,老键不再残留
    p = dict(p)
    p["match_rules"] = _migrate_rules(p.get("match_rules") or {})
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(PROFILE_PATH, "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=2)


def set_resume_text(text):
    p = load()
    p["resume_text"] = text
    save(p)


def completeness(p=None):
    """返回 (是否可用, 缺项清单)。「可用」= 三要素齐,足以让回复像本人。"""
    p = p or load()
    missing = []
    if not p.get("background"):
        missing.append("background(身份背景)")
    if not p.get("voice_samples"):
        missing.append("voice_samples(本人话术示例)")
    if not p.get("tone"):
        missing.append("tone(语气风格)")
    return (not missing), missing


def pref_missing(p=None):
    """偏好维度缺项清单(独立口径,不影响 complete 布尔)。
    嵌套 dict 任一子键非空即算该维度已采集;列表非空/字符串非空即算有。"""
    p = p or load()
    ex = p.get("expect") or {}
    checks = [
        ("expect.roles(期望岗位)", ex.get("roles")),
        ("expect.cities(期望城市)", ex.get("cities")),
        ("expect.salary(期望薪资口径)", ex.get("salary")),
        ("status(在职状态)", p.get("status")),
        ("arrive(到岗时间)", p.get("arrive")),
        ("industries(行业偏好/排除)", p.get("industries")),
        ("company(公司偏好:规模/阶段/性质)", p.get("company")),
        ("work_style(工作方式:双休/加班/远程/出差)", p.get("work_style")),
        ("career_goal(短期职业目标)", p.get("career_goal")),
        ("red_lines(雷区:绝不接受)", p.get("red_lines")),
        ("contact_window(方便面试/通话时间)", p.get("contact_window")),
    ]
    out = []
    for label, val in checks:
        if isinstance(val, dict):
            if not any(val.values()):
                out.append(label)
        elif isinstance(val, list):
            if not val:
                out.append(label)
        elif not val:
            out.append(label)
    cp = p.get("contact_policy") or {}
    if not cp.get("confirmed"):
        out.append("contact_policy(联系资料授予多选未确认:简历/微信/手机号)")
    return out


def persona_summary(p=None):
    """prepare 用的人设摘要(不含 resume_text 全文,避免上下文爆炸)。"""
    p = p or load()
    return {k: p.get(k) for k in
            ("name", "background", "years", "skills", "highlights",
             "expect", "status", "arrive", "tone", "voice_samples",
             "qa", "never_say",
             "industries", "company", "work_style", "career_goal",
             "red_lines", "contact_window", "search_keywords")}


# ---------- 匹配判定(match-rules v2:纯函数,平台 skill 经 CLI 调用) ----------

_SAL_NUM = r"(\d+(?:\.\d+)?)"


def _salary_floor_value(s):
    """薪资字符串 → 区间下限(元/月,float)。识别 9-14K/9000-14000元/1.2-1.5万/
    8千-1.2万/2-3万·14薪 等形态;面议/空/解析失败返回 None(不按薪资排除)。"""
    s = (s or "").strip()
    if not s or "面议" in s:
        return None
    main_part = s.split("·")[0]
    # 取第一个数字 × 串内出现的单位(区间下限;单位常只标在第二个数上,如 9-14K)
    m_unit = re.search(r"(k|K|千|万|元)", main_part)
    m_num = re.search(_SAL_NUM, main_part)
    if m_num and m_unit:
        mult = {"k": 1000, "K": 1000, "千": 1000, "万": 10000, "元": 1}[m_unit.group(1)]
        return float(m_num.group(1)) * mult
    if m_num:
        v = float(m_num.group(1))
        return v if v >= 1000 else v * 1000   # 纯数字:>=1000 视为元,否则视为 K
    return None


def _migrate_rules(r):
    """match_rules v1 → v2 迁移(jd-gate-matching):老 title_include/title_combos
    的 title_any 词并入 title_gate(组合的语境要求取消——语境判断移交 JD 层);
    补 jd_min_hits 默认 2。幂等;load/match_eval 共用,put 写回后以新键为准。"""
    r = dict(r or {})
    gate = [str(w) for w in (r.get("title_gate") or [])]
    old_inc = r.get("title_include")
    old_combos = r.get("title_combos")
    if old_inc is not None or old_combos is not None:
        r.pop("title_include", None)
        r.pop("title_combos", None)
        for w in (old_inc or []):
            if str(w) not in gate:
                gate.append(str(w))
        for combo in (old_combos or []):
            for w in (combo.get("title_any") or []):
                if str(w) not in gate:
                    gate.append(str(w))
        r["title_gate"] = gate
    if not r.get("jd_min_hits"):
        r["jd_min_hits"] = DEFAULT["match_rules"]["jd_min_hits"]
    return r


def _jd_min_hits(r):
    try:
        return max(1, int(r.get("jd_min_hits") or 2))
    except (TypeError, ValueError):
        return 2


def match_eval(title, salary, jd="", company="", rules=None):
    """标题宽门 × JD 严判(jd-gate-matching)→ (verdict, reason)。

    verdict ∈ pass|edge|exclude。顺序:
      exclude:title_exclude(匹配标题或公司名)/jd_exclude 命中,或薪资下限<底线
      gate   :标题命中 title_gate 任一词(或 gate_combos 组合)→ JD 严判:
               无 JD → edge「待采样」(下轮 collect 优先补采,永不自动投);
               jd_include 命中 ≥ jd_min_hits → pass(理由=标题词+JD信号);
               不足 → edge(信号不足/无强信号)
      edge   :title_edge 级别词(未过宽门的标题)/其余无命中;
               无宽门词表 → 全边缘(安全默认,不乱投)
    词匹配为子串包含,大小写不敏感。"""
    r = _migrate_rules(rules if rules is not None
                       else (load().get("match_rules") or {}))
    title = (title or "").strip()
    jd = (jd or "").strip()
    tl, jdl = title.lower(), jd.lower()
    # 公司名并入排除/边缘的匹配面(如"平安人寿保险"命中保险词),不影响投递词判定
    tel_co = (title + " " + (company or "")).lower()

    def hits(words, text):
        return [str(w) for w in (words or []) if str(w).lower() in text]

    h = hits(r.get("title_exclude"), tel_co)
    if h:
        return "exclude", f"标题/公司命中排除词「{h[0]}」"
    hj = hits(r.get("jd_exclude"), jdl)
    if hj:
        return "exclude", f"JD命中红旗词「{hj[0]}」"
    floor = _salary_floor_value(r.get("salary_floor") or "")
    sv = _salary_floor_value(salary)
    if floor and sv is not None and sv < floor:
        return "exclude", f"薪资下限{int(sv)}元<底线{int(floor)}元"

    g = hits(r.get("title_gate"), tl)
    if not g:
        for combo in (r.get("gate_combos") or []):
            ha, hc = hits(combo.get("title_any"), tl), hits(combo.get("context_any"), tl)
            if ha and hc:
                g = ha
                break
    if g:
        if not jd:
            return "edge", f"标题命中「{g[0]}」,待采样JD"
        strong = hits(r.get("jd_include"), jdl)
        min_hits = _jd_min_hits(r)
        if len(strong) >= min_hits:
            return "pass", f"标题「{g[0]}」+JD信号" + "+".join(strong[:3])
        if strong:
            return ("edge", f"标题「{g[0]}」命中,JD信号不足"
                    f"({len(strong)}/{min_hits}:{'+'.join(strong[:2])})")
        return "edge", f"标题「{g[0]}」命中,JD无强信号"
    he = hits(r.get("title_edge"), tl)
    if he:
        return "edge", f"级别词「{he[0]}」需确认"
    if not r.get("title_gate"):
        return "edge", "人设无宽门词表(安全默认)"
    return "edge", "标题未命中宽门,待确认"


# ---------- 联系资料授予(contact-policy:平台 skill 经 CLI 读取) ----------

GRANT_ITEMS = ("简历", "微信", "手机号")


def grant_effective(item, p=None):
    """contact-policy:某资料项当前是否允许自动授予(点平台交换按钮)。

    需同时满足:偏好已多选确认(confirmed)且 item 在 granted 内;
    非法项/未确认一律 False(=该次索要待人工)。require_match 由平台侧
    在执行前另查关联岗位「匹配状态」(人设不持有岗位数据,职责分离)。"""
    p = p or load()
    cp = p.get("contact_policy") or {}
    if not cp.get("confirmed"):
        return False
    return item in (cp.get("granted") or [])


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "get":
        print(json.dumps(load(), ensure_ascii=False, indent=1))
    elif cmd == "summary":
        print(json.dumps(persona_summary(), ensure_ascii=False, indent=1))
    elif cmd == "completeness":
        ok, missing = completeness()
        print(json.dumps({"complete": ok, "missing": missing,
                          "prefs_missing": pref_missing(),
                          "has_resume": bool(load().get("resume_text")),
                          "path": PROFILE_PATH}, ensure_ascii=False, indent=1))
    elif cmd == "prefs-missing":
        core_ok, core_missing = completeness()
        print(json.dumps({"prefs_missing": pref_missing(),
                          "core_missing": core_missing}, ensure_ascii=False, indent=1))
    elif cmd == "match-rules":
        print(json.dumps(load().get("match_rules"), ensure_ascii=False, indent=1))
    elif cmd == "contact-policy":
        cp = load().get("contact_policy") or {}
        granted = [g for g in (cp.get("granted") or []) if g in GRANT_ITEMS]
        print(json.dumps({
            "granted": granted,
            "require_match": bool(cp.get("require_match", True)),
            "confirmed": bool(cp.get("confirmed")),
            "grant_effective": {it: grant_effective(it) for it in GRANT_ITEMS},
            "unconfirmed_note": "" if cp.get("confirmed")
                else "偏好未确认:一切索要按待人工;人设阶段多选确认后,"
                     "自动授予=勾选项×匹配通过×真发双闸门",
        }, ensure_ascii=False, indent=1))
    elif cmd == "match-eval":
        job = json.load(sys.stdin)
        v, reason = match_eval(job.get("title", ""), job.get("salary", ""),
                               job.get("jd", ""), job.get("company", ""))
        print(json.dumps({"verdict": v, "reason": reason}, ensure_ascii=False))
    elif cmd == "keywords":
        print(json.dumps(load().get("search_keywords"), ensure_ascii=False, indent=1))
    elif cmd == "set-resume":
        set_resume_text(sys.stdin.read())
        print(json.dumps({"ok": True}))
    elif cmd == "put":
        got = json.load(sys.stdin)
        p = load()
        _merge(p, got)
        save(p)
        print(json.dumps({"ok": True}))
    else:
        sys.stderr.write(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
