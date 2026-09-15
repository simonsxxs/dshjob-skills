#!/usr/bin/env python3
"""greet.py —— 打招呼(路径 A):只点「立即沟通」,不发第二条,留在列表页。

## 做什么

对给定的一组目标岗位(公司 + 岗位名),逐个:

    1. 在**已经加载**的列表里定位那张卡片(不重新搜索、不滚动加载,省额度)
       ⚠️ 但**每条点击前都要重新定位一次** —— 发完招呼 BOSS 会把该岗位从列表刷掉、
       列表重取首屏,预先算好的序号会全体失效(见第 2)步的注释)
    2. 点卡片 → 读右侧详情面板 → **核对标题一致**
       (详情面板读的是"当前选中"那条,没切过去就会给别人的岗位打招呼)
    3. 读 `a.op-btn-chat` 的按钮文字:
         「立即沟通」= 可发
         「继续沟通」= 已经沟通过 → **跳过**,不重复打扰人家
    4. 点它 → 等 2 秒 → 必须出现 `.greet-boss-dialog`,h3 文本为「已向BOSS发送消息」
       没有这个弹窗**不算发送成功** —— 不凭点击返回的 ok 记账
    5. 关弹窗 = 点「取消」,**留在列表页**;绝不点 sure-btn(=「继续沟通」,那是路径 B)
    6. 记 greeted + greets 计数,睡 45~120 秒再做下一个

## 🔴 两条路径,本脚本只走 A

| 路径 | 动作 | 消息数/岗位 | 内容可控 |
|---|---|---|---|
| **A(本脚本)** | 只点「立即沟通」 | 1 | ✗ 只能是你账号里那条预设招呼语 |
| B | 再点「继续沟通」进聊天窗补话术 | 2 | 第 2 条可定制 |

点下去**瞬间就发出去了**,不是打开输入框。所以「只打招呼、不继续沟通」的物理实现
就是:**点立即沟通 → 关掉弹窗 → 停在列表页**。

汇报纪律:走 A 的时候不能说"已发送定制话术",真实说法是"已触发预设招呼语发送"。

## 闸门(两道都要满足才真发)

- `--plan`(**默认**):只看不点。逐个选中卡片、核对标题、报出按钮文字与可用性
- `--send`:真发。**并且**状态文件里 `greetMode` 必须是 `auto`,否则拒绝执行
  (playbook 规矩:切 auto 需要用户单独明确说一次,不由脚本自行决定)
- 每条发送前复检页面风控(security / ban / offline → 整轮立即停)
- 每日打招呼 **10 条**独立额度,超额即停;0:00~7:00 不发

## 用法

    # 侦察:报出每个目标岗位能不能发(不点发送)
    python3 scripts/greet.py --rows /tmp/greet_targets.json

    # 真发(需要 greetMode=auto)
    python3 scripts/greet.py --rows /tmp/greet_targets.json --send --report /tmp/greet_report.json

`--rows` 的格式:`[{"company": "...", "title": "..."}, ...]`
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boss_parse  # noqa: E402
import bridge  # noqa: E402
import guard  # noqa: E402
import hunter_state as hs  # noqa: E402

BUTTON_SEL = "a.op-btn-chat"
DIALOG_SEL = ".greet-boss-dialog"
DIALOG_OK_TEXT = "已向BOSS发送消息"
DIALOG_TITLE_BAD = ["今日沟通次数已达上限", "已达上限", "今日沟通已达上限"]

# 弹窗底部的两个按钮(实测文案)。本脚本只点「留在此页」——留在列表页,换下一个目标。
FOOTER_STAY = "留在此页"        # class 是 a.cancel-btn
FOOTER_CONTINUE = "继续沟通"    # class 是 a.sure-btn = 路径 B,不点

PROBE_SETTLE = (1.2, 2.0)   # 点完卡片等详情面板渲染
SEND_SETTLE = 2.0           # 点完沟通等弹窗出现


# ---------- 页面读取 ----------

def _js(selector):
    return "document.querySelector(%s)" % json.dumps(selector)


def read_button():
    """读详情面板里的沟通按钮。返回 {text, disabled} 或 None。"""
    code = (
        "(()=>{const b=%s;if(!b)return null;"
        "return JSON.stringify({text:(b.innerText||'').replace(/\\s+/g,'').slice(0,10),"
        "cls:(b.className||'').toString(),"
        "disabled:(b.className||'').toString().includes('disabled')||b.hasAttribute('disabled')})})()"
        % _js(BUTTON_SEL)
    )
    return bridge.evaluate(code)


def read_dialog():
    """读打招呼的事后确认弹窗。返回 None 表示没弹窗。"""
    code = (
        "(()=>{const d=%s;if(!d)return null;"
        "const h=d.querySelector('h3');"
        "const foot=Array.from(d.querySelectorAll('.greet-boss-footer a,.greet-boss-footer button'))"
        ".map(e=>(e.innerText||'').replace(/\\s+/g,'')).filter(Boolean);"
        "return JSON.stringify({title:(h?h.innerText:'').replace(/\\s+/g,''),"
        "footer:foot,text:(d.innerText||'').replace(/\\s+/g,' ').slice(0,140)})})()"
        % _js(DIALOG_SEL)
    )
    return bridge.evaluate(code)


def _footer_js(text):
    """构造"弹窗底部文案含 `text` 的那个按钮"的元素表达式。"""
    return ("Array.from(document.querySelectorAll("
            "'%s .greet-boss-footer a,%s .greet-boss-footer button'))"
            ".find(e=>(e.innerText||'').replace(/\\s+/g,'').includes(%s))"
            % (DIALOG_SEL, DIALOG_SEL, json.dumps(text)))


def close_dialog():
    """关掉弹窗 = **留在列表页**,然后换下一个目标。

    弹窗底部只有两个按钮(2026-09-11 实测,`dialog_footer` 记的就是它俩):

    | 按钮 | class | 作用 |
    |---|---|---|
    | **「留在此页」** | `a.cancel-btn` | 关掉弹窗、留在列表页  ← **本脚本只点这个** |
    | 「继续沟通」 | `a.sure-btn` | 跳聊天页、还要自填一条 = 路径 B,用户明确不要 |

    🔴 这里**按文案点「留在此页」**,不是按 class —— 文案是产品语义、稳定,
    class 名会随改版变;而且"按文案找"天然避免点错(找不到就**不点**,
    绝不退化成"点第一个按钮",那可能正好是「继续沟通」)。
    """
    if not read_dialog():
        return {"closed": True, "via": "no-dialog"}

    # 首选:按文案点「留在此页」
    for text in (FOOTER_STAY + "面", FOOTER_STAY):
        try:
            bridge.real_click(js=_footer_js(text))
        except SystemExit:
            continue
        time.sleep(0.6)
        if not read_dialog():
            return {"closed": True, "via": f"text:{text}"}

    # 次选:class 兜底(cancel-btn 就是「留在此页」,实测过)
    for sel in (".greet-boss-dialog .greet-boss-footer a.cancel-btn",
                ".greet-boss-dialog a.cancel-btn"):
        try:
            bridge.real_click(sel)
        except SystemExit:
            continue
        time.sleep(0.6)
        if not read_dialog():
            return {"closed": True, "via": sel}

    # 最后:Esc(协议层关闭动作,比瞎点安全)
    try:
        for t in ("keyDown", "keyUp"):
            bridge.call("cdp", {"method": "Input.dispatchKeyEvent",
                                "params": {"type": t, "key": "Escape", "code": "Escape",
                                           "windowsVirtualKeyCode": 27}})
    except Exception:
        pass
    time.sleep(0.5)
    return {"closed": not read_dialog(), "via": "Escape"}


# ---------- 定位 ----------

def find_card(jobs, company, title):
    """在已加载的卡片里找目标。返回 (序号, 卡片) 或 (-1, None)。"""
    for i, c in enumerate(jobs):
        if c.get("company") == company and c.get("title") == title:
            return i, c
    # 公司名被列表截断成「杭州阿尔飞思机器...」时,退化为前缀匹配
    for i, c in enumerate(jobs):
        if c.get("title") == title and (c.get("company") or "").startswith(company[:6]):
            return i, c
    for i, c in enumerate(jobs):
        if c.get("title") == title:
            return i, c
    return -1, None


def select_card(idx, expect_title):
    """点卡片选中它,并核对详情面板是不是切过去了。"""
    bridge.real_click(
        js="document.querySelectorAll(%s)[%d]" % (json.dumps(bridge.CARD_SEL), idx),
        fx=0.55, fy=0.85)
    for attempt in range(3):
        time.sleep(PROBE_SETTLE[0] if attempt == 0 else PROBE_SETTLE[1])
        det = bridge.fetch_detail()
        if det.get("ok") and boss_parse.same_job(det.get("title"), expect_title):
            return det, True
    return det, False


# ---------- 复检 ----------

def preflight():
    """每条发送前都要跑一遍风控复检。返回 (ok, verdict_dict)。"""
    v = guard.check_page(url=bridge.page_url(), text=bridge.page_text(exclude_detail=True))
    return v.get("verdict") == "ok", v


# ---------- 主流程 ----------

def run(rows, send=False, max_n=0, report_path=None, quiet=False):
    hours_ok, hours_reason = guard.check_hours()
    if not hours_ok:
        raise SystemExit(f"✗ 时段闸门:{hours_reason} —— 正常人在睡觉,这个点跑等于自报机器人")

    st = hs.load()
    mode = st.get("greetMode", "dry_run")
    if send and mode != "auto":
        raise SystemExit(
            f"✗ 拒绝真发:状态文件里 greetMode = {mode},不是 auto。\n"
            f"  切 auto 需要用户单独明确说一次(见 references/greeting-playbook.md 一、六节),\n"
            f"  之后再跑一次。当前命令是安全的侦察模式,没有发出任何消息。")

    done_greets = st.get("daily", {}).get("greets", 0)
    limit = guard.effective_limit("greets")
    if done_greets >= limit:
        raise SystemExit(f"✗ 今日打招呼额度已满 {done_greets}/{limit},明天再来")

    # 自己把标签页选到列表页,不依赖调用方。
    # 🔴 2026-09-11:同时开着聊天页时,`find_tab "zhipin.com"` 会在两个页之间交替,
    #    有一半概率选中聊天页 → fetch_jobs() 读到 0 张卡,看着像掉线。
    #    详见 bridge.select_known_tab 的注释。
    bridge.select_known_tab(bridge.JOBS_TAB, "职位列表页")

    jobs = bridge.fetch_jobs()
    if not jobs:
        raise SystemExit("✗ 列表页读到 0 张卡 —— 先确认浏览器停在 BOSS 职位列表页且已登录")
    if not quiet:
        print(f"列表已加载 {len(jobs)} 张卡 | 模式 = {'真发' if send else '侦察(不发送)'} | "
              f"今日已打招呼 {done_greets}/{limit}", file=sys.stderr)

    if max_n:
        rows = rows[:max_n]

    out = []
    for n, r in enumerate(rows, 1):
        company, title = r.get("company", ""), r.get("title", "")
        key = f"{company}|{title}"
        rec = {"company": company, "title": title, "key": key,
               "path": "A", "messages": 0}
        tag = f"[{n}/{len(rows)}] {company} · {title[:26]}"

        # 1) 去重:已经招呼过的岗位不再打扰
        if key in (st.get("greeted") or {}):
            rec.update(result="skip_greeted",
                       note=f"已于 {st['greeted'][key]} 招呼过,不重复发")
            print(f"{tag} → 跳过(已招呼过)", file=sys.stderr)
            out.append(rec)
            continue

        # 2) 定位卡片 —— **每次都重新读一遍列表**
        #
        # 🔴 2026-09-11 实测 bug:打招呼会让 BOSS **把该岗位从列表里刷掉,列表重取首屏**。
        #    实测发完 2 条后,列表从 75 张掉回 15 张,于是开跑时算好的序号全部失效,
        #    第 3 条直接崩在 `querySelectorAll("li.job-card-box")[56]` 上(元素不存在)。
        #    所以序号**不能复用**,每次点击前都要重新定位。
        #    `fetch_jobs()` 只是读 DOM,不消耗浏览额度。
        jobs = bridge.fetch_jobs()
        if not jobs:
            rec.update(result="list_empty",
                       note="重新读列表读到 0 张 —— 列表可能正好在重渲染,本条跳过")
            print(f"{tag} → ⚠ 重新读列表读到 0 张,跳过", file=sys.stderr)
            out.append(rec)
            continue

        idx, card = find_card(jobs, company, title)
        if idx < 0:
            rec.update(result="card_not_found",
                       note="当前列表页没有这张卡(列表可能已刷新,重新加载后再跑)")
            print(f"{tag} → 列表里找不到这张卡", file=sys.stderr)
            out.append(rec)
            continue
        rec["card_index"] = idx

        # 3) 选中 + 核对标题
        det, same = select_card(idx, title)
        if not same:
            rec.update(result="detail_mismatch", messages=0,
                       detail_title=(det or {}).get("title", ""),
                       note=(f"详情面板显示的是「{(det or {}).get('title','')}」,"
                             f"与目标岗位不一致 —— 绝不对着别人的岗位点沟通"))
            print(f"{tag} → ✗ 详情没切过去,放弃这条", file=sys.stderr)
            out.append(rec)
            continue

        # 4) 读按钮状态
        btn = read_button()
        if not btn:
            rec.update(result="no_button", note="详情面板里没有 a.op-btn-chat")
            print(f"{tag} → ✗ 找不到沟通按钮", file=sys.stderr)
            out.append(rec)
            continue
        rec["button_text"] = btn["text"]
        rec["button_disabled"] = bool(btn["disabled"])

        if "继续沟通" in btn["text"]:
            rec.update(result="skip_contacted",
                       note="按钮是「继续沟通」= 此前已沟通过,不重复打扰")
            print(f"{tag} → 跳过(已沟通过)", file=sys.stderr)
            out.append(rec)
            continue
        if "立即沟通" not in btn["text"]:
            rec.update(result="unexpected_button",
                       note=f"按钮文案是「{btn['text']}」,不是预期的「立即沟通」,不动它")
            print(f"{tag} → ✗ 按钮文案异常:{btn['text']}", file=sys.stderr)
            out.append(rec)
            continue

        if not send:
            rec.update(result="ready", note="可发(侦察模式,未点击)")
            print(f"{tag} → 可发 ✓(侦察模式,没点)", file=sys.stderr)
            out.append(rec)
            continue

        # 5) 真发:先复检风控
        ok, v = preflight()
        if not ok:
            rec.update(result="stopped_risk", note=f"风控复检 {v['verdict']}:{v['evidence']}")
            out.append(rec)
            print(f"\n⛔ 风控复检未通过({v['verdict']}:{v['evidence']})—— 整轮停止。"
                  f"{v['action']}", file=sys.stderr)
            break

        # 6) 额度
        c = guard.count("greets")
        if c["exceeded"]:
            rec.update(result="stopped_limit",
                       note=f"每日打招呼额度已到 {c['count']}/{c['limit']}")
            out.append(rec)
            print(f"\n⛔ 今日打招呼已到 {c['count']}/{c['limit']},停止", file=sys.stderr)
            break

        # 7) 点「立即沟通」
        try:
            bridge.real_click(BUTTON_SEL)
        except SystemExit as e:
            guard.count("greets", -1)      # 没发出去就把刚记的撤回
            rec.update(result="click_failed", note=str(e))
            print(f"{tag} → ✗ 点击失败:{e}", file=sys.stderr)
            out.append(rec)
            continue

        # 8) 权威判据:必须出现「已向BOSS发送消息」弹窗
        time.sleep(SEND_SETTLE)
        dlg = read_dialog()
        if not dlg:
            rec.update(result="no_dialog", messages=0,
                       note="点了但没弹确认框 —— 不算发送成功,人工去 BOSS 消息页核对")
            print(f"{tag} → ⚠ 没弹确认框,记失败(不凭点击返回值记账)", file=sys.stderr)
            out.append(rec)
            continue
        if DIALOG_OK_TEXT not in dlg["title"]:
            rec.update(result="dialog_unexpected", messages=0,
                       dialog=dlg, note=f"弹窗标题是「{dlg['title']}」,不是已发送 —— 停下来报告")
            print(f"{tag} → ⛔ 弹窗异常:{dlg['title']} —— 整轮停止,人工确认",
                  file=sys.stderr)
            out.append(rec)
            close_dialog()
            break

        # 9) 发送成功 → 关弹窗(留列表页,不点「继续沟通」)+ 记账
        close = close_dialog()
        rec.update(result="sent", messages=1, dialog_title=dlg["title"],
                   dialog_footer=dlg.get("footer"), closed=close)
        hs.patch(greeted=dict(st.get("greeted") or {}, **{
            key: time.strftime("%Y-%m-%d %H:%M:%S")}))
        st = hs.load()
        print(f"{tag} → ✓ 已触发预设招呼语发送(1 条),弹窗已关:{close.get('via')}",
              file=sys.stderr)
        out.append(rec)

        # 10) 下一条之前睡够
        if n < len(rows):
            wait = guard.human_delay("greet") / 1000.0
            print(f"    …间隔 {int(wait)} 秒", file=sys.stderr)
            time.sleep(wait)

    summary = {
        "mode": "send" if send else "plan",
        "greetMode": mode,
        "total": len(out),
        "sent": sum(1 for r in out if r["result"] == "sent"),
        "ready": sum(1 for r in out if r["result"] == "ready"),
        "skipped": sum(1 for r in out if r["result"].startswith("skip")),
        "failed": sum(1 for r in out
                      if r["result"] not in ("sent", "ready") and not r["result"].startswith("skip")),
        "daily": guard.counts(),
        "items": out,
    }
    if report_path:
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=1)
        print(f"报告已写入 {report_path}", file=sys.stderr)
    return summary


def main():
    p = argparse.ArgumentParser(description="打招呼(路径 A:只点立即沟通,留在此页)")
    p.add_argument("--rows", required=True, help='目标岗位 JSON:[{"company":..,"title":..}]')
    p.add_argument("--send", action="store_true",
                   help="真发。默认只看不点;还需状态里 greetMode=auto")
    p.add_argument("--max", type=int, default=0, help="最多处理几条")
    p.add_argument("--report", help="把结果 JSON 写到文件")
    args = p.parse_args()

    rows = json.load(open(args.rows, encoding="utf-8"))
    if isinstance(rows, dict):
        rows = rows.get("rows") or rows.get("items") or []
    res = run(rows, send=args.send, max_n=args.max, report_path=args.report)
    print(json.dumps({k: v for k, v in res.items() if k != "items"},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
