#!/usr/bin/env python3
"""guard.py —— company-miner 节奏闸门(2026-09-15)

三道闸,数值唯一真源 = config.json limits 段(缺项用 spec 默认值):
- 静默时段 quiet_hours(默认 0:00~7:00 禁跑,支持跨午夜区间如 22→6);
- 日新增额度 daily_new_jobs(当日落账新增 ≥ 上限即拒绝落账);
- 轮间隔 round_interval(距上一轮不足 min 秒拒绝启动,防连点)。

状态文件 ~/.company-miner/state.json:{date, added_today, last_round_ts},
跨天自动清零;测试用环境变量 COMPANY_MINER_DIR 指到临时目录。
"""

import argparse
import json
import os
import random
import sys
import time
from datetime import datetime

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(SKILL_DIR, "config.json")
DATA_DIR = os.environ.get("COMPANY_MINER_DIR") or os.path.expanduser("~/.company-miner")
STATE_PATH = os.path.join(DATA_DIR, "state.json")

DEFAULT_LIMITS = {
    "round_interval_sec_min": 30,
    "round_interval_sec_max": 90,
    "daily_new_jobs": 100,
    "quiet_hours_start": 0,
    "quiet_hours_end": 7,
}


def load_limits(path=None):
    """读 config.limits 并补默认值(spec 契约:limits 可能缺项)。"""
    path = path or CONFIG_PATH
    try:
        with open(path, encoding="utf-8") as f:
            got = (json.load(f).get("limits") or {})
    except (OSError, json.JSONDecodeError):
        got = {}
    out = dict(DEFAULT_LIMITS)
    for k, v in got.items():
        if k in out:
            try:
                out[k] = int(v)
            except (TypeError, ValueError):
                pass
    return out


LIMITS = load_limits()
QUIET_HOURS = (LIMITS["quiet_hours_start"], LIMITS["quiet_hours_end"])


# ---------- 静默时段 ----------

def check_hours(now=None, quiet=None):
    """返回 (是否允许启动, 原因)。支持跨午夜区间(lo > hi,如 22→6)。

    🔴 覆盖开关 CM_HOURS_OVERRIDE=1:只有用户当场明确说「不要定时,直接执行」
    才允许设置;自动化任务、无人值守场景一律禁止。
    """
    lo, hi = quiet or QUIET_HOURS
    h = (now or datetime.now()).hour
    if lo == hi:
        blocked = False
    elif lo < hi:
        blocked = lo <= h < hi
    else:                       # 跨午夜:h ≥ lo 或 h < hi 都在静默段
        blocked = h >= lo or h < hi
    if blocked:
        if os.environ.get("CM_HOURS_OVERRIDE") == "1":
            return True, f"user_override:{lo}:00~{hi}:00 时段被用户明确指令覆盖"
        return False, f"{lo}:00~{hi}:00 是静默时段,不运行(正常人在睡觉)"
    return True, "ok"


# ---------- 状态文件(日额度 / 轮间隔) ----------

def load_state():
    """读 state.json;跨天自动清零(返回规范结构,不落盘)。"""
    today = time.strftime("%Y-%m-%d")
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, json.JSONDecodeError):
        d = {}
    if d.get("date") != today:
        d = {"date": today, "added_today": 0}
    d.setdefault("added_today", 0)
    return d


def save_state(d):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE_PATH)


def daily_left():
    """当日还能落账多少条新增(0 = 已达上限,拒绝落账)。"""
    st = load_state()
    return max(0, LIMITS["daily_new_jobs"] - int(st.get("added_today") or 0))


def daily_add(n=1):
    """落账成功后计数(跨天自动清零)。返回累计值。"""
    st = load_state()
    st["added_today"] = int(st.get("added_today") or 0) + int(n)
    save_state(st)
    return st["added_today"]


# ---------- 轮间隔 ----------

def round_interval(rng=None):
    """调度用的轮间隔(秒),[min, max] 均匀随机。"""
    rng = rng or random
    lo, hi = sorted((LIMITS["round_interval_sec_min"], LIMITS["round_interval_sec_max"]))
    return round(rng.uniform(lo, hi), 1)


def check_round():
    """距上一轮不足 round_interval_sec_min 秒 → 拒绝启动(防连点)。"""
    last = float(load_state().get("last_round_ts") or 0)
    if last <= 0:
        return True, "ok"
    wait = LIMITS["round_interval_sec_min"] - (time.time() - last)
    if wait > 0:
        return False, (f"距上一轮采集仅 {int(time.time() - last)} 秒"
                       f"(< {LIMITS['round_interval_sec_min']} 秒轮间隔),稍后再跑")
    return True, "ok"


def round_mark():
    """本轮开始时打点。"""
    st = load_state()
    st["last_round_ts"] = time.time()
    save_state(st)


def check_all(commit=False):
    """collect.py 启动总闸门。返回 (ok, 原因);不满足直接由调用方退出。"""
    ok, why = check_hours()
    if not ok:
        return False, why
    ok, why = check_round()
    if not ok:
        return False, why
    if commit and daily_left() <= 0:
        return False, (f"当日新增已达上限 {LIMITS['daily_new_jobs']}"
                       f"(state.json added_today),拒绝落账;明天自动恢复")
    return True, "ok"


def main():
    ap = argparse.ArgumentParser(description="company-miner 节奏闸门")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("gate", help="启动前总闸门(静默时段/轮间隔)")
    sub.add_parser("state", help="打印状态文件")
    sub.add_parser("config", help="打印全部闸门参数,便于审查")
    args = ap.parse_args()

    if args.cmd == "gate":
        ok, why = check_all(commit=os.environ.get("CM_GATE_COMMIT") == "1")
        print(json.dumps({"ok": ok, "reason": why}, ensure_ascii=False))
        sys.exit(0 if ok else 1)
    elif args.cmd == "state":
        print(json.dumps(load_state(), ensure_ascii=False))
    elif args.cmd == "config":
        print(json.dumps({"limits": LIMITS, "quiet_hours": list(QUIET_HOURS),
                          "state_path": STATE_PATH}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
