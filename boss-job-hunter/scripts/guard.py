#!/usr/bin/env python3
"""guard.py —— 风控闸门:时段 / 限额 / 长尾间隔 / 风控词检测

所有数值与词表来自参考项目 `/Users/simon-mac/同步空间/线索获取` 的实测结论,
详细来源见 references/risk-control.md。改数值前先读那份文档。

原则:宁停勿冲。命中任何强信号就整轮停,等人工确认——硬跑会把临时限制升级成永久封号。
"""

import argparse
import json
import os
import random
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hunter_state as hs  # noqa: E402

# ---------- 限额 ----------

def _load_cfg_limits():
    """限额的唯一真源 = config.json 的 `limits` 段。

    2026-09-11 修:此前 `gate` 调 `effective_limit("cards")` 不传值,恒用下面硬编码的 400,
    config.json 里的 `limits.daily_browse` **根本没被读过** —— 用户在 config 里改数字是白改,
    还会以为闸门"拦得莫名其妙"。现在统一从 config 读,顺手把硬顶也做成可配置。
    读不到文件/字段时退回内置默认,保证闸门永远有值可用。
    """
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "config.json")
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("limits") or {}
    except (OSError, json.JSONDecodeError, ValueError):
        return {}


_CFG_LIMITS = _load_cfg_limits()

LIMITS = {
    "cards": int(_CFG_LIMITS.get("daily_browse") or 400),                # 每日浏览卡片上限
    "cards_hard": int(_CFG_LIMITS.get("daily_browse_hard_cap") or 800),  # 硬顶:生效值最高这么多
    "greets": int(_CFG_LIMITS.get("daily_greeting") or 10),              # 每日打招呼上限(独立计数)
    "gongsi": 30,                                                        # 每日补公司全称次数上限
}

# 0:00~7:00 不启动 —— 正常人在睡觉,这个点跑 = 自报机器人
NO_START_HOUR = (0, 7)

# ---------- 间隔(毫秒)基准 ----------

DELAYS = {
    "card":   (4000, 8000),      # 看下一张卡片
    "scroll": (4000, 7000),      # 滚动
    "nav":    (8000, 15000),     # 整页跳转前(防高频刷新触发风控)
    "greet":  (45000, 120000),   # 打招呼 —— 远长于浏览间隔
    "rest":   (20000, 40000),    # 每 15~25 张卡休息一次
    "read":   (8000, 15000),     # 10% 概率"细读"
    "gongsi": (3000, 8000),      # 抓公司主页前
}

REST_EVERY = (15, 25)
LONG_READ_CHANCE = 0.10
SCROLL_STEPS = (2, 4)
IDLE_SLOW_MS = 10 * 60 * 1000   # 真人缺席 10 分钟 → 降速
IDLE_PAUSE_MS = 20 * 60 * 1000  # 缺席 20 分钟 → 暂停
SLOW_FACTOR = 2

# ---------- 风控词表(2026-08 真实样本) ----------

# ⚠️ 两条不同的东西,千万别混:
#   'security-check'(连字符)= 真封控页,阻断
#   '_security_check'(下划线)= 正常页面的访问追踪参数,2026-09-11 实测
#      正常职位列表页 URL 就是 /web/geek/jobs?_security_check=1_<时间戳>,
#      照搬成阻断词会把好页面全误判成风控页。
SECURITY_URL_BLOCK = ["/zp/verify", "security-check"]
SECURITY_URL_NOTE = ["_security_check", "/verify"]
SECURITY_TEXT = ["拖动滑块", "安全验证", "环境异常"]

# 强特征:完整说法,任何页面任何时候出现都算数(岗位详情不可能正常出现这些)
BAN_STRONG = [
    "账号已被封禁", "账号已被冻结", "账号被封禁", "账号被封",
    "永久封禁", "账户存在异常", "被限制访问", "访问受限",
]
# 弱特征:单个词,只在已掉线、**且同时出现限制语境**时才作数
# 反例:pos机/金融类岗位详情里正常会出现"银行卡冻结",未登录时页面又同时有
#      "登录/注册"和职位描述原文(2026-09-11 实地观测),光看弱特征会误报成封号
BAN_WEAK = ["封禁", "冻结", "封号", "账号异常", "异常行为"]
# 限制语境:弱特征必须与这些词同现才升级为封号判定
BAN_WEAK_CONTEXT = ["限制", "异常", "重新登录", "无法访问", "暂时", "违规", "登录后"]

# 登录态:导航栏出现这个就说明没登录
LOGIN_MARKER = "登录/注册"


# ---------- 基础判定 ----------

def check_hours(now=None):
    """返回 (是否允许启动, 原因)。

    🔴 覆盖开关 `BOSS_HOURS_OVERRIDE=1`(2026-09-12 加):**只有用户当场明确说
    「不要定时,直接执行」这类话时才允许设置**,并且必须在本次会话里由人
    (用户原话)授权 —— 自动化任务、无人值守场景一律禁止设置此变量。
    禁跑时段是账号安全闸门,凌晨批量操作是风控最敏感的行为之一。
    """
    h = (now or datetime.now()).hour
    if NO_START_HOUR[0] <= h < NO_START_HOUR[1]:
        if os.environ.get("BOSS_HOURS_OVERRIDE") == "1":
            return True, f"user_override:{NO_START_HOUR[0]}:00~{NO_START_HOUR[1]}:00 时段被用户明确指令覆盖"
        return False, f"{NO_START_HOUR[0]}:00~{NO_START_HOUR[1]}:00 不运行,正常人在睡觉"
    return True, "ok"


def effective_limit(kind, configured=None):
    """生效限额。浏览上限永远不超过硬顶。"""
    if kind == "cards":
        v = configured if configured and configured > 0 else LIMITS["cards"]
        return min(v, LIMITS["cards_hard"])
    return LIMITS[kind]


def human_delay(kind, slow=False, rng=None):
    """偏态长尾间隔。

    为什么不是均匀分布:均匀分布 = 定时器指纹,风控一眼看出是机器。
    幂次 2.2 让大部分值贴近下限、偶尔很久,像人"大多顺手、偶尔走神"。
    """
    rng = rng or random
    lo, hi = DELAYS[kind]
    v = lo + (hi - lo) * (rng.random() ** 2.2)
    if rng.random() < 0.05:      # 5% 概率超长停顿
        v *= 2
    if slow:
        v *= SLOW_FACTOR
    return int(round(v))


def check_page(url="", text=""):
    """判定页面状态。返回 dict:verdict = ok | security | ban | offline | note"""
    url = url or ""
    text = text or ""
    notes = []

    for m in SECURITY_URL_NOTE:
        if m in url:
            notes.append(f"URL 含 {m}(正常页也会带,仅记录)")

    for m in SECURITY_URL_BLOCK:
        if m in url:
            return {"verdict": "security", "evidence": f"URL 命中风控页标记 {m}",
                    "action": "立即停止,人工完成验证后再继续", "notes": notes}

    for m in SECURITY_TEXT:
        if m in text:
            return {"verdict": "security", "evidence": f"页面文本命中 {m}",
                    "action": "立即停止,人工完成验证后再继续", "notes": notes}

    for m in BAN_STRONG:
        if m in text:
            return {"verdict": "ban", "evidence": f"页面文本命中封禁强特征「{m}」",
                    "action": "立即停止!先人工登录确认账号状态,确认正常前别再跑",
                    "notes": notes}

    if LOGIN_MARKER in text:
        weak = [m for m in BAN_WEAK if m in text]
        ctx = [m for m in BAN_WEAK_CONTEXT if m in text]
        # 弱特征必须和限制语境同现才算封号。只看"冻结"会把金融/pos机岗位详情误判成封号:
        # 未登录时页面同时含"登录/注册"和完整职位描述(2026-09-11 实测确认)
        if weak and ctx:
            return {"verdict": "ban",
                    "evidence": f"已掉线,且弱特征 {weak} 与限制语境 {ctx} 同现",
                    "action": "立即停止!可能是账号被限制,先人工登录确认", "notes": notes}
        return {"verdict": "offline",
                "evidence": "导航栏含「登录/注册」= 未登录"
                            + (f"(页面另有弱特征 {weak},但无限制语境,按普通掉线处理)" if weak else ""),
                "action": "暂停,请人工登录后继续(登录不上可能是被风控,别反复重试)",
                "notes": notes}

    return {"verdict": "ok", "evidence": "", "action": "可以继续", "notes": notes}


# ---------- 计数 ----------

def count(kind, n=1):
    """累加当日计数并返回是否超额。kind = cards | greets | gongsi"""
    st = hs.load()
    d = st["daily"]
    d[kind] = d.get(kind, 0) + n
    hs.save(st)
    cap = effective_limit("cards" if kind == "cards" else kind)
    return {"kind": kind, "count": d[kind], "limit": cap, "exceeded": d[kind] >= cap}


def counts():
    return hs.load()["daily"]


def idle_state(last_human_ts_ms):
    """真人活动探针:返回 normal | slow | pause"""
    if not last_human_ts_ms:
        return "normal"
    idle = time.time() * 1000 - last_human_ts_ms
    if idle > IDLE_PAUSE_MS:
        return "pause"
    if idle > IDLE_SLOW_MS:
        return "slow"
    return "normal"


# ---------- CLI ----------

def main():
    p = argparse.ArgumentParser(description="boss-job-hunter 风控闸门")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("gate", help="启动前总闸门:时段 + 当日限额")

    c = sub.add_parser("check-page", help="判定页面是否风控/封禁/掉线")
    c.add_argument("--url", default="")
    c.add_argument("--text-file", help="页面文本文件;不给则只按 URL 判")
    c.add_argument("--text", default="")

    d = sub.add_parser("delay", help="取一个长尾间隔(毫秒)")
    d.add_argument("kind", choices=sorted(DELAYS))
    d.add_argument("--slow", action="store_true")

    n = sub.add_parser("count", help="累加当日计数")
    n.add_argument("kind", choices=["cards", "greets", "gongsi"])
    n.add_argument("--n", type=int, default=1)

    sub.add_parser("counts", help="查看当日计数")
    sub.add_parser("config", help="打印全部闸门参数,便于审查")

    args = p.parse_args()

    if args.cmd == "gate":
        ok, reason = check_hours()
        d = counts()
        cards_lim = effective_limit("cards")
        greets_lim = effective_limit("greets")
        if not ok:
            print(json.dumps({"ok": False, "reason": reason}, ensure_ascii=False))
        elif d["cards"] >= cards_lim:
            print(json.dumps({"ok": False,
                              "reason": f"今日浏览已达上限 {cards_lim} 张,明天再来。账号安全比多采几条重要"},
                              ensure_ascii=False))
        else:
            print(json.dumps({"ok": True, "reason": "ok", "daily": d,
                              "limits": {"cards": cards_lim, "greets": greets_lim}},
                             ensure_ascii=False))
    elif args.cmd == "check-page":
        text = args.text
        if args.text_file:
            with open(args.text_file, encoding="utf-8") as f:
                text = f.read()
        print(json.dumps(check_page(args.url, text), ensure_ascii=False))
    elif args.cmd == "delay":
        print(human_delay(args.kind, slow=args.slow))
    elif args.cmd == "count":
        print(json.dumps(count(args.kind, args.n), ensure_ascii=False))
    elif args.cmd == "counts":
        print(json.dumps(counts(), ensure_ascii=False))
    elif args.cmd == "config":
        print(json.dumps({
            "limits": LIMITS, "delays": DELAYS, "no_start_hour": NO_START_HOUR,
            "rest_every": REST_EVERY, "long_read_chance": LONG_READ_CHANCE,
            "scroll_steps": SCROLL_STEPS,
            "idle": {"slow_ms": IDLE_SLOW_MS, "pause_ms": IDLE_PAUSE_MS, "factor": SLOW_FACTOR},
            "security_url_block": SECURITY_URL_BLOCK, "security_url_note": SECURITY_URL_NOTE,
            "security_text": SECURITY_TEXT, "ban_strong": BAN_STRONG, "ban_weak": BAN_WEAK,
            "ban_weak_context": BAN_WEAK_CONTEXT,
            "login_marker": LOGIN_MARKER,
        }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
