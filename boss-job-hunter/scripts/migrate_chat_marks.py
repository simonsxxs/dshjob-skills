# -*- coding: utf-8 -*-
"""一次性迁移:把沟通记录表「消息内容」旧格式清洗成 行行带 [HR]/[我]/[系统] 标记 的新格式。

用法:
  python migrate_chat_marks.py          # 干跑,只打印 diff
  python migrate_chat_marks.py --apply  # 真写飞书(写后回读断言)
"""
import re
import sys

import feishu

STATUS_WORDS = ("已读", "送达", "未读", "发送中", "失败")
SYS_PAT = re.compile(r"请求交换(电话|微信)已发送|已发送给Boss|系统自动向您匹配")
MARK_RE = re.compile(r"^((\[[^\]]+\]\s*)?)\[(HR|我|系统|草拟[^\]]*)\]\s?(.*)$")


def normalize(cell):
    out = []          # 每项: [dir, time, text]
    for raw in cell.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = MARK_RE.match(line)
        if m:
            tm, dirn, text = (m.group(1) or "").strip(), m.group(3), m.group(4).strip()
            if dirn.startswith("草拟"):
                out.append(["草拟", tm, (f"{tm} " if tm else "") + text])
                continue
            out.append([dirn, tm.strip("[] "), text])
        else:
            if out:
                out[-1][2] = (out[-1][2] + " " + line).strip()
            else:
                out.append(["?", "", line])
    lines = []
    sent_texts = []
    for dirn, tm, text in out:
        if dirn == "我" and text.split(" ")[0] in STATUS_WORDS:
            # 状态词行:去掉状态词,后续续行已并入 text → 变成真正的回复内容
            text = text.split(" ", 1)[1] if " " in text else ""
        if dirn == "HR" and SYS_PAT.search(text):
            dirn = "系统"
        if dirn == "草拟":
            # 已发送过的草拟行丢弃(正文已作为 [我] 行存在)
            if any(text.strip() in s for s in sent_texts):
                continue
            lines.append(f"[草拟] {text}".replace("[草拟] ", f"[草拟] "))
            continue
        if not text:
            continue
        sent_texts.append(text)
        head = f"[{tm}] " if tm else ""
        lines.append(f"{head}[{dirn}] {text}")
    return "\n".join(lines)


def main():
    apply = "--apply" in sys.argv
    d = feishu._cli("+record-list", "--base-token", feishu.BASE,
                    "--table-id", feishu.CHAT_TABLE, "--limit", "200")
    ids = d.get("data", d).get("record_id_list") or []
    recs = feishu._rows_as_dicts(d, table=feishu.CHAT_TABLE)
    changed = 0
    for rid, rec in zip(ids, recs):
        old = rec.get("消息内容", "")
        new = normalize(old)
        if new == old:
            continue
        changed += 1
        print(f"==== {rec.get('公司')} / {rec.get('HR')}")
        for a, b in zip(old.splitlines(), new.splitlines()):
            flag = "  " if a == b else "→ "
            print(f"{flag}- {a}")
            if a != b:
                print(f"{flag}+ {b}")
        if len(new.splitlines()) > len(old.splitlines()):
            for extra in new.splitlines()[len(old.splitlines()):]:
                print(f"  + {extra}")
        if apply:
            feishu.chat_update_messages(rid, new, rec.get("最后消息时间", ""))
    print(f"\n{'已写入' if apply else '干跑'}:共 {changed} 行需要更新"
          f"(共 {len(ids)} 行)")
    if not apply and changed:
        print("确认无误后加 --apply 真写")


if __name__ == "__main__":
    main()
