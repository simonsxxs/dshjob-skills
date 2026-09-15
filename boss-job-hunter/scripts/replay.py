#!/usr/bin/env python3
"""replay.py —— 补发:把飞书表里「待发送 / 未发送(干跑)」的行逐条真发

## 背景

2026-09-12 凌晨苏州轮把旧上限(10 条)打满,10 条采集完只能标「待发送」;
南京 8 条是锁屏降级采集的「未发送(干跑)」(锁屏时真实输入送不进页面,
打招呼必须 real_click,所以当时发不了)。上限已按用户指令调到 150 后,
用本脚本按**飞书总账**(唯一真源,铁律 2)反查补发 —— 采集已做过,不重滚
不重筛,这里只做「定位 → 打招呼 → 回写」。

## 流程 per 行(全部复用已验证的部件)

    飞书读行(城市+状态过滤) → 列表定位卡(找不到就滚一批,到底为止)
    → 点开 → same_job() 核对(核不过=别人的 JD,跳过)
    → 按钮必须是「立即沟通」;「继续沟通」= 此前已沟通过 → 只补回写
    → 点「立即沟通」→ 必须弹出「已向BOSS发送消息」才算成功
    → 只点「留在此页」(不进聊天,用户 2026-09-11 指令)
    → guard 记 greets 额度 + greeted 记账 + feishu.mark_sent 回写

每条之间按 guard.human_delay("greet") 的长尾间隔歇(45~120s),发送前
跑 guard.check_page 风控复检,命中 security/ban 整轮停。
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boss_parse  # noqa: E402
import bridge  # noqa: E402
import store as fs  # noqa: E402
import greet as gt  # noqa: E402
import guard  # noqa: E402
import hunter_state as hs  # noqa: E402

SETTLE_FIRST = 1.2
SETTLE_RETRY = 2.2
REVEAL_WAIT = 0.8
MAX_SCROLL_BATCHES = 40     # 定位时滚动批数上限


def _reveal(idx):
    bridge.evaluate(
        "(()=>{const e=document.querySelectorAll(%s)[%d];"
        "if(!e)return 0;e.scrollIntoView({block:'center',behavior:'instant'});return 1})()"
        % (json.dumps(bridge.CARD_SEL), idx))
    time.sleep(REVEAL_WAIT)


def _find_index(company, title):
    """在当前列表里定位卡:先 公司+岗位 精确,再只按岗位(公司名偶有截断)。"""
    for pass_no in range(2):
        for j, c in enumerate(bridge.fetch_jobs()):
            if pass_no == 0:
                if (c.get("company"), c.get("title")) == (company, title):
                    return j
            else:
                if c.get("title") == title and company in (c.get("company") or ""):
                    return j
        # 找不到 → 滑一批再找(懒加载;到底了就别滚了)
        r = bridge.scroll_load(target_cards=len(bridge.fetch_jobs()) + 15, log_every=0)
        if r["at_bottom"]:
            return -1
    return -1


def load_rows(city, statuses):
    """从总账(store)读指定城市+状态的行。返回 [(rid, {公司,岗位,…}), …]"""
    out = []
    for r in fs.list_jobs():
        if r.get("城市") == city and r.get("发送状态") in statuses:
            out.append((r.get("_rid", ""), r))
    return out


def send_one(rid, row, results):
    """对一行做补发。返回 True=继续下一行, False=整轮停。"""
    company, title = row.get("公司", ""), row.get("岗位", "")
    key = f"{company}|{title}"
    rec = {"rid": rid, "company": company, "title": title, "result": "", "note": ""}

    # 额度/风控前置检查
    v = guard.check_page(url=bridge.page_url(), text=bridge.page_text(exclude_detail=True))
    if v.get("verdict") != "ok":
        rec["result"], rec["note"] = "stopped_risk", f"{v['verdict']}:{v['evidence']}"
        results.append(rec)
        return False

    done = hs.load().get("daily", {}).get("greets", 0)
    limit = guard.effective_limit("greets")
    if done >= limit:
        rec["result"], rec["note"] = "stopped_limit_greets", f"{done}/{limit}"
        results.append(rec)
        return False

    # 1) 定位卡
    idx = _find_index(company, title)
    if idx < 0:
        rec["result"], rec["note"] = "not_found", "列表滚到底也没定位到这张卡(可能已下架)"
        results.append(rec)
        return True

    # 2) 点开 + 核对(每轮重定位,列表可能重排)
    det, verified = None, False
    for attempt in range(3):
        if attempt > 0:
            j = _find_index(company, title)
            if j < 0:
                break
            idx = j
        _reveal(idx)
        try:
            bridge.real_click(
                js="document.querySelectorAll(%s)[%d]" % (json.dumps(bridge.CARD_SEL), idx),
                fx=0.55, fy=0.85)
        except SystemExit as e:
            rec["note"] = str(e)
            continue
        time.sleep(SETTLE_FIRST if attempt == 0 else SETTLE_RETRY)
        det = bridge.fetch_detail()
        if det.get("ok") and boss_parse.same_job(det.get("title"), title):
            verified = True
            break
    if not verified:
        rec["result"] = "detail_mismatch"
        rec["note"] = f"详情「{(det or {}).get('title', '')}」≠ 卡片「{title}」"
        results.append(rec)
        return True

    # 3) 按钮:只有「立即沟通」才发
    btn = gt.read_button()
    if not btn:
        rec["result"] = "no_button"
        results.append(rec)
        return True
    if "继续沟通" in btn["text"]:
        # 已经沟通过(可能此前发过但没回写)——补回写,不重复打扰
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            fs.mark_sent(rid, ts)
            rec["result"], rec["note"] = "already_contacted", f"按钮是继续沟通,补回写 {ts}"
        except SystemExit as e:
            rec["result"], rec["note"] = "already_contacted", f"补回写失败:{str(e)[:80]}"
        results.append(rec)
        return True
    if "立即沟通" not in btn["text"]:
        rec["result"], rec["note"] = "unexpected_button", f"按钮「{btn['text']}」,不动"
        results.append(rec)
        return True

    # 4) 发送:点 → 弹窗「已向BOSS发送消息」才算成功 → 只点「留在此页」
    try:
        bridge.real_click(gt.BUTTON_SEL)
    except SystemExit as e:
        rec["result"], rec["note"] = "click_failed", str(e)
        results.append(rec)
        return True
    time.sleep(gt.SEND_SETTLE)
    dlg = gt.read_dialog()
    if not dlg:
        rec["result"], rec["note"] = "no_dialog", "点了但没弹确认框,不算发送成功"
        results.append(rec)
        return True
    if gt.DIALOG_OK_TEXT not in dlg["title"]:
        rec["result"], rec["note"] = "dialog_unexpected", f"弹窗「{dlg['title']}」"
        gt.close_dialog()
        results.append(rec)
        return False
    gt.close_dialog()

    rec["result"] = "sent"
    guard.count("greets")
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    hs.patch(greeted=dict(hs.load().get("greeted") or {}, **{key: ts}))
    try:
        fs.mark_sent(rid, ts)
        rec["note"] = f"已发送 {ts}"
    except SystemExit as e:
        rec["note"] = f"招呼已发,飞书回写失败需人工核对:{str(e)[:100]}"
    results.append(rec)
    return True


def run(city, statuses, max_n=0, out_path=None, query="AI产品经理"):
    """补发:写屏幕阶段全程持有浏览器锁(board 模式;其他后端空操作)。"""
    fs.browser_lock_acquire(wait_sec=30)
    try:
        return _run_impl(city, statuses, max_n=max_n, out_path=out_path, query=query)
    finally:
        fs.browser_lock_release()


def _run_impl(city, statuses, max_n=0, out_path=None, query="AI产品经理"):
    rows = load_rows(city, statuses)
    print(f"飞书总账里 {city} 待补发行数: {len(rows)}", file=sys.stderr)
    if not rows:
        return {"total": 0, "sent": 0, "items": []}

    # 🔴 2026-09-12 实录:补发前必须确保页面是**目标城市的搜索列表** ——
    # select_known_tab 只按路径片段选页,不校验城市;昨晚页面停在南京,
    # 苏州那轮 10 条全部 not_found(在南京列表里找苏州卡当然找不到)。
    codes = json.load(open(os.path.join(os.path.dirname(
        os.path.abspath(__file__)), "boss_cities.json"), encoding="utf-8"))
    code = codes.get(city)
    if not code:
        raise SystemExit(f"✗ 城市码表里没有 {city}")
    url = boss_parse.search_url(query, code)
    try:
        bridge.select_known_tab(bridge.JOBS_TAB, f"{city}列表页", must=code)
    except SystemExit:
        # 没有目标城市的标签页 —— 把现有列表页导航过去(单列表页原则,不开新页)
        print(f"没有 {city} 列表页,导航现有页过去:{url}", file=sys.stderr)
        bridge.navigate(url, new_tab=False)
        time.sleep(5)
        bridge.select_known_tab(bridge.JOBS_TAB, f"{city}列表页", must=code)
    if url not in (bridge.page_url() or ""):
        print(f"导航到 {city} 搜索页:{url}", file=sys.stderr)
        bridge.navigate(url, new_tab=False)
        time.sleep(5)
        bridge.select_known_tab(bridge.JOBS_TAB, f"{city}列表页", must=code)
    bridge.call("cdp", {"method": "Page.bringToFront", "params": {}})
    time.sleep(0.5)

    results = []
    for n, (rid, row) in enumerate(rows, 1):
        cont = send_one(rid, row, results)
        r = results[-1]
        print(f"[{n}/{len(rows)}] {r['company']} · {r['title'][:26]} → {r['result']}"
              + (f" | {r['note']}" if r.get("note") else ""), file=sys.stderr)
        if not cont:
            break
        if max_n and sum(1 for x in results if x["result"] == "sent") >= max_n:
            break
        if r["result"] == "sent":
            wait = guard.human_delay("greet") / 1000.0
            print(f"    …打招呼间隔 {int(wait)} 秒", file=sys.stderr)
            time.sleep(wait)

    sent = sum(1 for x in results if x["result"] == "sent")
    summary = {"city": city, "total": len(rows), "sent": sent,
               "daily": guard.counts(), "items": results}
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)
    return summary


def main():
    p = argparse.ArgumentParser(description="按飞书总账补发打招呼")
    p.add_argument("--city", required=True, help="城市过滤,如 苏州")
    p.add_argument("--status", default="待发送,未发送(干跑)",
                   help="要补发的发送状态,逗号分隔")
    p.add_argument("--max", type=int, default=0, help="最多真发几条(0=不限)")
    p.add_argument("--query", default="AI产品经理",
                   help="搜索词,导航到目标城市搜索列表时用")
    p.add_argument("--out", help="结果 JSON 输出路径")
    args = p.parse_args()

    res = run(args.city, [s.strip() for s in args.status.split(",") if s.strip()],
              max_n=args.max, out_path=args.out, query=args.query)
    print(json.dumps({k: v for k, v in res.items() if k != "items"},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
