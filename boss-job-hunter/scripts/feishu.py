#!/usr/bin/env python3
"""feishu.py —— 飞书总账读写(流水线用)

## 铁律对应(SKILL.md「🔴 已犯过的错」)

- 写入后必须回读验证,`ok:true` ≠ 数据对了(第 6 条);
  回读断言**具体字段非空**,不只看创建成功。
- `备注` 是人工列,本模块永不写它(第 1/4 条)。
- 不做清场、不做删除 —— 那是用户拍板的操作,本模块只追加 + 更新。

## 用法

    python3 feishu.py create --title "AI产品经理" --company "某公司" ...   # 单条,回读后打印 record_id
    python3 feishu.py mark-sent --record-id recX --time "2026-09-11 23:50:14"
"""

import argparse
import json
import os
import subprocess
import sys
import time

# 凭据/表 ID 只存 config.json 的 feishu 段(本机保管,不硬编码进代码,分发版只带空模板)
_CFG = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "config.json")
with open(_CFG, encoding="utf-8") as _f:
    _FS = (json.load(_f).get("feishu") or {})
BASE = _FS.get("base_token", "")
TABLE = _FS.get("table_id", "")
VIEW = _FS.get("view_id", "")
CHAT_TABLE = _FS.get("chat_table_id", "")
CHAT_VIEW = _FS.get("chat_view_id", "")
CHAT_FIELDS = ["公司", "岗位", "城市", "HR", "消息内容",
               "最后消息时间", "回复状态", "回复时间", "备注"]
CHAT_STATUSES = ["未回复", "草拟", "已回复", "已发简历(按钮)",
                 "已交换联系方式(按钮)", "待人工", "失败"]

# 视图显示顺序(2026-09-11 定稿),写行时按这个顺序给 cells
FIELDS = ["岗位", "公司", "薪资", "城市", "地址", "匹配理由",
          "JD链接", "职位描述", "话术", "发送状态", "发送时间", "备注"]

PRESET_GREETING = ("占用您百忙之中的一点时间,关注贵公司很久了,"
                   "和我的职业规划很吻合,想和您聊聊")


def _cli(*args):
    """跑一条 lark-cli base 命令,返回解析后的 JSON。失败抛 SystemExit。"""
    env = dict(os.environ)
    env["LARK_CLI_NO_PROXY"] = "1"
    env["PATH"] = os.path.expanduser("~/.npm-global/bin") + ":" + env.get("PATH", "")
    p = subprocess.run(
        ["lark-cli", "base"] + list(args) + ["--as", "user", "--format", "json"],
        capture_output=True, text=True, env=env, timeout=60)
    raw = p.stdout
    i = raw.find("{")
    if i < 0:
        raise SystemExit(f"✗ lark-cli 无 JSON 输出: {raw[:300]} {p.stderr[:300]}")
    d = json.loads(raw[i:])
    if d.get("code") not in (0, None, "0"):
        raise SystemExit(f"✗ lark-cli 业务失败: {json.dumps(d, ensure_ascii=False)[:400]}")
    return d


def row_cells(title, company, salary, city, address, hits, url, jd,
              status, greet_time=""):
    """按 FIELDS 顺序拼一行(备注留空 —— 人工列)。"""
    return [title, company, salary, city, address, "、".join(hits or []),
            url, jd, PRESET_GREETING, status, greet_time, ""]


def _names_by_id(table=TABLE):
    """field id → 字段名(名字映射的唯一可信来源)。

    🔴 2026-09-12 踩到(错误 10 变体):映射必须按**目标表**查,
    拿岗位清单的映射去解沟通记录表,全部字段名对不上、回读断言全空。
    """
    d = _cli("+field-list", "--base-token", BASE, "--table-id", table)
    inner = d.get("data", d)
    return {f["id"]: f["name"] for f in (inner.get("fields") or [])}


def _rows_as_dicts(d, table=TABLE):
    """把 record-get/record-list 的返回转成 [ {字段名: 值} ]。

    🔴 2026-09-11 踩到:行数组顺序 = field_id_list 的顺序,**不是**视图顺序,
    也不是 field-list 的顺序。必须按返回体里自带的 field_id_list + field-list
    的 id→名 映射来对位,任何"按固定下标取列"都会错位。
    🔴 table 参数必须与被读的表一致(见 _names_by_id 注释)。
    """
    nid = _names_by_id(table)
    inner = d.get("data", d)
    ids = inner.get("field_id_list") or []
    out = []
    for row in (inner.get("data") or []):
        rec = {}
        for fid, val in zip(ids, row):
            name = nid.get(fid, fid)
            if isinstance(val, list):
                val = "、".join(str(x) for x in val)
            rec[name] = "" if val is None else str(val)
        out.append(rec)
    return out


def _read_record(rid, want_name="岗位", tries=4, wait=1.5):
    """读单条记录,带重试。

    🔴 2026-09-12 实测:批量创建后**立刻** record-get 常拿到空行
    (飞书最终一致性延迟,短则 <1s 长则 3s+),不能据此判定"写入失败"。
    必须带重试;仍拿不到才算真的有问题。
    """
    for i in range(tries):
        got = _cli("+record-get", "--base-token", BASE, "--table-id", TABLE,
                   "--json", json.dumps({"record_id_list": [rid]}, ensure_ascii=False))
        recs = _rows_as_dicts(got)
        if recs and recs[0].get(want_name, "").strip():
            return recs[0]
        if i < tries - 1:
            time.sleep(wait)
    return recs[0] if recs else {}


def create_row(cells):
    """写单条并**回读断言关键列非空**,返回 record_id。

    🔴 铁律 6:回读要断言具体字段,不是只看创建成功。
    """
    d = _cli("+record-batch-create", "--base-token", BASE, "--table-id", TABLE,
             "--json", json.dumps({"fields": FIELDS, "rows": [cells]},
                                  ensure_ascii=False))
    inner = d.get("data", d)
    ids = inner.get("record_id_list") or inner.get("record_ids") or []
    if not ids:
        raise SystemExit(f"✗ 创建成功但拿不到 record_id: {json.dumps(d, ensure_ascii=False)[:400]}")
    rid = ids[0]

    # 回读验证(铁律 6:断言具体字段,不只看创建成功;带重试防一致性延迟)
    r = _read_record(rid)
    checks = {"岗位": cells[0], "公司": cells[1], "发送状态": cells[9]}
    bad = []
    for name, want in checks.items():
        gv = r.get(name, "")
        if want and want not in gv:
            bad.append(f"{name}: 想要「{want}」实际「{gv[:50]}」")
    jd_s = r.get("职位描述", "")
    if len(jd_s.strip()) < 30:
        bad.append(f"职位描述疑似空(长度 {len(jd_s.strip())})")
    if bad:
        raise SystemExit("✗ 回读断言失败 → " + "; ".join(bad))
    return rid


def mark_sent(record_id, ts):
    """把已发送状态回写到总账,并回读验证。"""
    d = _cli("+record-batch-update", "--base-token", BASE, "--table-id", TABLE,
             "--json", json.dumps(
                 {"record_id_list": [record_id],
                  "patch": {"发送状态": "已发送", "发送时间": ts}},
                 ensure_ascii=False))
    recs0 = _read_record(record_id, want_name="发送状态")
    st_s = recs0.get("发送状态", "")
    if "已发送" not in st_s:
        raise SystemExit(f"✗ 回读发送状态异常: {st_s[:80]}")
    return True


def find_by_key(company, title):
    """按 公司+岗位 找 record_id(补写历史数据用)。找不到返回 None。"""
    d = _cli("+record-list", "--base-token", BASE, "--table-id", TABLE,
             "--limit", "200")
    inner = d.get("data", d)
    ids = inner.get("record_id_list") or []
    recs = _rows_as_dicts(d)
    for rid, rec in zip(ids, recs):
        if (company in rec.get("公司", "")
                and title.strip().lower() in rec.get("岗位", "").strip().lower()):
            return rid
    return None


# ---------------------------------------------------------------------------
# 沟通记录表(一会话一行,消息内容单元格累积更新 —— 用户 2026-09-12 拍板)
# ---------------------------------------------------------------------------

def _read_record_t(table, rid, want_name, tries=4, wait=1.5):
    """_read_record 的表参数化版本(沟通记录表用)。"""
    recs = []
    for i in range(tries):
        got = _cli("+record-get", "--base-token", BASE, "--table-id", table,
                   "--json", json.dumps({"record_id_list": [rid]}, ensure_ascii=False))
        recs = _rows_as_dicts(got, table=table)
        if recs and recs[0].get(want_name, "").strip():
            return recs[0]
        if i < tries - 1:
            time.sleep(wait)
    return recs[0] if recs else {}


def chat_find_row(company, hr_name="", title_hint=""):
    """在「沟通记录」表按 公司(+HR名) 找已有会话行。

    返回 (record_id, 消息内容) ;没有返回 (None, "")。
    会话行按「公司+HR」定位(同一公司多岗位时 HR 名区分;HR 名重复时再比 title_hint)。
    """
    d = _cli("+record-list", "--base-token", BASE, "--table-id", CHAT_TABLE,
             "--limit", "200")
    inner = d.get("data", d)
    ids = inner.get("record_id_list") or []
    recs = _rows_as_dicts(d, table=CHAT_TABLE)
    for rid, rec in zip(ids, recs):
        if company not in rec.get("公司", ""):
            continue
        if hr_name and hr_name not in rec.get("HR", ""):
            continue
        if title_hint and title_hint.strip().lower() not in rec.get("岗位", "").strip().lower():
            continue
        return rid, rec.get("消息内容", "")
    return None, ""


def chat_create(company, title, city, hr_name, msg_content, last_ts,
                status="未回复"):
    """新建会话行并回读断言,返回 record_id。

    🔴 铁律 6:断言具体字段非空,不看"创建成功"。备注列永不写。
    """
    cells = [company, title, city, hr_name, msg_content, last_ts, status, "", ""]
    d = _cli("+record-batch-create", "--base-token", BASE, "--table-id", CHAT_TABLE,
             "--json", json.dumps({"fields": CHAT_FIELDS, "rows": [cells]},
                                  ensure_ascii=False))
    inner = d.get("data", d)
    ids = inner.get("record_id_list") or inner.get("record_ids") or []
    if not ids:
        raise SystemExit(f"✗ 会话行创建成功但拿不到 record_id: {json.dumps(d, ensure_ascii=False)[:400]}")
    rid = ids[0]
    r = _read_record_t(CHAT_TABLE, rid, "消息内容")
    bad = []
    for name, want in (("公司", company), ("岗位", title), ("消息内容", msg_content[:20])):
        gv = r.get(name, "")
        if want and want not in gv:
            bad.append(f"{name}: 想要「{want}」实际「{gv[:50]}」")
    if bad:
        raise SystemExit("✗ 会话行回读断言失败 → " + "; ".join(bad))
    return rid


def chat_update_messages(rid, msg_content, last_ts):
    """更新已有会话行的「消息内容」累积单元格 + 「最后消息时间」,回读断言。"""
    _cli("+record-batch-update", "--base-token", BASE, "--table-id", CHAT_TABLE,
         "--json", json.dumps(
             {"record_id_list": [rid],
              "patch": {"消息内容": msg_content, "最后消息时间": last_ts}},
             ensure_ascii=False))
    r = _read_record_t(CHAT_TABLE, rid, "消息内容")
    gv = r.get("消息内容", "")
    if msg_content[:20] not in gv:
        raise SystemExit(f"✗ 消息单元格更新回读失败: 想要「{msg_content[:30]}…」实际「{gv[:50]}」")
    return True


def chat_mark(rid, status, reply_ts=""):
    """更新回复状态。status 必须在 CHAT_STATUSES 内。"""
    if status not in CHAT_STATUSES:
        raise SystemExit(f"✗ 非法回复状态「{status}」,候选: {CHAT_STATUSES}")
    patch = {"回复状态": status}
    if reply_ts:
        patch["回复时间"] = reply_ts
    _cli("+record-batch-update", "--base-token", BASE, "--table-id", CHAT_TABLE,
         "--json", json.dumps({"record_id_list": [rid], "patch": patch},
                              ensure_ascii=False))
    r = _read_record_t(CHAT_TABLE, rid, "回复状态")
    gv = r.get("回复状态", "")
    if status not in gv:
        raise SystemExit(f"✗ 回复状态回读失败: 想要「{status}」实际「{gv[:30]}」")
    return True


def chat_append_draft(rid, draft_text, ts):
    """把拟回复以「[草拟 HH:MM] …」形式追加到消息内容单元格末尾(人工过目用)。"""
    r = _read_record_t(CHAT_TABLE, rid, "消息内容")
    cur = r.get("消息内容", "")
    new = (cur + ("\n" if cur else "") + f"[草拟 {ts}] {draft_text}")
    return chat_update_messages(rid, new, r.get("最后消息时间", ts))


def chat_link_from_jobs(company, title):
    """拿「岗位清单」里该公司+岗位的行,返回 (record_id, 城市)。

    回复范围闸门:对不上号的会话不回复(只采集)。城市也从此带出。
    """
    rid = find_by_key(company, title)
    if not rid:
        return None, ""
    got = _cli("+record-get", "--base-token", BASE, "--table-id", TABLE,
               "--json", json.dumps({"record_id_list": [rid]}, ensure_ascii=False))
    recs = _rows_as_dicts(got)
    return rid, (recs[0].get("城市", "") if recs else "")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("create")
    for name, key in [("title", 0), ("company", 1), ("salary", 2), ("city", 3),
                      ("address", 4), ("hits", 5), ("url", 6), ("jd", 7),
                      ("status", 9), ("time", 10)]:
        c.add_argument(f"--{name}", default="")
    c.add_argument("--hits-json", default="[]")

    m = sub.add_parser("mark-sent")
    m.add_argument("--record-id", required=True)
    m.add_argument("--time", required=True)

    f = sub.add_parser("find")
    f.add_argument("--company", required=True)
    f.add_argument("--title", required=True)

    a = ap.parse_args()
    if a.cmd == "create":
        rid = create_row(row_cells(
            a.title, a.company, a.salary, a.city, a.address,
            json.loads(a.hits_json), a.url, a.jd, a.status, a.time))
        print(rid)
    elif a.cmd == "mark-sent":
        mark_sent(a.record_id, a.time)
        print("ok")
    elif a.cmd == "find":
        print(find_by_key(a.company, a.title) or "")


if __name__ == "__main__":
    main()
