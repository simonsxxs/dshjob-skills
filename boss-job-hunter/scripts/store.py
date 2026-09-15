#!/usr/bin/env python3
"""store.py —— 记录存储统一入口(2026-09-13,boss-hunter-v2-onboarding)

API 与 feishu.py 同名同语义,后端由 config.json → storage.mode 决定:

- ``feishu``(默认):薄委托 feishu.py,行为与 v1 完全一致;
- ``excel``:openpyxl 读写本地 xlsx(默认 ``~/.boss-job-hunter/BOSS求职记录.xlsx``),
  两个 sheet「岗位清单」「沟通记录」,表头与飞书列名逐字一致。

铁律对齐:
- 写入后回读断言具体字段(feishu 版靠 lark-cli 重读;excel 版保存后重新 load 断言);
- 非法状态值直接拒绝(对齐飞书 select 值域,不静默写入);
- ``备注`` 列永不写(人工列);
- excel 模式缺 openpyxl → 明确报错并提示安装,**不回落飞书**(防记录分叉);
- excel 写操作加文件锁(``*.lock``,O_EXCL;残留锁 >10 分钟可抢占),
  保存失败先备份 ``*.bak`` 再报错,不硬修。
"""

import json
import os
import sys
import time
import uuid

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(SKILL_DIR, "config.json")

# 岗位清单 select 值域(与飞书表一致,SKILL.md「已犯过的错」12 附记)
JOBS_STATUSES = ["未发送(干跑)", "待发送", "已发送", "失败", "已达上限"]

import feishu as _fz  # 常量与 feishu 后端的唯一来源(导入无副作用)

FIELDS = _fz.FIELDS
CHAT_FIELDS = _fz.CHAT_FIELDS
CHAT_STATUSES = _fz.CHAT_STATUSES
PRESET_GREETING = _fz.PRESET_GREETING

SHEET_JOBS = "岗位清单"
SHEET_CHAT = "沟通记录"
_RID = "_rid"  # 行 ID 隐藏列(Excel 没有 record_id,自建)


def _load_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


_CFG = _load_config()
STORAGE = _CFG.get("storage") or {}
# 环境变量优先(测试/临时切换用):BOSS_STORE_MODE=excel BOSS_EXCEL_PATH=/tmp/x.xlsx
MODE = os.environ.get("BOSS_STORE_MODE") or STORAGE.get("mode", "feishu")
EXCEL_PATH = os.path.expanduser(
    os.environ.get("BOSS_EXCEL_PATH")
    or STORAGE.get("excel_path") or "~/.boss-job-hunter/BOSS求职记录.xlsx")

# board 后端(job-board skill,2026-09-13 v3 起为默认):跨 skill 走 CLI 契约
BOARD_CFG = _CFG.get("board") or {}
BOARD_SCRIPT = os.path.normpath(os.path.join(
    SKILL_DIR, BOARD_CFG.get("path") or "../job-board", "scripts", "board.py"))
PLATFORM = "boss"


def _b(fn, **args):
    """调 job-board 的 board.py api,返回 data;ok:false → SystemExit。"""
    import subprocess
    payload = json.dumps({"fn": fn, "args": args}, ensure_ascii=False)
    env = dict(os.environ)
    p = subprocess.run([sys.executable, BOARD_SCRIPT, "api", payload],
                       capture_output=True, text=True, env=env, timeout=30)
    try:
        d = json.loads(p.stdout)
    except ValueError:
        raise SystemExit(f"✗ board.py 无 JSON 输出: {p.stdout[:200]} {p.stderr[:300]}")
    if not d.get("ok"):
        raise SystemExit(d.get("error", "board.py 调用失败"))
    return d.get("data")


def row_cells(title, company, salary, city, address, hits, url, jd,
              status, greet_time=""):
    return _fz.row_cells(title, company, salary, city, address, hits, url, jd,
                         status, greet_time)


# ---------------------------------------------------------------------------
# excel 后端
# ---------------------------------------------------------------------------

if MODE == "excel":
    try:
        import openpyxl
    except ImportError:
        raise SystemExit(
            "✗ storage.mode=excel 但未安装 openpyxl。\n"
            "  请执行: pip3 install openpyxl\n"
            "  (不会自动回落飞书 —— 避免记录分叉;想换回飞书请把 "
            "config.json 的 storage.mode 改回 \"feishu\")")

    _lock_fd = None

    def _lock_acquire(path=EXCEL_PATH, stale_sec=600):
        global _lock_fd
        lock = path + ".lock"
        for attempt in range(2):
            try:
                _lock_fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(_lock_fd, str(os.getpid()).encode())
                return
            except FileExistsError:
                age = time.time() - os.path.getmtime(lock)
                if age > stale_sec:
                    os.unlink(lock)  # 残留锁(上次崩溃),抢占
                    continue
                raise SystemExit(f"✗ 记录文件被占用({lock} 存在,锁龄 {int(age)}s)。"
                                 "确认没有别的流程在写后删掉锁文件再试")
        raise SystemExit(f"✗ 无法取得记录文件锁: {lock}")

    def _lock_release(path=EXCEL_PATH):
        global _lock_fd
        if _lock_fd is not None:
            os.close(_lock_fd)
            _lock_fd = None
        try:
            os.unlink(path + ".lock")
        except FileNotFoundError:
            pass

    def _headers(sheet):
        return ([_RID] + FIELDS) if sheet == SHEET_JOBS else ([_RID] + CHAT_FIELDS)

    def _ensure_wb():
        """加载(或新建)工作簿,保证两个 sheet 与表头齐全。"""
        if os.path.exists(EXCEL_PATH):
            try:
                wb = openpyxl.load_workbook(EXCEL_PATH)
            except Exception as e:
                bak = EXCEL_PATH + ".bak"
                import shutil
                shutil.copy2(EXCEL_PATH, bak)
                raise SystemExit(f"✗ 记录文件损坏,已备份到 {bak}: {e}")
        else:
            os.makedirs(os.path.dirname(EXCEL_PATH), exist_ok=True)
            wb = openpyxl.Workbook()
            wb.remove(wb.active)
        for sheet in (SHEET_JOBS, SHEET_CHAT):
            if sheet not in wb.sheetnames:
                ws = wb.create_sheet(sheet)
                ws.append(_headers(sheet))
            else:
                ws = wb[sheet]
                want = _headers(sheet)
                got = [c.value for c in ws[1]] if ws.max_row >= 1 else []
                if got[:len(want)] != want:
                    raise SystemExit(
                        f"✗ sheet「{sheet}」表头与约定不一致: {got}\n"
                        f"  约定: {want}\n  请人工核对后再跑(可能是手工改过表结构)")
        return wb

    def _save(wb):
        tmp = EXCEL_PATH + ".tmp"
        wb.save(tmp)
        os.replace(tmp, EXCEL_PATH)

    def _sheet_dicts(ws, sheet):
        """行 → {字段名: 值},带 _rid;与 feishu._rows_as_dicts 的输出同形。"""
        hdr = [c.value for c in ws[1]]
        out = []
        for row in ws.iter_rows(min_row=2, values_only=True):
            if all(v is None for v in row):
                continue
            rec = {}
            for name, val in zip(hdr, row):
                rec[name] = "" if val is None else str(val)
            out.append(rec)
        return out

    def _find_row_idx(ws, rid):
        hdr = [c.value for c in ws[1]]
        for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if row and row[0] == rid:
                return i
        return None

    def _col_idx(ws, name):
        hdr = [c.value for c in ws[1]]
        if name not in hdr:
            raise SystemExit(f"✗ 表里没有列「{name}」: {hdr}")
        return hdr.index(name) + 1

    def _op(sheet, fn):
        """锁 + 加载 + 执行 + (fn 返回 wb 则保存) + 释放。"""
        _lock_acquire()
        try:
            wb = _ensure_wb()
            r = fn(wb, wb[sheet])
            if r is wb:
                _save(wb)
            return r
        finally:
            _lock_release()

    def _x_list(sheet):
        return _op(sheet, lambda wb, ws: _sheet_dicts(ws, sheet))

    def _x_create(sheet, cells, fields, status_col, statuses):
        if cells[status_col] and cells[status_col] not in statuses:
            raise SystemExit(f"✗ 非法状态「{cells[status_col]}」,候选: {statuses}")
        rid = "loc_" + uuid.uuid4().hex[:8]

        def fn(wb, ws):
            ws.append([rid] + list(cells))
            return wb
        _op(sheet, fn)
        # 回读断言(铁律 6):保存后重新 load,断言具体字段非空
        recs = [r for r in _x_list(sheet) if r.get(_RID) == rid]
        if not recs:
            raise SystemExit("✗ 回读失败:刚写入的行读不到")
        rec = recs[0]
        # 两张表「公司」都在,但 cells 里位置不同:岗位清单 cells[1],沟通记录 cells[0]
        key_idx = 1 if sheet == SHEET_JOBS else 0
        if cells[key_idx] and cells[key_idx] not in rec.get("公司", ""):
            raise SystemExit(f"✗ 回读断言失败: 公司 想要「{cells[key_idx]}」实际「{rec.get('公司', '')[:50]}」")
        return rid

    def _x_patch(sheet, rid, patch, must_col=None):
        def fn(wb, ws):
            i = _find_row_idx(ws, rid)
            if not i:
                raise SystemExit(f"✗ 找不到行 {rid}(sheet {sheet})")
            for name, val in patch.items():
                ws.cell(row=i, column=_col_idx(ws, name), value=val)
            return wb
        _op(sheet, fn)
        recs = [r for r in _x_list(sheet) if r.get(_RID) == rid]
        rec = recs[0] if recs else {}
        for name, val in patch.items():
            if val and str(val)[:20] not in rec.get(name, ""):
                raise SystemExit(f"✗ 回读断言失败: {name} 想要「{str(val)[:30]}」实际「{rec.get(name, '')[:50]}」")
        return True

    def _x_find_by_key(company, title):
        for rec in _x_list(SHEET_JOBS):
            if (company in rec.get("公司", "")
                    and title.strip().lower() in rec.get("岗位", "").strip().lower()):
                return rec.get(_RID)
        return None

    def _x_chat_find_row(company, hr_name="", title_hint=""):
        for rec in _x_list(SHEET_CHAT):
            if company not in rec.get("公司", ""):
                continue
            if hr_name and hr_name not in rec.get("HR", ""):
                continue
            if title_hint and title_hint.strip().lower() not in rec.get("岗位", "").strip().lower():
                continue
            return rec.get(_RID), rec.get("消息内容", "")
        return None, ""

# ---------------------------------------------------------------------------
# 统一 API(feishu 模式:委托;excel 模式:本地实现;board 模式:CLI 调 job-board)
# ---------------------------------------------------------------------------

def _cells_to_fields(cells):
    """FIELDS 顺序的 cells → 中文字段 dict(board 后端用)。"""
    return dict(zip(FIELDS, cells))


def create_row(cells):
    """写单条岗位行并回读断言,返回 record_id。"""
    if MODE == "board":
        return _b("add_job", platform=PLATFORM, fields=_cells_to_fields(cells))[0]
    if MODE == "excel":
        if len(cells[7].strip()) < 30:
            raise SystemExit(f"✗ 职位描述疑似空(长度 {len(cells[7].strip())}),拒绝写入")
        return _x_create(SHEET_JOBS, cells, FIELDS, 9, JOBS_STATUSES)
    return _fz.create_row(cells)


def mark_sent(record_id, ts):
    if MODE == "board":
        return _b("mark_sent", rid=record_id, ts=ts)
    if MODE == "excel":
        return _x_patch(SHEET_JOBS, record_id, {"发送状态": "已发送", "发送时间": ts})
    return _fz.mark_sent(record_id, ts)


def find_by_key(company, title):
    if MODE == "board":
        return _b("find_job", platform=PLATFORM, company=company, title=title)
    if MODE == "excel":
        return _x_find_by_key(company, title)
    return _fz.find_by_key(company, title)


def list_jobs():
    """岗位清单全部行:[{字段名: 值, "_rid": record_id}]。"""
    if MODE == "board":
        return _b("list_jobs", platform=PLATFORM)
    if MODE == "excel":
        return _x_list(SHEET_JOBS)
    d = _fz._cli("+record-list", "--base-token", _fz.BASE,
                 "--table-id", _fz.TABLE, "--limit", "500")
    ids = (d.get("data", d).get("record_id_list") or [])
    recs = _fz._rows_as_dicts(d)
    for rid, rec in zip(ids, recs):
        rec[_RID] = rid
    return recs


def list_chats():
    """沟通记录全部行(同 list_jobs 形状)。"""
    if MODE == "board":
        return _b("list_chats", platform=PLATFORM)
    if MODE == "excel":
        return _x_list(SHEET_CHAT)
    d = _fz._cli("+record-list", "--base-token", _fz.BASE,
                 "--table-id", _fz.CHAT_TABLE, "--limit", "500")
    ids = (d.get("data", d).get("record_id_list") or [])
    recs = _fz._rows_as_dicts(d, table=_fz.CHAT_TABLE)
    for rid, rec in zip(ids, recs):
        rec[_RID] = rid
    return recs


def get_row(rid, chat=False):
    """按 record_id 取单行 dict;chat=True 取沟通记录表。"""
    if MODE == "board":
        return _b("get_chat" if chat else "get_job", rid=rid)
    rows = list_chats() if chat else list_jobs()
    for rec in rows:
        if rec.get(_RID) == rid:
            return rec
    return {}


def chat_find_row(company, hr_name="", title_hint=""):
    if MODE == "board":
        r = _b("find_chat", platform=PLATFORM, company=company,
               hr=hr_name, title_hint=title_hint)
        return (r[0], r[1]) if r else (None, "")
    if MODE == "excel":
        return _x_chat_find_row(company, hr_name, title_hint)
    return _fz.chat_find_row(company, hr_name, title_hint)


def chat_create(company, title, city, hr_name, msg_content, last_ts,
                status="未回复"):
    if MODE == "board":
        rid = _b("upsert_chat", platform=PLATFORM, company=company, title=title,
                 city=city, hr=hr_name, msg_content=msg_content,
                 last_ts=last_ts, status=status)
        # 顺带关联岗位清单(阶段机自动推进 replied 的前提);对不上就空着(只采不回)
        jrid = company and title and find_by_key(company, title)
        if jrid:
            _b("link_chat", chat_rid=rid, job_rid=jrid)
        return rid
    if MODE == "excel":
        cells = [company, title, city, hr_name, msg_content, last_ts, status, "", ""]
        return _x_create(SHEET_CHAT, cells, CHAT_FIELDS, 6, CHAT_STATUSES)
    return _fz.chat_create(company, title, city, hr_name, msg_content, last_ts, status)


def chat_update_messages(rid, msg_content, last_ts):
    if MODE == "board":
        return _b("set_messages", rid=rid, msg_content=msg_content, last_ts=last_ts)
    if MODE == "excel":
        return _x_patch(SHEET_CHAT, rid, {"消息内容": msg_content, "最后消息时间": last_ts})
    return _fz.chat_update_messages(rid, msg_content, last_ts)


def chat_mark(rid, status, reply_ts=""):
    if status not in CHAT_STATUSES:
        raise SystemExit(f"✗ 非法回复状态「{status}」,候选: {CHAT_STATUSES}")
    if MODE == "board":
        return _b("set_reply_status", rid=rid, status=status, reply_ts=reply_ts)
    if MODE == "excel":
        patch = {"回复状态": status}
        if reply_ts:
            patch["回复时间"] = reply_ts
        return _x_patch(SHEET_CHAT, rid, patch)
    return _fz.chat_mark(rid, status, reply_ts)


def chat_append_draft(rid, draft_text, ts):
    if MODE in ("board", "excel"):
        rec = get_row(rid, chat=True)
        cur = rec.get("消息内容", "")
        new = (cur + ("\n" if cur else "") + f"[草拟 {ts}] {draft_text}")
        return chat_update_messages(rid, new, rec.get("最后消息时间", ts))
    return _fz.chat_append_draft(rid, draft_text, ts)


def chat_link_from_jobs(company, title):
    """回复范围闸门:返回 (岗位清单 record_id, 城市);对不上号返回 (None, "")。"""
    if MODE == "board":
        rid = find_by_key(company, title)
        if not rid:
            return None, ""
        return rid, get_row(rid).get("城市", "")
    if MODE == "excel":
        rid = _x_find_by_key(company, title)
        if not rid:
            return None, ""
        rec = get_row(rid)
        return rid, rec.get("城市", "")
    return _fz.chat_link_from_jobs(company, title)


# ---------------------------------------------------------------------------
# board 模式专属:运行仪表推送 + 浏览器锁(其他模式为空操作)
# ---------------------------------------------------------------------------

def set_meta(platform, info):
    """跑完一轮把运行仪表推给看板「自动求职」页。非 board 模式空操作。"""
    if MODE == "board":
        return _b("set_meta", platform=platform, info=info)
    return None


def browser_lock_acquire(wait_sec=0):
    """写屏幕(点卡/打招呼/发回复)前持锁。非 board 模式空操作。"""
    if MODE == "board":
        return _b("lock", op="acquire", wait_sec=wait_sec)
    return None


def browser_lock_release():
    if MODE == "board":
        return _b("lock", op="release")
    return None


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "mode":
        print(json.dumps({"mode": MODE,
                          "excel_path": EXCEL_PATH if MODE == "excel" else None},
                         ensure_ascii=False))
        return
    if len(sys.argv) >= 2 and sys.argv[1] == "selfcheck":
        rows = list_jobs()
        chats = list_chats()
        print(json.dumps({"mode": MODE, "jobs_rows": len(rows),
                          "chat_rows": len(chats)}, ensure_ascii=False))
        return
    print("用法: store.py mode | selfcheck")


if __name__ == "__main__":
    main()
