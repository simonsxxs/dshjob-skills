#!/usr/bin/env python3
"""collect.py —— 智联搜索采集(2026-09-14,zhilian-hunter-v1)

链路(全部为勘测实证结构,见 references/zhilian-survey-2026-09-13.md):
  搜索 URL www.zhaopin.com/jobs?kw=<编码>(城市码未知时省略 jl,站点用默认城市)
  → nav --same-tab(单标签复用)→ 熔断检查 + 登录闸门
  → 无限滚动(scroll-load,每屏 20)→ 读 __INITIAL_STATE__.positionList 采集
    (DOM 仅兜底;标题必须 textContent)
  → 标题宽门预筛(jd-gate-matching,2026-09-15):卡片先按人设 title_gate 本地
    预筛,**未命中的卡零点击**;命中者逐个点卡读右栏内联面板 JD(留在列表页
    不跳详情页):real-click 点卡 → 核对面板标题与卡片标题 same_job(防张冠李戴;
    state.selectedJobId 不反映,坑11 已修正)→ 一致才取 .job-detail-panel 文本。
    采样上限 config limits.detail_samples_per_round(=8);读不到 JD 的命中岗落
    「边缘:待采样」+ meta.pending_sample 队列,下轮优先补采
  → store 入总账(platform=zhilian,stage=discovered;查重 platform+公司+岗位)

dry_run 也入账(与 BOSS 一致):采集不是发送,dry_run 只约束「发消息」,
本期本来也没有任何发送能力。

🔴 红线:本脚本只点 .job-card 选详情(浏览性质,内联切换右面板,2026-09-14 晚
实证:点卡 URL 不变、列表不丢),绝不点「先聊聊」「立即投递」、不跳独立详情页。
写屏幕阶段(滚动/点卡)持有 ~/.job-board/browser.lock。

用法:
  collect.py --kw AI产品经理 [--city 徐州] [--screens 3] [--details 2]
  collect.py [--city 徐州]     # 不给 --kw 走多关键词轮换(config 覆盖 > 人设
                              # keywords;词1投完自动切词2,采集 0 新卡×2 轮切词)
"""

import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge  # noqa: E402
import guard  # noqa: E402
import store  # noqa: E402
import zl_parse as zp  # noqa: E402

CARDS_PER_SCREEN = 20   # 勘测实证:每屏 20 张


def _cfg():
    try:
        with open(bridge.CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def fail(msg, shot_path=None):
    if shot_path:
        try:
            bridge.call("screenshot", {"format": "jpeg", "quality": 70, "path": shot_path})
        except SystemExit:
            pass
    raise SystemExit(f"✗ {msg}" + (f"(截图 {shot_path})" if shot_path else ""))


def _persona_script():
    cfg = _cfg()
    return os.path.normpath(os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        (cfg.get("persona") or {}).get("path") or "../job-persona",
        "scripts", "persona.py"))


_MATCH_VMAP = {"pass": "通过", "edge": "边缘", "exclude": "排除"}


def _meval(card):
    """人设 match-eval 判定(match-rules:人设定规则、平台只执行)。
    调用失败按边缘(安全默认,不乱投)。"""
    try:
        p = subprocess.run([sys.executable, _persona_script(), "match-eval"],
                           input=json.dumps({"title": card.get("title", ""),
                                             "salary": card.get("salary", ""),
                                             "jd": card.get("jd", "") or "",
                                             "company": card.get("company", "")},
                                            ensure_ascii=False),
                           capture_output=True, text=True, timeout=15)
        return json.loads(p.stdout)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        return {"verdict": "edge", "reason": "match-eval 调用失败(按边缘)"}


def _gate_words():
    """读人设宽门词表(jd-gate-matching 预筛用;人设是唯一真源)。
    读失败返回 None —— 区别于空表:失败时零点击且不动待采样队列(安全默认)。"""
    try:
        p = subprocess.run([sys.executable, _persona_script(), "match-rules"],
                           capture_output=True, text=True, timeout=15)
        return [str(w) for w in ((json.loads(p.stdout) or {}).get("title_gate") or [])]
    except (ValueError, OSError, subprocess.TimeoutExpired):
        return None


def _gate_hit(title, words):
    tl = (title or "").lower()
    return any(str(w).lower() in tl for w in (words or []))


def _pending_sample_new(gate_todo):
    """本轮结束后的待采样队列:宽门命中但没读到 JD 的岗(超上限/面板核对失败),
    下轮 collect 优先补采;同轮已重试过的也下轮再说(每卡每轮最多点 1 次,坑12)。"""
    out = []
    for c in gate_todo:
        if not c.get("detail_verified"):
            e = [c.get("title") or "", c.get("company") or ""]
            if e not in out:
                out.append(e)
    return out


# ---- 内联点卡定位(2026-09-15 站点改版应对) ----
# 当天实测:列表卡 .job-card__title-row 的文本变成薪资、.job-card__title-clamp
# 空壳(标题不再渲染成文本,只在 state 和右栏面板里)→ 按标题定位卡片失效。
# 改为身份式定位:公司名互含找候选卡(薪资数字一致者优先,≤3 张)→ 点开 →
# 面板标题 same_job 核对(面板标题实证仍可靠)→ 一致才取 JD。
CAND_FIND_JS = (
    '(()=>{const qa=[...document.querySelectorAll(".job-card")];'
    'const t=e=>e?(e.textContent||"").replace(/\\s+/g," ").trim():"";'
    'const co=%s,sal=%s;'
    'const digs=s=>((s||"").match(/[\\d.]+/g)||[]).join(",");'
    'const ws=digs(sal);const out=[];'
    'qa.forEach(function(c,i){const cot=t(c.querySelector(".job-card__company"));'
    'if(cot&&co&&(cot.indexOf(co)>=0||co.indexOf(cot)>=0)){'
    'out.push({i:i,se:!!ws&&digs(t(c.querySelector(".job-card__salary")))===ws});}});'
    'out.sort(function(a,b){return (b.se?1:0)-(a.se?1:0);});'
    'return JSON.stringify(out.slice(0,3).map(function(x){return x.i;}));})()')

MARK_IDX_JS = (
    '(()=>{const c=document.querySelectorAll(".job-card")[%d];'
    'if(!c)return "no";c.setAttribute("data-card-target","1");return "ok"})()')

PANEL_READ_JS = (
    "(()=>{const p=document.querySelector('.job-detail-panel');"
    "if(!p)return JSON.stringify({err:'no-panel'});"
    "const t=e=>e?(e.textContent||'').replace(/\\s+/g,' ').trim():'';"
    "return JSON.stringify({title:t(p.querySelector("
    "'.job-detail-summary__title')),jd:(p.textContent||'').trim()})})()")


def _read_panel_jd(title, company, salary):
    """点卡读右栏面板 JD。候选≤3 逐个试:标记→real-click→面板标题 same_job
    核对→JD>200 字才收;候选之间 ≥20s 节奏;全部不符返回 ""(落待采样)。
    标记与点击仍走白名单 [data-card-target](浏览性质点卡)。"""
    if not company:
        return ""
    r = bridge.evaluate(CAND_FIND_JS % (
        json.dumps(company, ensure_ascii=False), json.dumps(salary or "", ensure_ascii=False)))
    try:
        cands = json.loads(r) if isinstance(r, str) else r
    except ValueError:
        return ""
    for k, idx in enumerate((cands or [])[:3]):
        if k:
            guard.pace_sleep()
        bridge.activate()
        try:
            if bridge.evaluate(MARK_IDX_JS % int(idx)) != "ok":
                continue
            bridge.real_click("[data-card-target]")
            time.sleep(2.0)
            d = bridge.evaluate(PANEL_READ_JS)
            if isinstance(d, str):
                d = json.loads(d)
            if d.get("title") and zp.same_job(title, d["title"]) \
                    and len(d.get("jd") or "") > 200:
                return d["jd"]
        finally:
            try:
                bridge.evaluate(
                    '(()=>{const e=document.querySelector("[data-card-target]");'
                    'if(e)e.removeAttribute("data-card-target");return "ok"})()')
            except SystemExit:
                pass
    return ""


def circuit_check(where):
    """每次写屏幕阶段前后必跑:URL/文本命中熔断词 → 截图留证,立即停止。"""
    url = bridge.page_url() or ""
    text = bridge.page_text() or ""
    r = guard.check_page(url, text)
    if r["verdict"] != "ok":
        fail(f"熔断@{where}:{r['evidence']}。{r['action']}",
             shot_path=f"/tmp/zhilian-circuit-{int(time.time())}.jpg")
    return url


def main():
    p = argparse.ArgumentParser(description="智联搜索采集(读 state 为主,DOM 兜底)")
    p.add_argument("--kw", help="搜索关键词;不给则读 config search.words")
    p.add_argument("--city", default="徐州", help="城市名(必须在 zl_parse.CITY_CODES)")
    p.add_argument("--screens", type=int, default=3,
                   help="滚动屏数上限(1 屏 20 卡;建设期验证 ≤3)")
    p.add_argument("--details", type=int, default=8,
                   help="详情采样数上限(点卡读 JD;硬顶见 config limits.detail_samples_per_round=8;"
                        "jd-gate-matching:宽门命中的卡必采,超出上限的落待采样下轮补)")
    p.add_argument("--no-nav", action="store_true",
                   help="不导航,直接用当前标签页(已在搜索结果页时用)")
    p.add_argument("--relabel", action="store_true",
                   help="不碰浏览器:对本平台已有记录重跑匹配判定,补「匹配状态」")
    args = p.parse_args()

    if args.relabel:
        n = {"通过": 0, "边缘": 0, "排除": 0}
        for j in store.list_jobs():
            base = (j.get("匹配理由") or "").split(";匹配:")[0]
            me = _meval({"title": j.get("岗位", ""), "salary": j.get("薪资", ""),
                         "jd": j.get("职位描述", "") or "", "company": j.get("公司", "")})
            st = _MATCH_VMAP.get(me["verdict"], "边缘")
            store.set_job_fields(j["_rid"],
                                 {"匹配状态": st, "匹配理由": base + f";匹配:{me['reason']}"})
            n[st] += 1
        # 待采样队列重建(jd-gate-matching):宽门命中但无 JD 的存量岗,下轮优先补采;
        # 无条件写(队列清空也是合法结果),meta 顶层合并不动轮换状态
        pend_sample = []
        for j in store.list_jobs():
            if "待采样" in (j.get("匹配理由") or ""):
                e = [j.get("岗位") or "", j.get("公司") or ""]
                if e not in pend_sample:
                    pend_sample.append(e)
        store.set_meta({"pending_sample": pend_sample})
        n["待采样"] = len(pend_sample)
        # 改词重开(match-rules 反馈闭环,2026-09-15 降底线实战发现):调整规则后,
        # 已完结词若出现新的「通过」待发岗,重开该词;当前词无待发而别的词有,
        # 把轮换指针指过去 —— 否则这些岗会被完结状态困住永远投不出。
        import greet as _greet   # 惰性导入避依赖;只借 _word_of(与 send 同一口径)
        pend = {}
        for j in store.list_jobs():
            if (j.get("stage") == "discovered"
                    and j.get("发送状态") in ("未发送(干跑)", "待发送", "")
                    and j.get("匹配状态") == "通过"):
                w = _greet._word_of(j)
                pend[w] = pend.get(w, 0) + 1
        rot = guard._meta().get("rotation") or {}
        done0 = rot.get("done") or []
        done = [w for w in done0 if pend.get(w, 0) == 0]
        reopened = [w for w in done0 if w not in done]
        words_q = guard.resolve_words()[0] or []
        # 🔴 rotation.cur 存的是**队列索引**(int);历史脏值(词名字符串)就地修复
        cur_raw = rot.get("cur")
        cur_dirty = not isinstance(cur_raw, int) or isinstance(cur_raw, bool)
        if isinstance(cur_raw, str) and cur_raw in words_q:
            cur_idx = words_q.index(cur_raw)
        else:
            try:
                cur_idx = int(cur_raw or 0)
            except (TypeError, ValueError):
                cur_idx = 0
        cur_txt = words_q[cur_idx] if 0 <= cur_idx < len(words_q) else ""
        switched = ""
        if pend.get(cur_txt, 0) == 0:
            for i, w in enumerate(words_q):
                if pend.get(w, 0) > 0:
                    switched = cur_txt = w
                    cur_idx = i
                    break
        if reopened or switched or cur_dirty:
            store.set_meta({"rotation": {**rot, "done": done, "cur": cur_idx,
                                         "no_new_streak": 0}})
            for w in reopened:
                guard._rot_log(f"改词重开:{w}(出现新的通过待发岗)")
            if switched:
                guard._rot_log(f"重定向当前词→{switched}(当前词无待发)")
            n["重开词"] = reopened
            n["当前词"] = cur_txt
        print(json.dumps({"ok": True, "relabel": n}, ensure_ascii=False, indent=1))
        return

    cfg = _cfg()
    mode = cfg.get("mode", "dry_run")
    if args.kw:
        kw, kw_source = args.kw, "arg"
    else:
        # 多关键词轮换(multi-platform-realsend):config 覆盖 > 人设 keywords;
        # 词1投完自动切词2;无可用关键词直接拒跑。
        kw, rot = guard.rotation_word()
        kw_source = rot.get("source") or "persona"

    # 1. 节奏闸门:quiet hours
    ok, why = guard.check_hours()
    if not ok:
        raise SystemExit(f"✗ 时段闸门:{why}")

    # 2. 导航(单标签复用)
    if not args.no_nav:
        url = zp.search_url(kw, args.city)
        print(f"→ 导航 {url}", file=sys.stderr)
        bridge.navigate(url, new_tab=False)
        bridge.activate()    # 激活标签,后台标签懒加载会被节流(2026-09-14 实测)
        guard.pace_sleep()   # 导航后 ≥20s,勘测纪律水位
    else:
        url = bridge.page_url() or ""

    # 3. 熔断 + 登录闸门(写屏幕阶段前)
    circuit_check("导航后")
    logged, why = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
    if not logged:
        fail(f"登录闸门:{why}")
    print(f"→ {why}", file=sys.stderr)

    screens = max(1, min(args.screens, guard.LIMITS["scroll_screens"]))
    detail_n = guard.detail_sample_cap(args.details)

    # 4. 写屏幕阶段:持锁(滚动 + 详情页导航)
    store.browser_lock_acquire(wait_sec=0)
    try:
        # 5. 无限滚动采集
        target = screens * CARDS_PER_SCREEN
        scr = bridge.scroll_load(target_cards=target, max_rounds=screens * 8,
                                 stable_rounds=3, log_every=0)
        print(f"→ 滚动 {scr['rounds']} 轮,卡片 {scr['start']}→{scr['end']}"
              f"(at_bottom={scr['at_bottom']})", file=sys.stderr)

        # 6. 读 state 采集(主),DOM 补公司/兜底
        raw_state = bridge.evaluate(zp.STATE_EXTRACT_JS)
        cards = zp.parse_state(raw_state)
        raw_dom = bridge.evaluate(zp.CARD_EXTRACT_JS)
        dom_cards = zp.normalize_cards(raw_dom)
        if cards:
            cards = zp.merge_state_dom(cards, dom_cards)
            source = "state"
        else:
            cards = dom_cards
            source = "dom-fallback"
            print("⚠ state 读不到,退回 DOM 兜底(公司/职位可能有缺)", file=sys.stderr)
        if not cards:
            fail("列表 0 张卡:先怀疑选错标签页或被风控(截图 /tmp/zhilian-collect-0cards.jpg)",
                 shot_path="/tmp/zhilian-collect-0cards.jpg")

        # 7. 标题宽门预筛 + 命中必采 JD(jd-gate-matching,2026-09-15):预筛本地判,
        #    **未命中的卡零点击**(浏览动作只花在值得看的岗上);命中者逐个点卡读
        #    右栏内联面板(用户口径:留在列表页,不跳 /jobdetail/ 详情页)。定位 =
        #    公司互含候选卡+面板标题 same_job 核对(2026-09-15 改版:列表标题不渲染
        #    文本;state.selectedJobId 不反映选中,坑11)。待采样队列
        #    (meta.pending_sample)里的岗排最前优先补采;总账里已有 JD 的老卡不重点
        #    (判定已闭环);每张卡最多试 3 个候选,全不过落待采样(坑12)。
        gate_words = _gate_words()
        _pend = [tuple(x) for x in (guard._meta().get("pending_sample") or [])]

        def _pending_first(c):
            return 0 if (c.get("title") or "", c.get("company") or "") in _pend else 1

        gate_todo = []
        if gate_words is not None:
            for card in cards:
                t = card.get("title")
                if not t or not _gate_hit(t, gate_words):
                    continue
                rid_old = store.find_job(card.get("company") or "", t)
                if rid_old and (store.get_job(rid_old) or {}).get("职位描述"):
                    continue          # 已采过 JD 的存量岗,判定已闭环
                gate_todo.append(card)
            gate_todo.sort(key=_pending_first)   # 稳定排序:待采样队列优先
            print(f"→ 宽门预筛:命中 {len(gate_todo)}/{len(cards)}"
                  f"(采样上限 {detail_n},未命中零点击)", file=sys.stderr)
        else:
            print("⚠ 宽门词表读取失败:本轮零点卡(安全默认),待采样队列不动",
                  file=sys.stderr)
        sampled = 0
        for card in gate_todo:
            if sampled >= detail_n:
                break
            title = card.get("title")
            if not title:
                continue
            guard.pace_sleep()          # 目标卡之间的基线间隔;候选重试内部再补节奏
            bridge.activate()
            jd = _read_panel_jd(title, card.get("company") or "", card.get("salary") or "")
            if jd:
                card["jd"] = jd
                card["detail_verified"] = True
                sampled += 1
                print(f"→ 详情 {title[:20]} 面板核对一致,JD {len(jd)} 字",
                      file=sys.stderr)
            else:
                card["detail_verified"] = False
                print(f"⚠ 详情 {title[:20]} 无候选卡/面板核对不符,本条不取(落待采样)",
                      file=sys.stderr)
            circuit_check("内联详情")

        circuit_check("采集结束")
    finally:
        store.browser_lock_release()

    # 8. 入总账(查重 platform+公司+岗位,board 自动重渲染看板)
    status = "未发送(干跑)" if mode == "dry_run" else "待发送"
    created = deduped = 0
    rids = []
    for card in cards:
        if not card.get("title"):
            continue
        me = _meval(card)
        fields = {
            "岗位": card["title"],
            "公司": card.get("company", ""),
            "薪资": card.get("salary", ""),
            "城市": card.get("city") or args.city,
            "地址": card.get("district", ""),
            "匹配状态": _MATCH_VMAP.get(me["verdict"], "边缘"),
            "匹配理由": (f"kw={kw};{card.get('education', '')}/{card.get('experience', '')}"
                        f";{card.get('publish_time', '')}".rstrip(";")
                        + f";匹配:{me['reason']}"),
            "来源搜索词": kw,
            "JD链接": card.get("url", ""),
            "职位描述": card.get("jd", "") if card.get("detail_verified") else "",
            "发送状态": status,
        }
        rid, is_new = store.add_job(fields)
        rids.append(rid)
        created, deduped = created + is_new, deduped + (not is_new)
        if not is_new and card.get("detail_verified"):
            # 存量岗补采到 JD:add_job 对查重行不更新字段,这里显式回写
            # JD+匹配判定(保留该行原有匹配理由前缀),否则待采样永远闭不了环
            old = store.get_job(rid) or {}
            base = (old.get("匹配理由") or "").split(";匹配:")[0]
            store.set_job_fields(rid, {
                "职位描述": card.get("jd", ""),
                "匹配状态": _MATCH_VMAP.get(me["verdict"], "边缘"),
                "匹配理由": base + f";匹配:{me['reason']}"})

    # 9. 采集回执喂轮换(连续 2 轮 0 新卡 → 该词终态,下轮切词)+ 运行仪表推看板;
    #    待采样队列只在宽门词表读成功时更新(读失败保留旧队列,不误清)
    rot = guard.rotation_note_collect(kw, created)
    meta_info = {
        "last_run": time.strftime("%Y-%m-%d %H:%M:%S"), "mode": mode, "kw": kw,
        "kw_source": kw_source, "city": args.city, "source": source,
        "cards": len(cards), "created": created, "deduped": deduped,
        "details_sampled": sampled, "rotation_done": rot.get("done", []),
        "gate_hits": len(gate_todo),
    }
    if gate_words is not None:
        meta_info["pending_sample"] = _pending_sample_new(gate_todo)
    store.set_meta(meta_info)

    print(json.dumps({
        "ok": True, "mode": mode, "kw": kw, "kw_source": kw_source,
        "city": args.city, "source": source,
        "cards": len(cards), "created": created, "deduped": deduped,
        "details_sampled": sampled, "rids": rids[:5],
        "gate_hits": len(gate_todo),
        "pending_sample": len(meta_info.get("pending_sample", [])),
        "rotation_done": rot.get("done", []),
    }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
