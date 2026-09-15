#!/usr/bin/env python3
"""chat.py —— 鱼泡聊天页侦察(2026-09-14,yupao-hunter-v1)

🔴 本期只有 scan:只读列出 /chat/ 的会话分类 Tab 与会话概况,零点击。
不点开会话、不读消息、不碰输入框。collect/prepare/reply 留到下期。

事实依据(references/yupao-survey-2026-09-13.md 第五节):
- 唯一入口 https://www.yupao.com/chat/(/user/message、/user/chat 均 404,
  404 页 1~3s 自动跳首页,试错浪费导航预算)
- 会话分类 Tab 共 10 个:全部/新招呼/仅沟通/面试邀约/已交换电话/已交换微信/
  已投递简历/老板发起/我发起/不感兴趣 —— 换联系方式是平台原生一等流程
- 列表只展示近 30 天联系人;当前账号 30 天无联系人,会话项/聊天窗/输入框
  全部未渲染,选择器未获取 → 本脚本不编造聊天窗选择器,空态如实报告

用法:
  chat.py scan              # 导航到 /chat/ 列会话(只读)
  chat.py scan --no-nav     # 已在 /chat/ 页,直接列
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge  # noqa: E402
import guard  # noqa: E402

CHAT_URL = "https://www.yupao.com/chat/"

EXPECTED_TABS = ["全部", "新招呼", "仅沟通", "面试邀约", "已交换电话",
                 "已交换微信", "已投递简历", "老板发起", "我发起", "不感兴趣"]

EMPTY_MARK = "暂无30天内联系人"   # 勘测实测空态文案

# Tab 容器 div.aegah(勘测实测);会话项无实测选择器(无会话未渲染,不猜),
# 只读空态标记与 Tab 列表。
SCAN_JS = (
    "(()=>{"
    "const t=e=>e?(e.textContent||'').replace(/\\s+/g,' ').trim():'';"
    "const tabs=[...document.querySelectorAll('div.aegah')].map(t);"
    "const body=(document.body.textContent||'').replace(/\\s+/g,' ');"
    "return JSON.stringify({url:location.href,tabs:tabs,"
    "empty_state:body.includes('暂无30天内联系人')})})()"
)


def main():
    p = argparse.ArgumentParser(description="鱼泡聊天页会话侦察(只读,零点击)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scan", help="只读列出分类 Tab 与会话概况")
    sc.add_argument("--no-nav", action="store_true", help="已在 /chat/ 页,不导航")
    args = p.parse_args()

    if args.cmd == "scan":
        ok, why = guard.check_hours()
        if not ok:
            raise SystemExit(f"✗ 时段闸门:{why}")
        if not args.no_nav:
            print(f"→ 导航 {CHAT_URL}", file=sys.stderr)
            bridge.navigate(CHAT_URL, new_tab=False)
            guard.pace_sleep()
        url = bridge.page_url() or ""
        if "yupao.com/chat" not in url:
            raise SystemExit(f"✗ 当前页不是鱼泡聊天页: {url}\n"
                             f"  去掉 --no-nav 让我导航,或先手动切到 {CHAT_URL}")
        text = bridge.page_text() or ""
        r = guard.check_page(url, text)
        if r["verdict"] != "ok":
            raise SystemExit(f"✗ 熔断:{r['evidence']}。{r['action']}")
        logged, why = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
        print(f"→ {why}", file=sys.stderr)
        if not logged:
            raise SystemExit(f"✗ 登录闸门:{why}")

        scan = bridge.evaluate(SCAN_JS) or {}
        tabs = scan.get("tabs") or []
        empty = bool(scan.get("empty_state"))
        missing = [tb for tb in EXPECTED_TABS if tb not in tabs]
        if empty:
            note = ("空态:暂无30天内联系人(如实报告)。会话项/聊天窗/输入框未渲染,"
                    "选择器未获取、不编造;首个真实会话出现后补测再谈 collect/reply。")
        else:
            note = ("检测到非空态(可能有会话),但会话项选择器未勘测,本期不读取、"
                    "不点开;先补勘测再加会话列取。")
        print(json.dumps({
            "ok": True, "readonly": True, "clicked": False,
            "note": note,
            "expected_tabs": EXPECTED_TABS, "missing_tabs": missing,
            "login": logged, "scan": scan,
        }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
