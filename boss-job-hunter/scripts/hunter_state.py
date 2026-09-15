#!/usr/bin/env python3
"""hunter_state.py —— 运行状态 / 配置指纹 / 断点续跑

为什么需要这个文件:
    浏览器扩展能靠页面内存常驻循环,页面重载后自动续跑;
    但 kimi-webbridge 是外部进程逐条 HTTP 驱动,没有常驻循环,
    agent 每跑完一步就可能结束。所以状态必须落盘,下次读回来接着跑。

状态文件:~/.boss-job-hunter/state.json
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime

STATE_DIR = os.path.expanduser(os.environ.get("BOSS_STATE_DIR", "~/.boss-job-hunter"))
STATE_PATH = os.path.join(STATE_DIR, "state.json")

EMPTY = {
    "status": "idle",            # idle | running | paused | done
    "fp": None,                  # 配置指纹
    "queue": [],                 # [{word, city, code}]
    "index": 0,                  # 当前跑到第几个城市
    "taskProcessed": 0,          # 当前城市已处理多少张卡片
    "matchWords": [],            # 命中词
    "greetMode": "dry_run",      # dry_run | confirm | auto
    "sessionStartTs": None,
    "sessionLimitMs": None,
    "daily": {"date": None, "cards": 0, "greets": 0},
    "greeted": {},               # "公司|岗位" -> ISO 时间,防止重复打招呼
    "seen": [],                  # 本次已处理的 "公司|岗位" 指纹,跨页去重
    "log": [],
}


# ---------- 读写 ----------

def today():
    return datetime.now().strftime("%Y-%m-%d")


def load():
    """读取状态;日期变了自动清零当日计数。"""
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            st = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        st = {}
    merged = dict(EMPTY)
    merged.update(st)
    merged["daily"] = dict(EMPTY["daily"], **(st.get("daily") or {}))
    if merged["daily"].get("date") != today():
        merged["daily"] = {"date": today(), "cards": 0, "greets": 0}
    for k in ("greeted", "log"):
        merged[k] = st.get(k) or ({} if k == "greeted" else [])
    merged["seen"] = st.get("seen") or []
    return merged


def save(st):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE_PATH)
    return st


def patch(**kw):
    st = load()
    st.update(kw)
    return save(st)


def append_log(msg, limit=500):
    st = load()
    st["log"] = (st.get("log") or [])[-limit + 1:] + [f"{datetime.now():%m-%d %H:%M} {msg}"]
    return save(st)


# ---------- 配置指纹与断点 ----------

def fingerprint(queue, match_words):
    """指纹 = 「搜索词@城市」组合(无序) + 命中词。

    命中词也算进去:命中词变了,老卡片得重看详情才能发现新命中,这种情况不能续跑。
    """
    tasks = sorted(f"{t['word']}@{t.get('city') or ''}" for t in queue)
    return json.dumps({"t": tasks, "m": sorted(match_words)}, ensure_ascii=False, sort_keys=True)


def find_checkpoint(fp):
    """可续跑的断点:上次没跑完(被限额/手动/会话时限中断)且配置指纹一致。"""
    st = load()
    if not st.get("queue"):
        return None
    if st.get("status") not in ("idle", "paused"):
        return None
    if st.get("fp") != fp:
        return None
    if not (st.get("index", 0) > 0 or st.get("taskProcessed", 0) > 0):
        return None
    return st


def build_queue(words, cities):
    """关键词 × 城市 → 队列。城市名查不到编码时报错,绝不静默按当前城市跑。"""
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "boss_cities.json"), encoding="utf-8") as f:
        codes = json.load(f)
    queue, skipped = [], []
    for word in words:
        for name in cities:
            code = codes.get(name)
            if code:
                queue.append({"word": word, "city": name, "code": code})
            else:
                skipped.append(name)
    return queue, skipped


def is_seen(company, job):
    return f"{company}|{job}" in (load().get("seen") or [])


def mark_seen(company, job):
    st = load()
    key = f"{company}|{job}"
    seen = st.get("seen") or []
    if key not in seen:
        seen.append(key)
        st["seen"] = seen[-800:]
        save(st)
    return key


# ---------- CLI ----------

def main():
    p = argparse.ArgumentParser(description="boss-job-hunter 状态管理")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("show", help="打印当前状态")

    q = sub.add_parser("queue", help="用关键词和城市构建队列")
    q.add_argument("--words", required=True, help="逗号分隔,如 前端开发,Python")
    q.add_argument("--cities", required=True, help="逗号分隔,如 北京,上海")
    q.add_argument("--match", default="", help="命中词,逗号分隔")

    s = sub.add_parser("start", help="写入运行状态(支持断点续跑)")
    s.add_argument("--fresh", action="store_true", help="忽略断点,从头跑")
    s.add_argument("--greet-mode", default="dry_run", choices=["dry_run", "confirm", "auto"])
    s.add_argument("--session-min", type=int, default=90, help="会话时长上限(分钟)")

    r = sub.add_parser("resume", help="查看是否有可续跑的断点")
    r.add_argument("--fp", required=True)

    sub.add_parser("stop", help="标记为已停止")
    sub.add_parser("done", help="标记为已完成")

    a = sub.add_parser("advance", help="推进到下一个城市")
    a.add_argument("--index", type=int, required=True)

    m = sub.add_parser("mark", help="记录处理的卡片数")
    m.add_argument("--processed", type=int, required=True)

    sn = sub.add_parser("seen", help="检查/标记已处理岗位")
    sn.add_argument("--company", required=True)
    sn.add_argument("--job", required=True)
    sn.add_argument("--set", action="store_true", help="标记为已处理")

    lg = sub.add_parser("log", help="追加一条日志")
    lg.add_argument("msg")

    args = p.parse_args()

    if args.cmd == "show":
        print(json.dumps(load(), ensure_ascii=False))
    elif args.cmd == "queue":
        words = [w.strip() for w in args.words.split(",") if w.strip()]
        cities = [c.strip() for c in args.cities.split(",") if c.strip()]
        match = [m.strip() for m in args.match.split(",") if m.strip()]
        queue, skipped = build_queue(words, cities)
        fp = fingerprint(queue, match)
        patch(queue=queue, matchWords=match, fp=fp)
        print(json.dumps({"count": len(queue), "skipped": skipped, "fp": fp,
                          "sample": queue[:3]}, ensure_ascii=False))
    elif args.cmd == "start":
        st = load()
        cp = None if args.fresh else find_checkpoint(st["fp"]) if st.get("fp") else None
        import random
        limit_ms = args.session_min * 60 * 1000
        if cp:
            save(dict(st, status="running", sessionStartTs=int(time.time() * 1000),
                      sessionLimitMs=limit_ms, greetMode=args.greet_mode))
            print(json.dumps({"resumed": True, "index": cp["index"],
                              "taskProcessed": cp["taskProcessed"],
                              "total": len(cp["queue"])}, ensure_ascii=False))
        else:
            save(dict(st, status="running", index=0, taskProcessed=0, seen=[],
                      sessionStartTs=int(time.time() * 1000), sessionLimitMs=limit_ms,
                      greetMode=args.greet_mode))
            print(json.dumps({"resumed": False, "total": len(st["queue"])}, ensure_ascii=False))
    elif args.cmd == "resume":
        cp = find_checkpoint(args.fp)
        print(json.dumps({"resumable": bool(cp),
                          "index": cp["index"] if cp else None,
                          "taskProcessed": cp["taskProcessed"] if cp else None},
                         ensure_ascii=False))
    elif args.cmd == "stop":
        patch(status="idle")
        print("stopped")
    elif args.cmd == "done":
        patch(status="done")
        print("done")
    elif args.cmd == "advance":
        patch(index=args.index, taskProcessed=0)
        print("advanced")
    elif args.cmd == "mark":
        patch(taskProcessed=args.processed)
        print("marked")
    elif args.cmd == "seen":
        if args.set:
            print(mark_seen(args.company, args.job))
        else:
            print("yes" if is_seen(args.company, args.job) else "no")
    elif args.cmd == "log":
        append_log(args.msg)
        print("logged")


if __name__ == "__main__":
    main()
