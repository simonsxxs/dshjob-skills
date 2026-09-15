#!/usr/bin/env python3
"""board.py —— job-board 统一总账(2026-09-13,job-board-skill 变更)

平台无关:任何找工作平台 skill 按 schema.md 写账,每次写入自动重渲染
`看板数据/求职看板.html`(只读视图)。

铁律对齐:
- 写操作带文件锁(records.json.lock,O_EXCL;残留锁 >10 分钟可抢占);
- 写后重新 load 断言具体字段(铁律 6:ok ≠ 数据对了);
- 备注列永不写(人工列);
- 原子写(tmp + os.replace),损坏先备份 .bak 再报错。

## 用法

    python3 board.py api '{"fn":"add_job","args":{...}}'   # 程序调用(跨 skill 契约)
    python3 board.py stats                                  # 人看:概览
    python3 board.py render                                 # 手动重渲染
    python3 board.py lock acquire|release                   # 浏览器锁(写阶段用)
"""

import argparse
import json
import os
import sys
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render as board_render  # noqa: E402

DATA_DIR = os.environ.get("JOB_BOARD_DIR") or os.path.expanduser("~/.job-board")
RECORDS = os.path.join(DATA_DIR, "records.json")
LOCK = RECORDS + ".lock"
BROWSER_LOCK = os.path.join(DATA_DIR, "browser.lock")
STALE_SEC = 600

STAGES = ["discovered", "greeted", "replied", "intent",
          "interview_set", "interviewed", "offer", "closed"]
# intent 及以后只由用户口述推进(spec:intent 及以后只由用户推进)
USER_ONLY_STAGES = ["intent", "interview_set", "interviewed", "offer", "closed"]

JOBS_STATUSES = ["未发送(干跑)", "待发送", "已发送", "失败", "已达上限"]
CHAT_STATUSES = ["未回复", "草拟", "已回复", "已发简历(按钮)",
                 "已交换联系方式(按钮)", "待人工", "失败"]

JOB_TEXT_FIELDS = ["岗位", "公司", "薪资", "城市", "地址", "匹配理由", "匹配状态", "来源搜索词",
                   "JD链接", "职位描述", "话术", "发送状态", "发送时间", "备注"]
CHAT_TEXT_FIELDS = ["公司", "岗位", "城市", "HR", "消息内容",
                    "最后消息时间", "回复状态", "回复时间", "备注"]


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------------------
# 锁与读写
# ---------------------------------------------------------------------------

def _acquire(lock_path=LOCK, stale=STALE_SEC):
    fd = None
    for _ in range(2):
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            return fd
        except FileExistsError:
            if time.time() - os.path.getmtime(lock_path) > stale:
                os.unlink(lock_path)
                continue
            raise SystemExit(f"✗ 总账被占用({lock_path})。确认无其他流程在写后删锁重试")
    raise SystemExit(f"✗ 无法取得锁: {lock_path}")


def _release(fd, lock_path=LOCK):
    if fd is not None:
        os.close(fd)
    try:
        os.unlink(lock_path)
    except FileNotFoundError:
        pass


def _load():
    if not os.path.exists(RECORDS):
        return {"jobs": [], "chats": [], "meta": {}}
    try:
        with open(RECORDS, encoding="utf-8") as f:
            d = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        import shutil
        shutil.copy2(RECORDS, RECORDS + ".bak")
        raise SystemExit(f"✗ 总账损坏,已备份 records.json.bak: {e}")
    d.setdefault("jobs", [])
    d.setdefault("chats", [])
    d.setdefault("meta", {})
    return d


def _save(d, render=True):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = RECORDS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, RECORDS)
    if render:
        board_render.render(d)


def _mutate(fn, render=True):
    """锁 + load + 执行 + save + 回读断言由 fn 内部做。"""
    fd = _acquire()
    try:
        d = _load()
        r = fn(d)
        _save(d, render=render)
        return r
    finally:
        _release(fd)


def _find_job_row(d, rid):
    for j in d["jobs"]:
        if j.get("_rid") == rid:
            return j
    return None


def _find_chat_row(d, rid):
    for c in d["chats"]:
        if c.get("_rid") == rid:
            return c
    return None


# ---------------------------------------------------------------------------
# 岗位 API
# ---------------------------------------------------------------------------

def add_job(platform, fields):
    """fields:中文键(JOB_TEXT_FIELDS 子集)。查重:platform+公司+岗位。
    返回 (rid, created_bool)。"""
    company, title = fields.get("公司", ""), fields.get("岗位", "")
    st = fields.get("发送状态", "")
    if st and st not in JOBS_STATUSES:
        raise SystemExit(f"✗ 非法发送状态「{st}」,候选: {JOBS_STATUSES}")
    if fields.get("职位描述") and len(fields["职位描述"].strip()) < 30:
        raise SystemExit("✗ 职位描述疑似空,拒绝写入")

    def fn(d):
        for j in d["jobs"]:
            if (j.get("platform") == platform and company and company in j.get("公司", "")
                    and title.strip().lower() in j.get("岗位", "").strip().lower()):
                return j["_rid"], False
        rid = "jb_" + uuid.uuid4().hex[:8]
        rec = {k: fields.get(k, "") for k in JOB_TEXT_FIELDS}
        rec.update({
            "_rid": rid, "platform": platform,
            "stage": "greeted" if st == "已发送" else "discovered",
            "star": False, "is_client_co": False, "interview_time": "",
            "events": [{"t": now(), "x": f"采集入帐({platform})"}],
            "created_at": now(), "updated_at": now(),
        })
        d["jobs"].append(rec)
        return rid, True
    return _mutate(fn)


def find_job(platform, company, title):
    d = _load()
    for j in d["jobs"]:
        if (j.get("platform") == platform and company and company in j.get("公司", "")
                and title.strip().lower() in j.get("岗位", "").strip().lower()):
            return j["_rid"]
    return None


def get_job(rid):
    return _find_job_row(_load(), rid) or {}


def _touch(j, event=None):
    j["updated_at"] = now()
    if event:
        j.setdefault("events", []).append({"t": now(), "x": event})


def update_stage(rid, stage, interview_time="", by_user=False):
    if stage not in STAGES:
        raise SystemExit(f"✗ 非法阶段「{stage}」,候选: {STAGES}")
    if stage in USER_ONLY_STAGES and not by_user:
        raise SystemExit(f"✗ 阶段「{stage}」只接受用户口述推进(by_user=True)")

    def fn(d):
        j = _find_job_row(d, rid)
        if not j:
            raise SystemExit(f"✗ 找不到岗位行 {rid}")
        j["stage"] = stage
        if interview_time:
            j["interview_time"] = interview_time
        _touch(j, f"阶段 → {stage}" + (f"(面试 {interview_time})" if interview_time else ""))
        return True
    return _mutate(fn)


def mark_sent(rid, ts):
    """打招呼成功:发送状态/时间 + 阶段 greeted + 事件。回读断言。"""
    def fn(d):
        j = _find_job_row(d, rid)
        if not j:
            raise SystemExit(f"✗ 找不到岗位行 {rid}")
        j["发送状态"], j["发送时间"] = "已发送", ts
        if STAGES.index(j.get("stage", "discovered")) < STAGES.index("greeted"):
            j["stage"] = "greeted"
        _touch(j, "打招呼成功")
        return True
    _mutate(fn)
    got = get_job(rid)  # 回读断言(铁律 6)
    if got.get("发送状态") != "已发送":
        raise SystemExit(f"✗ 回读发送状态异常: {got.get('发送状态')}")
    return True


def set_job_fields(rid, fields):
    """更新岗位行的白名单字段(干跑预演落「未发送(干跑)」+话术用)。

    白名单 = JOB_TEXT_FIELDS 去掉「备注」(人工列永不写);
    发送状态必须在 JOBS_STATUSES 内。写后回读断言(铁律 6)。
    """
    allowed = [k for k in JOB_TEXT_FIELDS if k != "备注"]
    bad = [k for k in fields if k not in allowed]
    if bad:
        raise SystemExit(f"✗ 字段不在白名单(备注是人工列,永不写): {bad}")
    st = fields.get("发送状态")
    if st and st not in JOBS_STATUSES:
        raise SystemExit(f"✗ 非法发送状态「{st}」,候选: {JOBS_STATUSES}")

    def fn(d):
        j = _find_job_row(d, rid)
        if not j:
            raise SystemExit(f"✗ 找不到岗位行 {rid}")
        for k, v in fields.items():
            j[k] = v
        _touch(j)
        return True
    _mutate(fn)
    got = get_job(rid)  # 回读断言
    for k, v in fields.items():
        if got.get(k) != v:
            raise SystemExit(f"✗ 回读字段「{k}」异常: {got.get(k)!r} != {v!r}")
    return True


def set_star(rid, on=True):
    def fn(d):
        j = _find_job_row(d, rid)
        if not j:
            raise SystemExit(f"✗ 找不到岗位行 {rid}")
        j["star"] = bool(on)
        _touch(j, "标注意向公司" if on else "取消意向星标")
        return True
    return _mutate(fn)


def set_client_co(rid, on=True):
    def fn(d):
        j = _find_job_row(d, rid)
        if not j:
            raise SystemExit(f"✗ 找不到岗位行 {rid}")
        j["is_client_co"] = bool(on)
        _touch(j, "标记客户公司" if on else "取消客户公司标记")
        return True
    return _mutate(fn)


def add_event(rid, x):
    def fn(d):
        j = _find_job_row(d, rid)
        if not j:
            raise SystemExit(f"✗ 找不到岗位行 {rid}")
        _touch(j, x)
        return True
    return _mutate(fn)


def list_jobs(platform=None):
    jobs = _load()["jobs"]
    return [j for j in jobs if not platform or j.get("platform") == platform]


# ---------------------------------------------------------------------------
# 会话 API
# ---------------------------------------------------------------------------

def upsert_chat(platform, company, title, city, hr, msg_content, last_ts,
                status="未回复"):
    """一会话一行(platform+公司+HR 定位);存在则更新消息单元格。返回 rid。"""
    if status not in CHAT_STATUSES:
        raise SystemExit(f"✗ 非法回复状态「{status}」,候选: {CHAT_STATUSES}")

    def fn(d):
        for c in d["chats"]:
            if (c.get("platform") == platform and company in c.get("公司", "")
                    and hr and hr in c.get("HR", "")):
                c["消息内容"], c["最后消息时间"] = msg_content, last_ts
                _touch(c)
                return c["_rid"]
        rid = "jc_" + uuid.uuid4().hex[:8]
        rec = {k: "" for k in CHAT_TEXT_FIELDS}
        rec.update({"_rid": rid, "platform": platform, "公司": company,
                    "岗位": title, "城市": city, "HR": hr,
                    "消息内容": msg_content, "最后消息时间": last_ts,
                    "回复状态": status, "linked_job_id": "",
                    "created_at": now(), "updated_at": now()})
        d["chats"].append(rec)
        return rid
    return _mutate(fn)


def find_chat(platform, company, hr="", title_hint=""):
    d = _load()
    for c in d["chats"]:
        if c.get("platform") != platform or company not in c.get("公司", ""):
            continue
        if hr and hr not in c.get("HR", ""):
            continue
        if title_hint and title_hint.strip().lower() not in c.get("岗位", "").strip().lower():
            continue
        return c["_rid"], c.get("消息内容", "")
    return None, ""


def get_chat(rid):
    return _find_chat_row(_load(), rid) or {}


def set_messages(rid, msg_content, last_ts):
    """更新消息单元格;若有关联岗位且内容含 [HR],阶段自动推进 replied。"""
    def fn(d):
        c = _find_chat_row(d, rid)
        if not c:
            raise SystemExit(f"✗ 找不到会话行 {rid}")
        c["消息内容"], c["最后消息时间"] = msg_content, last_ts
        _touch(c)
        lj = c.get("linked_job_id")
        if lj and "[HR]" in msg_content:
            j = _find_job_row(d, lj)
            if j and STAGES.index(j.get("stage", "discovered")) < STAGES.index("replied"):
                j["stage"] = "replied"
                _touch(j, "HR 有新消息")
        return True
    _mutate(fn)
    got = get_chat(rid)  # 回读断言
    if msg_content[:20] not in got.get("消息内容", ""):
        raise SystemExit("✗ 消息单元格回读失败")
    return True


def set_reply_status(rid, status, reply_ts=""):
    if status not in CHAT_STATUSES:
        raise SystemExit(f"✗ 非法回复状态「{status}」,候选: {CHAT_STATUSES}")

    def fn(d):
        c = _find_chat_row(d, rid)
        if not c:
            raise SystemExit(f"✗ 找不到会话行 {rid}")
        c["回复状态"] = status
        if reply_ts:
            c["回复时间"] = reply_ts
        _touch(c)
        return True
    return _mutate(fn)


def link_chat(chat_rid, job_rid):
    def fn(d):
        c = _find_chat_row(d, chat_rid)
        if not c:
            raise SystemExit(f"✗ 找不到会话行 {chat_rid}")
        c["linked_job_id"] = job_rid
        _touch(c)
        return True
    return _mutate(fn)


def list_chats(platform=None):
    chats = _load()["chats"]
    return [c for c in chats if not platform or c.get("platform") == platform]


# ---------------------------------------------------------------------------
# meta / 统计 / 浏览器锁
# ---------------------------------------------------------------------------

def get_meta(platform):
    """读 platform 的 meta(轮换状态/运行仪表;multi-platform-realsend)。"""
    return _load()["meta"].get(platform) or {}


def set_meta(platform, info):
    def fn(d):
        m = d["meta"].setdefault(platform, {})
        m.update(info)
        m["updated"] = now()
        return True
    return _mutate(fn)


def stats():
    d = _load()
    by_stage = {}
    for j in d["jobs"]:
        by_stage[j.get("stage", "?")] = by_stage.get(j.get("stage", "?"), 0) + 1
    return {"jobs": len(d["jobs"]), "chats": len(d["chats"]),
            "by_stage": by_stage, "platforms": sorted({j.get("platform") for j in d["jobs"]}),
            "meta_updated": {k: v.get("updated") for k, v in d["meta"].items()}}


def _holder_dead(path):
    """锁持有进程是否已死(2026-09-15 教训:命令被取消/崩溃会留死锁,白等超时)。"""
    try:
        with open(path, encoding="utf-8") as f:
            info = json.load(f)
        pid = int(info.get("pid") or 0)
        if pid <= 0:
            return False
        try:
            os.kill(pid, 0)
            return False            # 还活着
        except ProcessLookupError:
            return True             # 已死 → 可清
        except PermissionError:
            return False            # 活着(其他用户)
    except (OSError, ValueError, json.JSONDecodeError):
        return False                # 读不了 → 交给超时兜底


def lock(op, wait_sec=0):
    """浏览器锁:写阶段 acquire,读阶段不需要。释放用 release。"""
    os.makedirs(DATA_DIR, exist_ok=True)
    if op == "acquire":
        deadline = time.time() + wait_sec
        while True:
            try:
                fd = os.open(BROWSER_LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, json.dumps({"pid": os.getpid(), "t": now()}).encode())
                os.close(fd)
                return True
            except FileExistsError:
                if _holder_dead(BROWSER_LOCK):
                    os.unlink(BROWSER_LOCK)   # 持锁进程已死(取消/崩溃),自动清锁
                    continue
                if time.time() - os.path.getmtime(BROWSER_LOCK) > STALE_SEC:
                    os.unlink(BROWSER_LOCK)
                    continue
                if time.time() >= deadline:
                    raise SystemExit("✗ 浏览器被其他流程占用(锁存在且未过期),"
                                     "等它跑完或确认崩溃后删 browser.lock")
                time.sleep(2)
    elif op == "release":
        try:
            os.unlink(BROWSER_LOCK)
        except FileNotFoundError:
            pass
        return True
    raise SystemExit(f"✗ lock 操作未知: {op}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

FUNCS = {
    "add_job": lambda a: add_job(a["platform"], a["fields"]),
    "find_job": lambda a: find_job(a["platform"], a["company"], a["title"]),
    "get_job": lambda a: get_job(a["rid"]),
    "update_stage": lambda a: update_stage(a["rid"], a["stage"],
                                           a.get("interview_time", ""),
                                           a.get("by_user", False)),
    "mark_sent": lambda a: mark_sent(a["rid"], a["ts"]),
    "set_job_fields": lambda a: set_job_fields(a["rid"], a["fields"]),
    "set_star": lambda a: set_star(a["rid"], a.get("on", True)),
    "set_client_co": lambda a: set_client_co(a["rid"], a.get("on", True)),
    "add_event": lambda a: add_event(a["rid"], a["x"]),
    "list_jobs": lambda a: list_jobs(a.get("platform")),
    "upsert_chat": lambda a: upsert_chat(a["platform"], a["company"], a.get("title", ""),
                                         a.get("city", ""), a["hr"], a["msg_content"],
                                         a["last_ts"], a.get("status", "未回复")),
    "find_chat": lambda a: find_chat(a["platform"], a["company"], a.get("hr", ""),
                                     a.get("title_hint", "")),
    "get_chat": lambda a: get_chat(a["rid"]),
    "set_messages": lambda a: set_messages(a["rid"], a["msg_content"], a["last_ts"]),
    "set_reply_status": lambda a: set_reply_status(a["rid"], a["status"],
                                                   a.get("reply_ts", "")),
    "link_chat": lambda a: link_chat(a["chat_rid"], a["job_rid"]),
    "list_chats": lambda a: list_chats(a.get("platform")),
    "set_meta": lambda a: set_meta(a["platform"], a["info"]),
    "get_meta": lambda a: get_meta(a["platform"]),
    "stats": lambda a: stats(),
    "lock": lambda a: lock(a["op"], a.get("wait_sec", 0)),
}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("api")
    e.add_argument("payload", help='{"fn":"...","args":{...}}')
    sub.add_parser("stats")
    sub.add_parser("render")
    l = sub.add_parser("lock")
    l.add_argument("op", choices=["acquire", "release"])
    l.add_argument("--wait", type=int, default=0)
    a = ap.parse_args()

    if a.cmd == "api":
        call = json.loads(a.payload)
        fn = FUNCS.get(call.get("fn"))
        if not fn:
            print(json.dumps({"ok": False, "error": f"未知 fn: {call.get('fn')}"},
                             ensure_ascii=False))
            raise SystemExit(1)
        try:
            data = fn(call.get("args") or {})
            print(json.dumps({"ok": True, "data": data}, ensure_ascii=False))
        except SystemExit as e:
            print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
            raise SystemExit(1)
    elif a.cmd == "stats":
        print(json.dumps(stats(), ensure_ascii=False, indent=1))
    elif a.cmd == "render":
        board_render.render(_load())
        print("✓ 已重渲染")
    elif a.cmd == "lock":
        lock(a.op, a.wait)
        print("ok")


if __name__ == "__main__":
    main()
