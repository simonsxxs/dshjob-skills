#!/usr/bin/env python3
"""等待用户登录 BOSS —— 打开登录窗口 + 轮询到检测出「已登录」为止。

## 为什么需要它

BOSS 求职端强依赖登录态。未登录时:
  - 薪资被遮蔽成 `**-**元`(元素 `.zp-hide-salary-text`)
  - 职位描述只给开头,底部是「登录查看完整内容」
  - **没有「立即沟通」按钮** —— 打招呼链路整条不可用

而登录只能由用户手动完成(微信扫码 / 短信验证码)。agent 不能代填账号密码、
不能绕验证码,也不该反复重试(重试本身就会被风控记一笔)。
所以这里做成一道「等待闸门」:把登录窗口推到用户面前 → 挂起轮询 →
一旦检测到登录成功就返回,让主流程继续。

## 用法

    python3 scripts/wait_login.py                 # 检测 → 需要就打开登录窗口 → 等
    python3 scripts/wait_login.py --open          # 明确要求先打开登录入口
    python3 scripts/wait_login.py --timeout 900 --poll 5
    python3 scripts/wait_login.py --no-open       # 只检测,不主动开窗口

退出码:
    0  已登录,可以继续
    1  等待超时(用户还没登录)—— 提示用户后重跑即可,不要自称已登录
    2  命中风控/封禁 —— 立即停,需人工确认账号状态
    3  环境错误(daemon 连不上等)

## 登录判据(2026-09-11 实测校准)

未登录时导航栏 `.user-nav` 文本为「我要招聘 我要找工作 登录/注册」、`imgs=0`;
登录页 URL 是 `/web/user/`,标题为「微信扫码 安全登录」。

判定为已登录需**同时**满足:
    1. 不在登录页(`/web/user/`、含 `login` 的 URL)
    2. `.user-nav` 内不含「登录/注册」

第 2 条是主判据;第 1 条是防误判——登录页本身没有 `.user-nav`,
若只看第 2 条,登录页会被误判成"已登录"而直接放行。
"""

import argparse
import sys
import time
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import bridge  # noqa: E402
import guard   # noqa: E402

JOBS_URL = "https://www.zhipin.com/web/geek/jobs"
LOGIN_URL = "https://www.zhipin.com/web/user/"
LOGIN_BTN = ".header-login-btn"

PROBE_JS = r"""
(() => {
  const href = location.href;
  const nav = document.querySelector('.user-nav');
  const navText = nav ? (nav.innerText || '').replace(/\s+/g, ' ').trim() : '';
  const bodyTop = document.body
    ? (document.body.innerText || '').replace(/\s+/g, ' ').slice(0, 4000) : '';
  const onLoginPage = /\/web\/user\//.test(href) || /login/i.test(href);
  const navHasLogin = navText.indexOf('登录/注册') >= 0;
  const navImgs = nav ? nav.querySelectorAll('img').length : 0;
  return JSON.stringify({
    href: href,
    onLoginPage: onLoginPage,
    navHasLogin: navHasLogin,
    bodyHasLogin: bodyTop.indexOf('登录/注册') >= 0,
    hideSalary: !!document.querySelector('.zp-hide-salary-text'),
    navImgs: navImgs,
    navText: navText.slice(0, 120),
    loggedIn: !onLoginPage && !navHasLogin
  });
})()
"""


def probe():
    """读一次页面,返回登录态字典。"""
    try:
        d = bridge.evaluate(PROBE_JS)
    except SystemExit:
        raise
    return d if isinstance(d, dict) else None


def is_logged_in(info):
    return bool(info and info.get("loggedIn"))


def describe(info):
    if not info:
        return "读不到页面状态"
    if info.get("onLoginPage"):
        return "当前在登录页 —— 等你扫码或输入验证码"
    if info.get("navHasLogin"):
        return "导航栏仍是「登录/注册」—— 还没登录成功"
    return "已登录"


def check_risk(info):
    """登录过程中也要盯风控:验证码页/登录页可能直接就是限制页。"""
    try:
        text = bridge.page_text()
    except SystemExit:
        return None
    url = (info or {}).get("href", "")
    return guard.check_page(url=url, text=text or "")


def open_login_entry():
    """把登录窗口推到用户面前。

    优先在职位页用 CDP 真实点击 `.header-login-btn`(真实鼠标事件,且不多开标签页);
    页面上没有这个按钮时退回直接导航登录页。
    """
    try:
        pos = bridge.element_pos(selector=LOGIN_BTN)
    except Exception:
        pos = None
    if pos:
        bridge.real_click(selector=LOGIN_BTN)
        return "clicked"
    bridge.navigate(LOGIN_URL, new_tab=False)
    return "navigated"


def go_back_to_jobs(back_to):
    """登录成功后回到职位列表页(登录页 URL 停在 /web/user/,不能直接开工)。"""
    if not back_to:
        return False
    try:
        cur = bridge.page_url()
    except SystemExit:
        cur = ""
    if isinstance(cur, str) and "/web/geek/jobs" in cur:
        return False
    bridge.navigate(back_to, new_tab=False)
    time.sleep(3)
    return True


def main():
    ap = argparse.ArgumentParser(description="等待用户登录 BOSS")
    ap.add_argument("--timeout", type=int, default=600, help="最长等待秒数(默认 600)")
    ap.add_argument("--poll", type=int, default=5, help="轮询间隔秒数(默认 5)")
    ap.add_argument("--open", action="store_true", help="未登录时主动打开登录入口")
    ap.add_argument("--no-open", action="store_true", help="只检测,不主动打开登录窗口")
    ap.add_argument("--back-to", default=JOBS_URL,
                    help="登录成功后要回到的页面;传空串则停在原地")
    args = ap.parse_args()

    t0 = time.monotonic()

    # 1) 先探一次 —— 已登录就直接放行,不要多此一举弹登录页
    info = probe()
    if is_logged_in(info):
        print(f"[等待登录] 已经是登录态,无需等待。({info.get('navText', '')})")
        return 0

    print(f"[等待登录] 检测到未登录:{describe(info)}")
    print(f"[等待登录] 页面:{info.get('href') if info else '未知'}")

    # 2) 需要就打开登录窗口
    if not args.no_open:
        try:
            how = open_login_entry()
            print(f"[等待登录] 已为你打开登录入口({how})。")
        except SystemExit as e:
            print(f"[等待登录] 打开登录入口失败:{e}", file=sys.stderr)
        print("")
        print("  ⏸  请在弹出的浏览器窗口里完成登录(微信扫码 或 验证码登录)。")
        print("     不要关闭那个标签页;登录完成后本流程会自动继续。")
        print("")

    # 3) 轮询
    last_note = ""
    while True:
        elapsed = int(time.monotonic() - t0)
        if elapsed > args.timeout:
            print(f"[等待登录] ✗ 等待超时({args.timeout}s),仍未检测到登录。")
            print("[等待登录] 登录完成后重新运行本脚本即可,不要手动伪造登录态。")
            return 1

        time.sleep(args.poll)

        try:
            info = probe()
        except SystemExit as e:
            print(f"[等待登录] ✗ 读取页面失败:{e}", file=sys.stderr)
            return 3

        # 风控优先:命中就立刻停,别在限制页上继续戳
        risk = check_risk(info)
        if risk and risk.get("verdict") in ("ban", "security"):
            print(f"[等待登录] 🛑 命中风控({risk.get('verdict')}):{risk.get('evidence')}")
            print(f"[等待登录] {risk.get('action')}")
            return 2

        if is_logged_in(info):
            print(f"[等待登录] ✅ 检测到已登录(用时 {elapsed}s)。")
            print(f"[等待登录]   导航栏:{info.get('navText', '')}")
            moved = go_back_to_jobs(args.back_to)
            if moved:
                print(f"[等待登录]   已回到职位列表页:{args.back_to}")
            return 0

        note = describe(info)
        if note != last_note:
            print(f"[等待登录] ⏳ {note}(已等待 {elapsed}s / {args.timeout}s)")
            last_note = note


if __name__ == "__main__":
    raise SystemExit(main())
