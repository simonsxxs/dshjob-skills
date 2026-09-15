#!/usr/bin/env python3
"""store.py —— 记录存储统一入口(智联版,2026-09-14)

后端唯一 = board(job-board skill 统一总账 ~/.job-board/records.json),
platform="zhilian" 区分来源;不做 feishu/excel(config.storage.mode 不是
board 直接拒绝,防记录分叉)。

跨 skill 只走 job-board 的 CLI 契约(board.py api '{"fn":..,"args":..}'),
不做代码级 import。写后回读断言由 board.py 内部保证(铁律 6)。

测试隔离:环境变量 JOB_BOARD_DIR 指到临时目录(经 env 传给子进程),
JOB_BOARD_OUT 同理隔离看板渲染产物;不污染真实总账。
"""

import json
import os
import subprocess
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(SKILL_DIR, "config.json")


def _load_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


_CFG = _load_config()
STORAGE = _CFG.get("storage") or {}
MODE = os.environ.get("ZL_STORE_MODE") or STORAGE.get("mode", "board")
if MODE != "board":
    raise SystemExit(
        f"✗ storage.mode={MODE!r} 不支持。智联版本期只有 board 后端"
        "(写 job-board 统一总账),请把 config.json 的 storage.mode 改回 \"board\"。")

BOARD_CFG = _CFG.get("board") or {}
BOARD_SCRIPT = os.path.normpath(os.path.join(
    SKILL_DIR, BOARD_CFG.get("path") or "../job-board", "scripts", "board.py"))
PLATFORM = "zhilian"

# 总账岗位字段(job-board schema,JOB_TEXT_FIELDS 子集)
JOB_FIELDS = ["岗位", "公司", "薪资", "城市", "地址", "匹配理由", "来源搜索词",
              "JD链接", "职位描述", "话术", "发送状态", "发送时间", "备注"]


def _b(fn, **args):
    """调 job-board 的 board.py api,返回 data;ok:false → SystemExit。"""
    payload = json.dumps({"fn": fn, "args": args}, ensure_ascii=False)
    env = dict(os.environ)  # JOB_BOARD_DIR / JOB_BOARD_OUT 经这里传给子进程
    p = subprocess.run([sys.executable, BOARD_SCRIPT, "api", payload],
                       capture_output=True, text=True, env=env, timeout=30)
    try:
        d = json.loads(p.stdout)
    except ValueError:
        raise SystemExit(f"✗ board.py 无 JSON 输出: {p.stdout[:200]} {p.stderr[:300]}")
    if not d.get("ok"):
        raise SystemExit(d.get("error", "board.py 调用失败"))
    return d.get("data")


# ---------------------------------------------------------------------------
# 岗位
# ---------------------------------------------------------------------------

def add_job(fields):
    """写单条岗位(fields 中文键,JOB_FIELDS 子集)。

    返回 (rid, created)。查重由 board 做(platform+公司+岗位),重复岗位不重复入账。
    写后 board 自动重渲染看板。
    """
    rid, created = _b("add_job", platform=PLATFORM, fields=fields)
    return rid, created


def find_job(company, title):
    return _b("find_job", platform=PLATFORM, company=company, title=title)


def get_job(rid):
    return _b("get_job", rid=rid)


def list_jobs():
    return _b("list_jobs", platform=PLATFORM)


def update_stage(rid, stage, interview_time="", by_user=False):
    """阶段机。intent 及以后必须 by_user=True(用户口述),否则 board 拒绝。"""
    return _b("update_stage", rid=rid, stage=stage,
              interview_time=interview_time, by_user=by_user)


def set_job_fields(rid, fields):
    """更新岗位白名单字段(干跑预演落话术/发送状态用;备注列不可写)。"""
    return _b("set_job_fields", rid=rid, fields=fields)


def add_event(rid, x):
    return _b("add_event", rid=rid, x=x)


def mark_sent(rid, ts):
    """真发成功专用:发送状态=已发送+发送时间+阶段 greeted+事件(board 内置回读断言)。"""
    return _b("mark_sent", rid=rid, ts=ts)


def get_meta():
    """读本平台 meta(轮换状态/发送计数/运行仪表;board get_meta)。"""
    return _b("get_meta", platform=PLATFORM)


# ---------------------------------------------------------------------------
# 会话(本期 chat.py 只 scan 不写入;以下供下期 collect/prepare/reply 用)
# ---------------------------------------------------------------------------

def upsert_chat(company, title, city, hr, msg_content, last_ts, status="未回复"):
    rid = _b("upsert_chat", platform=PLATFORM, company=company, title=title,
             city=city, hr=hr, msg_content=msg_content, last_ts=last_ts, status=status)
    # 顺带关联岗位清单(阶段机自动推进 replied 的前提);对不上就空着(只采不回)
    jrid = company and title and find_job(company, title)
    if jrid:
        _b("link_chat", chat_rid=rid, job_rid=jrid)
    return rid


def find_chat(company, hr_name="", title_hint=""):
    r = _b("find_chat", platform=PLATFORM, company=company,
           hr=hr_name, title_hint=title_hint)
    return (r[0], r[1]) if r else (None, "")


def get_chat(rid):
    return _b("get_chat", rid=rid)


def set_messages(rid, msg_content, last_ts):
    """更新消息单元格(board 内置回读断言;有关联岗位且含 [HR] 自动推进 replied)。"""
    return _b("set_messages", rid=rid, msg_content=msg_content, last_ts=last_ts)


def set_reply_status(rid, status, reply_ts=""):
    """回复状态机:未回复/草拟/已回复/待人工/失败 等(board 校验合法值)。"""
    return _b("set_reply_status", rid=rid, status=status, reply_ts=reply_ts)


def list_chats():
    return _b("list_chats", platform=PLATFORM)


# ---------------------------------------------------------------------------
# 运行仪表 + 浏览器锁
# ---------------------------------------------------------------------------

def set_meta(info):
    """跑完一轮把运行仪表推给看板「自动求职」页。"""
    return _b("set_meta", platform=PLATFORM, info=info)


def browser_lock_acquire(wait_sec=0):
    """写屏幕(滚动/点卡/以后的发消息)前持锁。读不需要。"""
    return _b("lock", op="acquire", wait_sec=wait_sec)


def browser_lock_release():
    return _b("lock", op="release")


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "mode":
        print(json.dumps({"mode": MODE, "platform": PLATFORM}, ensure_ascii=False))
        return
    if len(sys.argv) >= 2 and sys.argv[1] == "selfcheck":
        rows = list_jobs()
        chats = list_chats()
        print(json.dumps({"mode": MODE, "platform": PLATFORM,
                          "jobs_rows": len(rows), "chat_rows": len(chats)},
                         ensure_ascii=False))
        return
    print("用法: store.py mode | selfcheck")


if __name__ == "__main__":
    main()
