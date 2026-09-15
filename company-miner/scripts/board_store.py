#!/usr/bin/env python3
"""board_store.py —— 落账封装(job-board CLI,company-miner 2026-09-15)

后端唯一 = job-board 统一总账(~/.job-board/records.json),
platform="web"(company-miner 的所有公开渠道岗位统一记 web 来源)。

跨 skill 只走 board.py 的 CLI 契约(subprocess,不做代码级 import)。
硬规则:
- 中文键白名单 = JOB_TEXT_FIELDS 子集,「备注」是人工列,本模块永不写;
- 发送状态只落「未发送(干跑)」(JOBS_STATUSES 之一,采集只干跑不发送);
- 职位描述非空必须 ≥30 字符,否则不带该键(board 会直接报错);
- 查重键 = platform+公司+岗位(board 内部做,返回 [rid, created_bool]);
- 写后回读断言(铁律 6):add_job 后用 find_job 确认 rid 真实存在。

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
MODE = os.environ.get("CM_STORE_MODE") or STORAGE.get("mode", "board")
if MODE != "board":
    raise SystemExit(
        f"✗ storage.mode={MODE!r} 不支持。company-miner 只有 board 后端"
        "(写 job-board 统一总账),请把 config.json 的 storage.mode 改回 \"board\"。")

BOARD_CFG = _CFG.get("board") or {}
BOARD_SCRIPT = os.path.normpath(os.path.join(
    SKILL_DIR, BOARD_CFG.get("path") or "../job-board", "scripts", "board.py"))
PLATFORM = "web"

# 总账岗位字段(job-board schema,JOB_TEXT_FIELDS 子集)
# 备注=人工列:只在 add_job 创建时写一次(联系方式),永不覆盖(无更新路径)
JOB_FIELDS = ["岗位", "公司", "薪资", "城市", "地址", "匹配理由", "匹配状态", "来源搜索词",
              "JD链接", "职位描述", "话术", "发送状态", "发送时间", "备注"]


def _b(fn, **args):
    """调 job-board 的 board.py api,返回 data;ok:false → SystemExit。"""
    payload = json.dumps({"fn": fn, "args": args}, ensure_ascii=False)
    env = dict(os.environ)   # JOB_BOARD_DIR / JOB_BOARD_OUT 经这里传给子进程
    p = subprocess.run([sys.executable, BOARD_SCRIPT, "api", payload],
                       capture_output=True, text=True, env=env, timeout=60)
    try:
        d = json.loads(p.stdout)
    except ValueError:
        raise SystemExit(f"✗ board.py 无 JSON 输出: {p.stdout[:200]} {p.stderr[:300]}")
    if not d.get("ok"):
        raise SystemExit(d.get("error", "board.py 调用失败"))
    return d.get("data")


def add_job(fields):
    """写单条岗位(中文键白名单子集)。返回 (rid, created)。

    查重由 board 做(platform+公司+岗位),已存在不重复入账;
    写后回读断言:find_job 必须命中同一 rid,否则按写入失败报错(铁律 6)。
    """
    bad = [k for k in fields if k not in JOB_FIELDS]
    if bad:
        raise SystemExit(f"✗ 字段不在白名单(备注是人工列,永不写): {bad}")
    rid, created = _b("add_job", platform=PLATFORM, fields=fields)
    rid = rid or ""
    got = _b("find_job", platform=PLATFORM,
             company=fields.get("公司", ""), title=fields.get("岗位", ""))
    if got != rid:
        raise SystemExit(f"✗ 写后回读断言失败:写入 {rid!r},回读 {got!r}(公司+岗位定位不上)")
    return rid, created


def find_job(company, title):
    return _b("find_job", platform=PLATFORM, company=company, title=title)


def list_jobs():
    return _b("list_jobs", platform=PLATFORM)


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "mode":
        print(json.dumps({"mode": MODE, "platform": PLATFORM}, ensure_ascii=False))
        return
    if len(sys.argv) >= 2 and sys.argv[1] == "selfcheck":
        print(json.dumps({"mode": MODE, "platform": PLATFORM,
                          "jobs_rows": len(list_jobs())}, ensure_ascii=False))
        return
    print("用法: board_store.py mode | selfcheck")


if __name__ == "__main__":
    main()
