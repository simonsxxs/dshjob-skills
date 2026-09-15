#!/usr/bin/env python3
"""collect.py —— 51JOB 搜索采集(2026-09-14,job51-hunter-v1)

链路(全部为勘测实证结构,见 references/job51-survey-2026-09-13.md):
  搜索 URL we.51job.com/pc/search?keyword=<编码>&searchType=2&sortType=0
  → nav --same-tab(单标签复用)→ 熔断检查 + 登录闸门
  → 持锁 → 轻滚触发懒加载(51JOB 是数字分页器不是无限滚动,本期只采当前页,
    翻页未纳入自动化)
  → 读卡片 div[sensorsname="JobShortExposure"] 的 sensorsdata JSON(主),
    DOM(.jname/.sal/.cname/.tags)仅兜底
  → 标题宽门预筛(jd-gate-matching,2026-09-15 智联同款移植):卡片先按人设
    title_gate 本地预筛,**未命中的卡不导航详情**;命中者逐个直拼
    jobs.51job.com/{城市拼音}/{jobId}.html 导航读 JD,核对 URL 含 jobId +
    页面文本含卡片标题(防张冠李戴),上限 config limits.detail_samples_per_round;
    读不到 JD 的命中岗落「边缘:待采样」+ meta.pending_sample 队列,下轮优先补采
  → store 入总账(platform=job51,stage=discovered;查重 platform+公司+岗位;
    存量岗补采到 JD 显式回写,否则待采样闭不了环)

dry_run 也入账(与 BOSS/智联一致):采集不是发送,dry_run 只约束「真投」,
本期本来也没有任何真投能力。

🔴 红线:本脚本全程零点击 —— 不点卡片、不点「立即申请」、不点「立即沟通」、
不点翻页。详情走直拼 URL 导航。写屏幕阶段持有 ~/.job-board/browser.lock。

用法:
  collect.py --kw AI产品经理 [--city 徐州] [--details 2]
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
import wj_parse as wp  # noqa: E402


def _cfg():
    try:
        with open(bridge.CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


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
    读失败返回 None —— 区别于空表:失败时不导航详情且不动待采样队列(安全默认)。"""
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
    """本轮结束后的待采样队列:宽门命中但没读到 JD 的岗(超上限/核对失败/
    无 jobId 拼不了 URL),下轮 collect 优先补采;每卡每轮最多试 1 次(防烧
    导航预算刷风控画像,勘测红线)。"""
    out = []
    for c in gate_todo:
        if not c.get("detail_verified"):
            e = [c.get("title") or "", c.get("company") or ""]
            if e not in out:
                out.append(e)
    return out


# ---- 翻页(2026-09-15 勘测实证:.el-pagination 数字分页器,AJAX 换页 URL 不变;
#      .btn-next 下一页箭头,末页 disabled;当前页 li.number.active。
#      翻页是浏览性质动作(同滚动类),唯一允许 collect 点的元素) ----
NEXT_PAGE_STATE_JS = (
    '(()=>{const b=document.querySelector(".el-pagination .btn-next");'
    'if(!b)return JSON.stringify({exists:false});'
    'const dis=b.disabled===true||String(b.className).indexOf("disabled")>=0;'
    'return JSON.stringify({exists:true,disabled:dis})})()')

ACTIVE_PAGE_JS = (
    '(()=>{const li=document.querySelector(".el-pagination li.number.active");'
    'return li?(li.textContent||"").trim():"?"})()')

NEXT_PAGE_MARK_JS = (
    '(()=>{const b=document.querySelector(".el-pagination .btn-next");'
    'if(!b||b.disabled===true)return "no";'
    'b.setAttribute("data-page-target","1");return "ok"})()')

UNMARK_PAGE_JS = (
    '(()=>{const e=document.querySelector("[data-page-target]");'
    'if(e)e.removeAttribute("data-page-target");return "ok"})()')


def fail(msg, shot_path=None):
    if shot_path:
        try:
            bridge.call("screenshot", {"format": "jpeg", "quality": 70, "path": shot_path})
        except SystemExit:
            pass
    raise SystemExit(f"✗ {msg}" + (f"(截图 {shot_path})" if shot_path else ""))


def circuit_check(where, with_text=True):
    """每次写屏幕阶段前后必跑:URL/文本命中熔断词 → 截图留证,立即停止。

    with_text=False 用于详情页:JD 正文可能含「拖动/滑块」业务词,只按 URL 判。
    """
    url = bridge.page_url() or ""
    text = (bridge.page_text() or "") if with_text else ""
    r = guard.check_page(url, text)
    if r["verdict"] != "ok":
        fail(f"熔断@{where}:{r['evidence']}。{r['action']}",
             shot_path=f"/tmp/job51-circuit-{int(time.time())}.jpg")
    return url


def main():
    p = argparse.ArgumentParser(description="51JOB 搜索采集(sensorsdata 为主,DOM 兜底)")
    p.add_argument("--kw", help="搜索关键词;不给则走多关键词轮换(config 覆盖 > 人设 keywords)")
    p.add_argument("--city", default="徐州",
                   help="城市名(仅用于拼详情 URL 拼音,必须在 wj_parse.CITY_PINYIN)")
    p.add_argument("--details", type=int, default=6,
                   help="详情采样数上限(导航去+回两次/岗;硬顶见 config "
                        "limits.detail_samples_per_round=6;jd-gate-matching:宽门"
                        "命中的卡必采,超出上限的落待采样下轮补)")
    p.add_argument("--pages", type=int, default=1,
                   help="翻页采集页数(1=只当前页;硬顶见 config "
                        "limits.pages_per_round;AJAX 翻页,.el-pagination "
                        ".btn-next 翻页/末页 disabled,2026-09-15 勘测)")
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
        # 改词重开(match-rules 反馈闭环,智联 2026-09-15 实战移植):调整规则后,
        # 已完结词若出现新的「通过」待发岗,重开该词;当前词无待发而别的词有,
        # 把轮换指针指过去 —— 否则这些岗会被完结状态困住永远投不出。
        import apply as _apply   # 惰性导入避依赖;只借 _word_of(与 send 同一口径)
        pend = {}
        for j in store.list_jobs():
            if (j.get("stage") == "discovered"
                    and j.get("发送状态") in ("未发送(干跑)", "待发送", "")
                    and j.get("匹配状态") == "通过"):
                w = _apply._word_of(j)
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
        url = wp.search_url(kw)
        print(f"→ 导航 {url}", file=sys.stderr)
        bridge.navigate(url, new_tab=False)
        bridge.activate()    # 激活标签,后台标签懒加载会被节流(智联 2026-09-14 实测)
        guard.pace_sleep()   # 导航后 ≥20s,勘测纪律水位

    # 3. 熔断 + 登录闸门(写屏幕阶段前)
    circuit_check("导航后")
    logged, why = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
    if not logged:
        fail(f"登录闸门:{why}")
    print(f"→ {why}", file=sys.stderr)

    detail_n = guard.detail_sample_cap(args.details)
    pages_wanted = max(1, min(args.pages,
                              int((_cfg().get("limits") or {}).get("pages_per_round") or 3)))

    # 4. 写屏幕阶段:持锁(轻滚 + 翻页 + 详情页导航)
    store.browser_lock_acquire(wait_sec=0)
    sampled = 0
    try:
        gate_words = _gate_words()
        _pend = [tuple(x) for x in (guard._meta().get("pending_sample") or [])]

        def _pending_first(c):
            return 0 if (c.get("title") or "", c.get("company") or "") in _pend else 1

        list_url = bridge.page_url() or ""   # 列表标签的精确 URL(读完详情切回用)

        def _close_detail_back():
            """关当前详情标签,切回列表标签(列表零重载:滚动/批次/当前页码原样)。"""
            bridge.call("close_tab", {})
            bridge.select_tab(list_url)
            bridge.activate()
            time.sleep(1.0)

        def _gate_todo_of(page_cards):
            """本页宽门命中待采清单(pending-first 排序;已有 JD 的存量岗跳过)。"""
            out = []
            for card in page_cards:
                t = card.get("title")
                if not t or not _gate_hit(t, gate_words or []):
                    continue
                if not card.get("job_id"):
                    continue   # DOM 兜底没有岗位 ID,拼不了 URL 也核对不了,不采
                rid_old = store.find_job(card.get("company") or "", t)
                if rid_old and (store.get_job(rid_old) or {}).get("职位描述"):
                    continue          # 已采过 JD 的存量岗,判定已闭环
                out.append(card)
            out.sort(key=_pending_first)
            return out

        cards = []          # 跨页累积(job_id 去重;DOM 兜底无 id 的按原样保留)
        gate_todo = []      # 跨页命中清单(待采样队列构建用)
        n_sd = 0
        _seen = set()
        pages_done = 0
        # 5-7. 翻页采集(2026-09-15 勘测+实现:AJAX 翻页 URL 不变,.btn-next 末页
        #      disabled;每页 轻滚→读卡→宽门预筛→命中开**新标签**读 JD —— 列表
        #      标签全程不动(2026-09-15 用户新口径),翻页状态在列表页内保持)。
        #      预筛未命中的卡零导航;核对:URL 含 jobId + 页面文本含卡片标题
        #      (same_job);每卡每轮最多试 1 次(勘测红线);采样上限 detail_n
        #      跨页共享,超出落待采样下轮优先补。
        for page_no in range(1, pages_wanted + 1):
            if page_no > 1:
                st = bridge.evaluate(NEXT_PAGE_STATE_JS)
                if isinstance(st, str):
                    st = json.loads(st)
                if not st.get("exists") or st.get("disabled"):
                    print(f"→ 第 {pages_done} 页已是末页(或无下一页钮),停止翻页",
                          file=sys.stderr)
                    break
                # 🔴 翻页必须回验页码(2026-09-15 后台模式实测:点击偶发静默
                #    未生效,无回验会把同一页读两遍当"第2页");失败重试 1 次,
                #    仍没翻动按末页停(宁少采不采重)。
                pg0 = bridge.evaluate(ACTIVE_PAGE_JS)
                flipped = False
                for _try in (1, 2):
                    if bridge.evaluate(NEXT_PAGE_MARK_JS) != "ok":
                        print("⚠ 翻页钮标记失败,停止翻页", file=sys.stderr)
                        break
                    try:
                        bridge.real_click("[data-page-target]")   # 浏览性质(同滚动类)
                    finally:
                        try:
                            bridge.evaluate(UNMARK_PAGE_JS)
                        except SystemExit:
                            pass
                    time.sleep(3.0)
                    if str(bridge.evaluate(ACTIVE_PAGE_JS)) != str(pg0):
                        flipped = True
                        break
                    print(f"⚠ 翻页点击未生效(页码仍 {pg0}),重试 {_try}", file=sys.stderr)
                if not flipped:
                    print(f"→ 翻页点击未生效(页码未变,{pg0}→{bridge.evaluate(ACTIVE_PAGE_JS)}"
                          "),按末页处理停止翻页", file=sys.stderr)
                    break
                circuit_check(f"翻页→第{page_no}页")
            # 每页轻滚触发懒加载(分页器换页后滚动位置重置)
            scr = bridge.scroll_load(max_rounds=30, stable_rounds=3, log_every=0)
            raw = bridge.evaluate(wp.CARD_EXTRACT_JS)
            page_cards = wp.parse_cards(raw)
            if not page_cards:
                print(f"⚠ 第 {page_no} 页 0 卡(末页/风控),停止", file=sys.stderr)
                break
            pages_done = page_no
            p_sd = sum(1 for c in page_cards if c["source"] == "sensorsdata")
            n_sd += p_sd
            print(f"→ 第 {page_no} 页:滚动 {scr['rounds']} 轮,解析 {len(page_cards)} 卡"
                  f"(sensorsdata {p_sd})", file=sys.stderr)
            for c in page_cards:
                jid = c.get("job_id")
                if jid:
                    if jid in _seen:
                        continue
                    _seen.add(jid)
                cards.append(c)
            if gate_words is None:
                continue     # 词表读失败:照常读卡入账,零详情导航(安全默认)
            page_todo = _gate_todo_of(page_cards)
            gate_todo.extend(page_todo)
            for card in page_todo:
                if sampled >= detail_n:
                    break
                jid = card.get("job_id")
                if not jid:
                    continue   # 预筛已挡,双保险
                durl = wp.detail_url(jid, args.city)
                guard.pace_sleep()   # 详情导航间隔 ≥20s
                bridge.navigate(durl, new_tab=True)
                bridge.activate()     # 新标签置前(读详情不点击,纯保险)
                cur = circuit_check(f"详情页 p{page_no}:{jid}", with_text=False)
                text = bridge.evaluate(wp.DETAIL_TEXT_JS) or ""
                ok_jd = jid in cur and wp.same_job(card["title"], text)
                _close_detail_back()
                if ok_jd:
                    card["jd"] = text
                    card["detail_verified"] = True
                    sampled += 1
                    print(f"→ 详情 {card['title'][:20]} 核对一致(URL+标题),"
                          f"JD {len(text)} 字", file=sys.stderr)
                else:
                    card["detail_verified"] = False
                    print(f"⚠ 详情 {card['title'][:20]} 张冠李戴保护:URL={cur!r} "
                          f"不含 {jid!r} 或标题不符,本条不取 JD(落待采样)",
                          file=sys.stderr)
            circuit_check(f"第{page_no}页采样结束")
        if not cards:
            fail("列表 0 张卡:先怀疑选错标签页或被风控(截图 /tmp/job51-collect-0cards.jpg)",
                 shot_path="/tmp/job51-collect-0cards.jpg")
        if gate_words is not None:
            print(f"→ 宽门预筛({pages_done} 页):命中 {len(gate_todo)}/{len(cards)}"
                  f"(采样上限 {detail_n},未命中零导航)", file=sys.stderr)
        else:
            print("⚠ 宽门词表读取失败:本轮零详情导航(安全默认),待采样队列不动",
                  file=sys.stderr)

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
            "城市": card.get("area") or args.city,
            "匹配状态": _MATCH_VMAP.get(me["verdict"], "边缘"),
            "匹配理由": f"kw={kw};{card.get('education', '')}/{card.get('experience', '')}"
                        f";{card.get('publish_time', '')}".rstrip(";")
                        + f";匹配:{me['reason']}",
            "来源搜索词": kw,
            "JD链接": (wp.detail_url(card["job_id"], args.city)
                       if card.get("job_id") else ""),
            "职位描述": card.get("jd", "") if card.get("detail_verified") else "",
            "发送状态": status,
            "备注": f"sensorsdata={card['source']};jobId={card.get('job_id', '')}",
        }
        rid, is_new = store.add_job(fields)
        rids.append(rid)
        created, deduped = created + is_new, deduped + (not is_new)
        if not is_new and card.get("detail_verified"):
            # 存量岗补采到 JD:add_job 对查重行不更新字段,这里显式回写
            # JD+匹配判定(保留该行原有匹配理由前缀与备注),否则待采样永远闭不了环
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
        "kw_source": kw_source, "city": args.city, "source": "sensorsdata",
        "cards": len(cards), "created": created, "deduped": deduped,
        "details_sampled": sampled, "rotation_done": rot.get("done", []),
        "gate_hits": len(gate_todo), "pages": pages_done,
    }
    if gate_words is not None:
        meta_info["pending_sample"] = _pending_sample_new(gate_todo)
    store.set_meta(meta_info)

    print(json.dumps({
        "ok": True, "mode": mode, "kw": kw, "kw_source": kw_source,
        "city": args.city,
        "cards": len(cards), "sensorsdata_hits": n_sd,
        "created": created, "deduped": deduped,
        "details_sampled": sampled, "rids": rids[:5],
        "gate_hits": len(gate_todo), "pages": pages_done,
        "pending_sample": len(meta_info.get("pending_sample", [])),
        "rotation_done": rot.get("done", []),
    }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
