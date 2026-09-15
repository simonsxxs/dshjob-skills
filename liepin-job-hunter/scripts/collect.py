#!/usr/bin/env python3
"""collect.py —— 猎聘搜索采集(2026-09-14,liepin-hunter-v1)

链路(全部为勘测实证结构,见 references/liepin-survey-2026-09-13.md):
  搜索 URL www.liepin.com/zhaopin/?key=<编码>&dq=<城市码>
  → nav --same-tab(单标签复用,记导航预算)
  → safe 熔断(hostname 最高优先级)+ 登录闸门 + 广告探测
  → URL 参数 currentPage(从 0 起)翻页,**不点分页器**
  → 读卡片(语义锚点 + data-tlg-ext 解码 jobId/jobKind)
  → 详情取样:按 kind 拼详情 URL 导航,核对 URL 含 jobId + 页面文本含卡片标题
    (防张冠李戴),≤2 个,取样后导航回列表
  → store 入总账(platform=liepin,stage=discovered;查重 platform+公司+岗位)

dry_run 也入账(与 BOSS/智联一致):采集不是发送,dry_run 只约束「发消息」,
本期本来也没有任何发送能力。

🔴 红线:
- **全程零点击**(不点分页器、不点卡片、不点「聊一聊」、不点广告关闭钮——
  纯 DOM 读取不受遮罩影响,广告只探测报告;关闭 JS 备在 guard 给下期用)。
- 每个导航动作前后都查 location.hostname,命中 safe.liepin.com 立即熔断:
  记录冷却期 state、截图留证、停止一切动作。
- 导航预算:单轮 ≤8 次(事故水位 ~10 次即账号级拦截),导航间隔 ≥60s。
- 写屏幕阶段(全部导航)持有 ~/.job-board/browser.lock。

用法:
  collect.py --kw AI产品经理 [--city 上海] [--pages 1] [--details 2]
  collect.py [--city 上海]     # 不给 --kw 走多关键词轮换(config 覆盖 > 人设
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
import lp_parse as lp  # noqa: E402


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
    调用失败按边缘(安全默认,不乱投)。纯 subprocess,不碰浏览器。"""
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


def fail(msg, shot_path=None, circuit=False):
    if circuit:
        guard.record_circuit()   # 熔断即记冷却期,24h 内拒跑
    if shot_path:
        try:
            bridge.call("screenshot", {"format": "jpeg", "quality": 70, "path": shot_path})
        except SystemExit:
            pass
    raise SystemExit(f"✗ {msg}" + (f"(截图 {shot_path})" if shot_path else ""))


def circuit_check(where):
    """每个浏览器动作后必跑:先 safe 主机名(最高优先级),再 URL/文本熔断词。"""
    hostname = bridge.evaluate(guard.SAFE_CHECK_JS) or ""
    r = guard.check_safe(hostname)
    if r["verdict"] != "ok":
        fail(f"safe 熔断@{where}:{r['evidence']}。{r['action']}",
             shot_path=f"/tmp/liepin-circuit-{int(time.time())}.jpg", circuit=True)
    url = bridge.page_url() or ""
    text = bridge.page_text() or ""
    r = guard.check_page(url, text)
    if r["verdict"] != "ok":
        fail(f"熔断@{where}:{r['evidence']}。{r['action']}",
             shot_path=f"/tmp/liepin-circuit-{int(time.time())}.jpg", circuit=True)
    return url


def main():
    p = argparse.ArgumentParser(description="猎聘搜索采集(语义锚点解析,全程零点击)")
    p.add_argument("--kw", help="搜索关键词;不给则走多关键词轮换(config 覆盖 > 人设 keywords)")
    p.add_argument("--city", default=None,
                   help="城市名(必须在 lp_parse.CITY_CODES;默认读 config search.cities)")
    p.add_argument("--pages", type=int, default=1,
                   help="翻页数上限(currentPage 从 0 起;受导航预算 ≤8 硬顶)")
    p.add_argument("--details", type=int, default=2,
                   help="详情取样数(硬顶见 config limits.detail_samples_per_round=2)")
    p.add_argument("--no-nav", action="store_true",
                   help="不导航,直接用当前标签页(已在搜索结果页时用)")
    p.add_argument("--relabel", action="store_true",
                   help="不碰浏览器:对本平台已有记录重跑匹配判定,补「匹配状态」")
    args = p.parse_args()

    if args.relabel:
        # 免浏览器分支:不动 Chrome、不进冷却期/导航预算,纯人设 subprocess 重判
        n = {"通过": 0, "边缘": 0, "排除": 0}
        for j in store.list_jobs():
            base = (j.get("匹配理由") or "").split(";匹配:")[0]
            me = _meval({"title": j.get("岗位", ""), "salary": j.get("薪资", ""),
                         "jd": j.get("职位描述", "") or "", "company": j.get("公司", "")})
            st = _MATCH_VMAP.get(me["verdict"], "边缘")
            store.set_job_fields(j["_rid"],
                                 {"匹配状态": st, "匹配理由": base + f";匹配:{me['reason']}"})
            n[st] += 1
        print(json.dumps({"ok": True, "relabel": n}, ensure_ascii=False, indent=1))
        return

    cfg = _cfg()
    if args.kw:
        kw, kw_source = args.kw, "arg"
    else:
        # 多关键词轮换(multi-platform-realsend):config 覆盖 > 人设 keywords;
        # 词1投完自动切词2;无可用关键词直接拒跑(不空跑)。
        kw, rot = guard.rotation_word()
        kw_source = rot.get("source") or "persona"
    city = args.city or (cfg.get("search") or {}).get("cities") or "上海"
    mode = cfg.get("mode", "dry_run")

    # 1. 启动总闸门:quiet hours + 风控冷却期(24h 内拒跑)
    ok, why = guard.check_hours()
    if not ok:
        raise SystemExit(f"✗ 时段闸门:{why}")
    ok, why = guard.check_cooldown()
    if not ok:
        raise SystemExit(f"✗ 冷却期闸门:{why}")
    print(f"→ 闸门通过(时段 ok;冷却期:{why})", file=sys.stderr)

    nav_budget = guard.LIMITS["navs_per_round"]
    nav_count = 0

    def nav(url, note):
        """记预算的导航:超预算直接拒,导航后 ≥60s + 熔断检查。"""
        nonlocal nav_count
        if nav_count + 1 > nav_budget:
            print(f"⚠ 导航预算用尽({nav_count}/{nav_budget}),跳过 {note}", file=sys.stderr)
            return False
        bridge.navigate(url, new_tab=False)
        bridge.activate()    # 后台标签懒加载被节流(同源教训),先激活
        nav_count += 1
        guard.pace_sleep()   # 导航间隔 ≥60s,事故实录从严水位
        circuit_check(f"{note}(第{nav_count}次导航)")
        return True

    # 2. 初始导航(单标签复用)
    if not args.no_nav:
        url = lp.search_url(kw, city)
        print(f"→ 导航 {url}", file=sys.stderr)
        if not nav(url, "搜索页"):
            raise SystemExit("✗ 导航预算不足以打开搜索页")
    else:
        circuit_check("复用当前页")

    # 3. 登录闸门 + 广告探测(只读报告,不点)
    logged, why = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
    if not logged:
        fail(f"登录闸门:{why}")
    print(f"→ {why}", file=sys.stderr)
    ad = bridge.evaluate(guard.AD_PROBE_JS) or {}
    if ad.get("ad_exists"):
        print("⚠ 检测到广告弹窗(adslot-sdk-dialog-modal);本期零点击只报告,"
              "纯 DOM 读取不受影响;若需点击型流程先人工关闭", file=sys.stderr)

    detail_n = guard.detail_sample_cap(args.details)

    # 4. 写屏幕阶段(翻页 + 详情取样导航):持锁
    cards = []
    sampled = 0
    store.browser_lock_acquire(wait_sec=0)
    try:
        # 5. 按页采集(URL 参数翻页,不点分页器)
        list_url = bridge.page_url() or ""
        max_pages = max(1, args.pages)
        for page in range(max_pages):
            if page > 0:
                next_url = lp.page_url(list_url, page)
                if not nav(next_url, f"翻页 currentPage={page}"):
                    break
                list_url = bridge.page_url() or list_url
            raw = bridge.evaluate(lp.CARD_EXTRACT_JS)
            page_cards = lp.parse_cards(raw)
            n = (raw or {}).get("count", 0)
            print(f"→ 第 {page} 页:DOM {n} 张卡,解析出 {len(page_cards)} 张",
                  file=sys.stderr)
            if page == 0 and not page_cards:
                fail("列表 0 张卡:先怀疑选错标签页或被风控"
                     "(截图 /tmp/liepin-collect-0cards.jpg)",
                     shot_path="/tmp/liepin-collect-0cards.jpg")
            seen = {c["job_id"] for c in cards if c["job_id"]}
            for c in page_cards:
                if c["job_id"] and c["job_id"] in seen:
                    continue
                cards.append(c)
                if c["job_id"]:
                    seen.add(c["job_id"])

        # 6. 详情取样:按 kind 拼 URL 导航,核对 URL 含 jobId + 标题一致。
        # 🔴 每个详情 = 2 次导航(去+回),吃导航预算;每张卡最多试 1 次,
        #    不匹配也推进(智联 2026-09-14 教训:不匹配不计次会把整个列表点一遍)。
        for i, card in enumerate(cards):
            if sampled >= detail_n:
                break
            jid = card.get("job_id")
            durl = lp.resolve_detail_url(card)
            if not jid or not durl:
                continue   # 没有 jobId 核对不了,跳过
            if nav_count + 2 > nav_budget:
                print(f"⚠ 导航预算不足(详情需 2 次,{nav_count}/{nav_budget}),"
                      "停止取样", file=sys.stderr)
                break
            if not nav(durl, f"详情[{i}]"):
                break
            cur = bridge.page_url() or ""
            text = bridge.page_text(exclude_detail=False) or ""
            if jid in cur and lp.same_job(card["title"], text):
                card["jd"] = text
                card["detail_verified"] = True
                sampled += 1
                print(f"→ 详情[{i}] {card['title'][:20]} 核对一致(URL含id+标题),"
                      f"JD {len(text)} 字", file=sys.stderr)
            else:
                card["detail_verified"] = False
                print(f"⚠ 详情[{i}] 张冠李戴保护:URL={cur!r} 不含 {jid!r} 或标题不符,"
                      "本条不取 JD", file=sys.stderr)
            nav(list_url, f"回列表[{i}]")

        circuit_check("采集结束")
    finally:
        store.browser_lock_release()

    # 7. 入总账(查重 platform+公司+岗位,board 自动重渲染看板)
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
            "城市": card.get("city") or city,
            "地址": card.get("district", ""),
            "匹配状态": _MATCH_VMAP.get(me["verdict"], "边缘"),
            "匹配理由": f"kw={kw};{card.get('education', '')}/{card.get('experience', '')}"
                        f";{card.get('recruiter', '')} {card.get('online', '')}".rstrip()
                        + f";匹配:{me['reason']}",
            "来源搜索词": kw,
            "JD链接": card.get("url", ""),
            "职位描述": card.get("jd", "") if card.get("detail_verified") else "",
            "发送状态": status,
        }
        rid, is_new = store.add_job(fields)
        rids.append(rid)
        created, deduped = created + is_new, deduped + (not is_new)

    # 8. 采集回执喂轮换(连续 2 轮 0 新卡 → 该词终态,下轮切词)+ 运行仪表推看板
    rot = guard.rotation_note_collect(kw, created)
    store.set_meta({
        "last_run": time.strftime("%Y-%m-%d %H:%M:%S"), "mode": mode, "kw": kw,
        "kw_source": kw_source, "city": city,
        "cards": len(cards), "created": created, "deduped": deduped,
        "details_sampled": sampled, "navs": nav_count,
        "rotation_done": rot.get("done", []),
    })

    print(json.dumps({
        "ok": True, "mode": mode, "kw": kw, "kw_source": kw_source, "city": city,
        "cards": len(cards), "created": created, "deduped": deduped,
        "details_sampled": sampled, "navs": nav_count, "nav_budget": nav_budget,
        "rids": rids[:5], "rotation_done": rot.get("done", []),
    }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
