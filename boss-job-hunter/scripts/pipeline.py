#!/usr/bin/env python3
"""pipeline.py —— 一条龙流水线:搜索 → 滑动 → 命中即点开采集 → 立即打招呼

## 这套流程是用户 2026-09-11 明确指定的

> "在筛选之后进行搜索,出现职位列表。只要滑动触发了符合的岗位名称,
>  就点击进去查看职位描述并进行采集,接着进行沟通。
>  将这一套动作全部做完,然后再进行后续的步骤。"

和旧流程的区别 —— 旧流程把「采集」和「打招呼」拆成两个阶段:

    旧: 滚完 300 张 → 统一筛 → 批量点开读 57 条 JD → ……(隔很久)…… → 最后统一发

    新: 滑出一批 → 命中一条 → **就地采集它 + 就地打招呼** → 再滑下一批

新流程每一环都贴合列表的真实节奏,不会出现"采集时看到的列表"和
"打招呼时的列表"不是同一个的错位。

## 🔴 必须处理的三个平台行为(实测,不处理就会崩)

1. **打完招呼,列表会被刷掉、重取首屏**(实测 75 张 → 15 张)。
   所以每条处理完都要**重读列表**;目标掉出已加载范围时**重新滚动加载**
   —— 这一段是**额外浏览额度**,必须记账,不能装看不见。
2. **卡片序号易失** —— 每次点击前重新 `fetch_jobs()` 定位,
   绝不复用循环开头算好的序号(见 SKILL.md「已犯过的错」第 8 条)。
3. **详情面板没切过去 = 拿到的是别人的 JD** —— 点开后必须 `same_job()` 核对;
   核对不过**既不采集也不打招呼**,直接跳过。

## 用法

    # 1) 不发送,只走「滑动 → 命中 → 采集」并把候选报出来
    python3 scripts/pipeline.py --url "<搜索页URL>" \
        --match "AI|人工智能|大模型,产品经理|产品运营|产品助理" \
        --exclude "兼职,实习,数据标注,训练师" --out /tmp/pipe.json

    # 2) 真发(需要状态里 greetMode=auto,且用户单独明确说过一次)
    python3 scripts/pipeline.py --url "<搜索页URL>" --match "..." --exclude "..." \
        --send --max 4 --out /tmp/pipe.json

`--max N` 限制**本轮到第几个岗位就收工**(打招呼额度、时段、风控任一触发也会停)。
"""

import argparse
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boss_parse  # noqa: E402
import bridge  # noqa: E402
import store as fs  # noqa: E402
import filter as flt  # noqa: E402
import greet as gt  # noqa: E402
import guard  # noqa: E402
import hunter_state as hs  # noqa: E402

CITY = "苏州"        # run() 会按搜索 URL 的 city 参数反查覆盖

BATCH = 15            # BOSS 一次懒加载 15 张卡
MAX_BATCHES = 40      # 滚动批数上限(300 张 ≈ 20 批,留一倍余量)
SETTLE_FIRST = 1.2    # 点开卡片后等详情面板渲染
SETTLE_RETRY = 2.2
REVEAL_WAIT = 0.8     # 滚进视口后等布局稳定


def _reveal(idx):
    """把第 idx 张卡片滚进视口中央。

    🔴 2026-09-11 实测踩到:`real_click` 走的是 CDP `Input.dispatchMouseEvent`,
    按**坐标**派发鼠标事件。卡片不在视口内时坐标落在视口外,点击**不生效**,
    表现为"点了但详情面板没切过去" → `same_job()` 核对失败 → 被记成
    `detail_mismatch`。所以点之前必须先把卡片滚到可见区域。

    用 `behavior:'instant'` 同步完成(默认的 `'auto'` 是平滑滚动,会跨多帧,
    evaluate 返回时 rect 还是"动画进行中"的,坐标错)。
    """
    try:
        bridge.evaluate(
            "(()=>{const e=document.querySelectorAll(%s)[%d];"
            "if(!e)return 0;e.scrollIntoView({block:'center',behavior:'instant'});return 1})()"
            % (json.dumps(bridge.CARD_SEL), idx))
    except SystemExit:
        return False
    time.sleep(REVEAL_WAIT)
    return True


def _find_index(company, title):
    """在**当前**列表里重新定位目标卡片(列表可能已经重排)。"""
    for j, c in enumerate(bridge.fetch_jobs()):
        if (c.get("company"), c.get("title")) == (company, title):
            return j
    for j, c in enumerate(bridge.fetch_jobs()):
        if c.get("title") == title:
            return j
    return -1


# ---------- 单条处理 ----------

def process_one(idx, card, hits, send, click_mode="real"):
    """对一张命中的卡片:点开 → 核对 → 采集 → 打招呼。返回 (记录, 下一动作)。

    click_mode:
      real      —— CDP 真实鼠标事件(isTrusted=true),打招呼必须用它;
      synthetic —— `el.click()` 合成点击。🔴 仅在"渲染面被遮挡"(锁屏/窗口后台)
                   时作为采集降级:实测详情面板切换不校验 isTrusted,合成点击有效;
                   而真实输入在遮挡状态下完全送不进页面。打招呼仍必须 real。
    """
    company, title = card.get("company", ""), card.get("title", "")
    key = f"{company}|{title}"
    rec = {
        "company": company, "title": title, "key": key,
        "salary": card.get("salary", ""), "area": card.get("area", ""),
        "url": card.get("url", ""), "match_hits": hits,
        "jd": "", "address": "", "verified": False,
        "greet_result": "", "note": "",
    }

    # 1) 点开卡片 = 一次浏览额度
    c = guard.count("cards")
    if c["exceeded"]:
        rec["greet_result"] = "stopped_limit_cards"
        rec["note"] = f"浏览额度已到 {c['count']}/{c['limit']}"
        return rec, "stop"

    # 2) 点开 + 读详情面板 + 核对标题(核不过是别人的 JD,既不采也不发)
    #    每次重试都**先重新定位再重新滚进视口** —— 列表可能已重排,序号会变
    det, verified = None, False
    for attempt in range(3):
        if attempt > 0:
            j = _find_index(company, title)
            if j >= 0:
                idx = j
        _reveal(idx)
        try:
            if click_mode == "synthetic":
                oc = bridge.evaluate(
                    "(()=>{const e=document.querySelectorAll(%s)[%d];"
                    "if(!e)return 0;e.scrollIntoView({block:'center',behavior:'instant'});"
                    "e.click();return 1})()"
                    % (json.dumps(bridge.CARD_SEL), idx))
                oc = int(oc) if str(oc).isdigit() else 0
                if not oc and attempt == 2:
                    rec["greet_result"] = "card_click_failed"
                    rec["note"] = "合成点击找不到卡片"
                    guard.count("cards", -1)
                    return rec, "next"
            else:
                bridge.real_click(
                    js="document.querySelectorAll(%s)[%d]" % (json.dumps(bridge.CARD_SEL), idx),
                    fx=0.55, fy=0.85)
        except SystemExit as e:
            rec["note"] = str(e)
            if attempt == 2:
                guard.count("cards", -1)
                rec["greet_result"] = "card_click_failed"
                return rec, "next"
            continue
        time.sleep(SETTLE_FIRST if attempt == 0 else SETTLE_RETRY)
        det = bridge.fetch_detail()
        if det.get("ok") and boss_parse.same_job(det.get("title"), title):
            verified = True
            break

    rec["jd"] = (det or {}).get("jd", "")
    rec["address"] = (det or {}).get("address", "")
    rec["detail_salary"] = (det or {}).get("salary", "")
    rec["verified"] = verified
    if not verified:
        rec["greet_result"] = "detail_mismatch"
        rec["note"] = (f"详情面板显示「{(det or {}).get('title', '')}」,与卡片"
                       f"「{title}」不一致 —— JD 可能张冠李戴,跳过")
        return rec, "next"

    hs.mark_seen(company, title)

    # 2.5) 立即落飞书总账(用户 2026-09-11 指令:每点开一张卡就采集进飞书,然后才打招呼)
    #      铁律 2「飞书表 = 唯一总账」→ 写失败就不打招呼,断账的消息发出去没处对账
    #      错误 11:写前先查重,同一 公司+岗位 只允许一行(重遇已发过的卡不再新写)
    try:
        rid = fs.find_by_key(company, title)
        if rid:
            rec["feishu_id"] = rid
            rec["feishu_note"] = "已有行,未重复写入"
        else:
            rid = fs.create_row(fs.row_cells(
                title, company, card.get("salary", ""), CITY, rec["address"],
                hits, rec["url"], rec["jd"],
                "待发送" if send else "未发送(干跑)"))
            rec["feishu_id"] = rid
            print(f"    …已写入飞书 {rid}", file=sys.stderr)
    except SystemExit as e:
        rec["greet_result"] = "feishu_write_failed"
        rec["note"] = f"飞书写入失败,按铁律不打招呼 → {str(e)[:140]}"
        return rec, "next"

    # 3) 打招呼
    if not send:
        rec["greet_result"] = "plan"
        rec["note"] = "采集完成(侦察模式,未发送)"
        return rec, "next"

    st = hs.load()
    if key in (st.get("greeted") or {}):
        rec["greet_result"] = "skip_greeted"
        rec["note"] = f"已于 {st['greeted'][key]} 招呼过"
        return rec, "next"

    hours_ok, why = guard.check_hours()
    if not hours_ok:
        rec["greet_result"] = "stopped_hours"
        rec["note"] = why
        return rec, "stop"

    btn = gt.read_button()
    if not btn:
        rec["greet_result"] = "no_button"
        return rec, "next"
    if "继续沟通" in btn["text"]:
        rec["greet_result"] = "skip_contacted"
        rec["note"] = "按钮是「继续沟通」= 此前已沟通过,不重复打扰"
        return rec, "next"
    if "立即沟通" not in btn["text"]:
        rec["greet_result"] = "unexpected_button"
        rec["note"] = f"按钮文案是「{btn['text']}」,不动它"
        return rec, "next"

    # 4) 风控复检 + 额度(点之前查余额,发送成功后才记账)
    v = guard.check_page(url=bridge.page_url(), text=bridge.page_text(exclude_detail=True))
    if v.get("verdict") != "ok":
        rec["greet_result"] = "stopped_risk"
        rec["note"] = f"{v['verdict']}:{v['evidence']}"
        return rec, "stop"

    done = hs.load().get("daily", {}).get("greets", 0)
    limit = guard.effective_limit("greets")
    if done >= limit:
        rec["greet_result"] = "stopped_limit_greets"
        rec["note"] = f"今日打招呼额度已满 {done}/{limit}"
        return rec, "stop"

    # 5) 点「立即沟通」→ 必须出现「已向BOSS发送消息」弹窗才算成功
    try:
        bridge.real_click(gt.BUTTON_SEL)
    except SystemExit as e:
        rec["greet_result"] = "click_failed"
        rec["note"] = str(e)
        return rec, "next"

    time.sleep(gt.SEND_SETTLE)
    dlg = gt.read_dialog()
    if not dlg:
        rec["greet_result"] = "no_dialog"
        rec["note"] = "点了但没弹确认框 —— 不算发送成功,去 BOSS 消息页核对"
        return rec, "next"
    if gt.DIALOG_OK_TEXT not in dlg["title"]:
        rec["greet_result"] = "dialog_unexpected"
        rec["note"] = f"弹窗标题是「{dlg['title']}」—— 停下来报告"
        gt.close_dialog()
        return rec, "stop"

    close = gt.close_dialog()          # 只点「留在此页」,留在列表页
    rec["greet_result"] = "sent"
    rec["dialog_footer"] = dlg.get("footer")
    rec["closed_via"] = (close or {}).get("via")
    guard.count("greets")
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    hs.patch(greeted=dict(hs.load().get("greeted") or {}, **{key: ts}))

    # 5.5) 发送状态回写飞书(先创建过才有 id);回写失败只报告,不撤回已发的招呼
    if rec.get("feishu_id"):
        try:
            fs.mark_sent(rec["feishu_id"], ts)
            print(f"    …飞书已标记「已发送」{ts}", file=sys.stderr)
        except SystemExit as e:
            rec["note"] = f"招呼已发,但飞书回写失败,需人工核对 → {str(e)[:140]}"
    return rec, "next"


# ---------- 主循环 ----------

def run(url, match, exclude, send=False, max_n=0, out_path=None, quiet=False,
        must_arg=None, click_mode="real", with_resume=False):
    """写屏幕阶段全程持有浏览器锁(board 模式;其他后端为空操作)。"""
    fs.browser_lock_acquire(wait_sec=30)
    try:
        return _run_impl(url, match, exclude, send=send, max_n=max_n,
                         out_path=out_path, quiet=quiet, must_arg=must_arg,
                         click_mode=click_mode, with_resume=with_resume)
    finally:
        fs.browser_lock_release()


def _run_impl(url, match, exclude, send=False, max_n=0, out_path=None, quiet=False,
              must_arg=None, click_mode="real", with_resume=False):
    hours_ok, hours_reason = guard.check_hours()
    if not hours_ok:
        raise SystemExit(f"✗ 时段闸门:{hours_reason}")

    st = hs.load()
    mode = st.get("greetMode", "dry_run")
    if send and mode != "auto":
        raise SystemExit(
            f"✗ 拒绝真发:状态里 greetMode = {mode},不是 auto。\n"
            f"  切 auto 需要用户单独明确说一次(references/greeting-playbook.md),"
            f"之后再跑。当前命令是安全的侦察模式,没有发出任何消息。")

    groups = flt.parse_match(match)
    excludes = [w.strip() for w in exclude.split(",") if w.strip()]

    global CITY
    # 🔴 2026-09-12 南京轮事故:同域两个列表页(苏州/南京)时 find_tab 交替,
    # evaluate 读 A 页、鼠标点 B 页(鼠标永远派发给"激活中"的标签页)。
    # 所以:城市码必须先定,选页时 must=城市码 钉死;选完 bridge 内部会
    # Page.bringToFront 激活,保证"读的页 == 点的页"。
    m0 = re.search(r"[?&]city=(\d+)", url or "")
    must = must_arg or (m0.group(1) if m0 else None)
    navved = False

    def _pick():
        bridge.select_known_tab(bridge.JOBS_TAB, "职位列表页", must=must)

    try:
        _pick()
    except SystemExit:
        if not url:
            raise
        if not quiet:
            print(f"没有含 {must} 的列表页标签,导航过去", file=sys.stderr)
        bridge.navigate(url)
        time.sleep(4)
        _pick()

    cur = bridge.page_url()
    if url and url not in cur:
        if not quiet:
            print(f"导航到搜索页:{url}", file=sys.stderr)
        bridge.navigate(url)
        navved = True
        time.sleep(4)
        _pick()
        cur = bridge.page_url()

    m = re.search(r"[?&]city=(\d+)", cur or "")
    if m:
        codes = json.load(open(os.path.join(os.path.dirname(
            os.path.abspath(__file__)), "boss_cities.json"), encoding="utf-8"))
        CITY = next((n for n, c in codes.items() if c == m.group(1)), CITY)
    if not quiet:
        print(f"城市口径 = {CITY}", file=sys.stderr)

    navved = False
    cur = bridge.page_url()
    if url and url not in cur:
        if not quiet:
            print(f"导航到搜索页:{url}", file=sys.stderr)
        bridge.navigate(url)
        navved = True
        time.sleep(4)

    jobs = bridge.fetch_jobs()
    if not jobs:
        time.sleep(3)
        jobs = bridge.fetch_jobs()
    if not jobs:
        raise SystemExit("✗ 列表页读到 0 张卡 —— 确认浏览器停在 BOSS 列表页且已登录")
    if navved:
        guard.count("cards", len(jobs))     # 首屏 15 张也要记账
    if not quiet:
        print(f"起始已加载 {len(jobs)} 张卡 | 模式 = "
              f"{'真发' if send else '侦察(不发送)'} | 额度 {guard.counts()}", file=sys.stderr)

    results, handled, exhausted, batch = [], set(), False, 0
    stop_reason = ""

    while True:
        # 每轮都重读列表:打完招呼 BOSS 会把它刷掉并重取首屏,
        # 序号和卡片数都不能跨轮复用。
        jobs = bridge.fetch_jobs()
        if not jobs:
            time.sleep(2)
            jobs = bridge.fetch_jobs()
            if not jobs:
                stop_reason = "list_empty"
                break

        # 挑出「标题命中 且 本轮没处理过」的卡(按 DOM 序号升序)
        cands = []
        for i, c in enumerate(jobs):
            k = f"{c.get('company', '')}|{c.get('title', '')}"
            if k in handled:
                continue
            ok, hh = flt.match_title(c.get("title"), groups, excludes, c.get("salary", ""))
            if ok:
                cands.append((i, c, hh))

        if cands:
            i, card, hh = cands[0]
            rec, action = process_one(i, card, hh, send, click_mode)
            handled.add(rec["key"])
            results.append(rec)
            if not quiet:
                print(f"[{len(results)}] {rec['company']} · {rec['title'][:28]} → "
                      f"{rec['greet_result']}"
                      + (f" | {rec['note']}" if rec.get("note") else ""), file=sys.stderr)
            if action == "stop":
                stop_reason = rec["greet_result"]
                break
            if max_n and len(results) >= max_n:
                stop_reason = "max_reached"
                break
            # 打招呼之后列表可能被刷掉,顺手给个短歇
            if rec["greet_result"] == "sent":
                wait = guard.human_delay("greet") / 1000.0
                if not quiet:
                    print(f"    …打招呼间隔 {int(wait)} 秒", file=sys.stderr)
                time.sleep(wait)
            continue

        # 当前已加载的卡里没有未处理的候选 → 滑一批
        if exhausted:
            stop_reason = "exhausted"
            break
        r = bridge.scroll_load(target_cards=len(jobs) + BATCH, log_every=0)
        guard.count("cards", r["loaded"] or 0)
        batch += 1
        if not quiet:
            print(f"  …滑动第 {batch} 批:{len(jobs)} → {r['end']} 张"
                  f"{'(到底)' if r['at_bottom'] else ''}", file=sys.stderr)
        if r["at_bottom"]:
            exhausted = True
        if batch >= MAX_BATCHES:
            exhausted = True

    sent = [r for r in results if r["greet_result"] == "sent"]
    verified = [r for r in results if r["verified"]]
    summary = {
        "mode": "send" if send else "plan",
        "greetMode": mode,
        "stop_reason": stop_reason or "done",
        "next_action": _next_action(stop_reason or "done"),
        "processed": len(results),
        "collected": len(verified),
        "sent": len(sent),
        "daily": guard.counts(),
        "items": results,
    }
    if with_resume:
        import profile as prof
        rt = prof.load().get("resume_text", "")
        summary["resume_text"] = rt[:2000]
        if not rt and not quiet:
            print("⚠ --with-resume 但 profile.json 没有 resume_text", file=sys.stderr)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)
        if not quiet:
            print(f"结果已写入 {out_path}", file=sys.stderr)
    # 推送运行仪表到看板「自动求职」页(board 模式生效,其他后端空操作)
    fs.set_meta("boss", {"daily": summary["daily"], "mode": summary["mode"],
                         "greetMode": summary["greetMode"],
                         "stop_reason": summary["stop_reason"]})
    return summary


def _next_action(stop_reason):
    """投递完成后的动作建议(2026-09-13 v2,config.flow.after_greet)。

    auto_reply → Agent 直接进 chat 回复链;ask → 问用户一次;no/done → 收工。
    风控停(security/ban/stopped_risk)一律 hold,不自动接回复。
    """
    try:
        cfg_path = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "config.json")
        with open(cfg_path, encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        cfg = {}
    ag = (cfg.get("flow") or {}).get("after_greet", "ask")
    sr = stop_reason or ""
    if "risk" in sr or "security" in sr or "ban" in sr:
        return "hold_risk_stop"
    return {"auto_reply": "auto_reply", "ask": "ask", "no": "done"}.get(ag, "ask")


def main():
    p = argparse.ArgumentParser(
        description="一条龙:滑动 → 命中即点开采集 → 立即打招呼")
    p.add_argument("--url", help="搜索页 URL(不给则用当前页,不重新导航)")
    p.add_argument("--match", default="", help="命中规则,A|B,C(逗号=且,竖线=或)")
    p.add_argument("--exclude", default="", help="排除词,逗号分隔")
    p.add_argument("--send", action="store_true",
                   help="真发。默认只看不点;还需状态里 greetMode=auto")
    p.add_argument("--max", type=int, default=0, help="最多处理几个岗位")
    p.add_argument("--out", help="把采集结果写到文件")
    p.add_argument("--must", default=None,
                   help="选页硬校验:当前页 URL 必须含此串(如城市码 101190100),防止同域多列表页串页")
    p.add_argument("--click-mode", default="real", choices=["real", "synthetic"],
                   help="synthetic=锁屏/遮挡时的采集降级模式(打招呼仍需 real)")
    p.add_argument("--quiet", action="store_true")
    p.add_argument("--with-resume", action="store_true",
                   help="summary 里附 profile.json 的简历(截断 2000 字),供人岗匹配复核")
    args = p.parse_args()

    res = run(args.url, args.match, args.exclude, send=args.send,
              max_n=args.max, out_path=args.out, quiet=args.quiet,
              must_arg=args.must, click_mode=args.click_mode,
              with_resume=args.with_resume)
    print(json.dumps({k: v for k, v in res.items() if k != "items"},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
