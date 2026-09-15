#!/usr/bin/env python3
"""setup.py —— 启动向导:一次问完,落盘校验,之后全自动(2026-09-13 v2)

## 用法(Agent 驱动)

    python3 scripts/setup.py questions   # 打印标准问题清单(开局照着问)
    python3 scripts/setup.py show        # 当前配置摘要 + 人设完整度(已有配置时复述确认)
    python3 scripts/setup.py init [选项]  # 落盘(只改给到的项,其余不动)
    python3 scripts/setup.py check       # 校验配置可跑;exit 1=有硬错误

## init 选项

    --storage feishu|excel
    --resume-source none|local|boss_online   --resume-file <txt/md 路径>
    --words "AI产品经理,产品经理"  --cities "苏州,南京"
    --match "AI|人工智能,产品"     --exclude "兼职,实习"
    --greet-mode dry_run|button_only
    --after-greet ask|auto_reply|no        --reply-send auto|confirm
    --daily-greeting 150
    --persona-json <人设 JSON 文件路径>     # 字段见 profile.py DEFAULT

铁律:模式从 dry_run 切 button_only 仍需用户在对话里明确同意一次,
setup.py 只负责记录,不等于授权。
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import profile as prof  # noqa: E402

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(SKILL_DIR, "config.json")
CITIES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "boss_cities.json")

QUESTIONS = [
    "1. 记录写哪里:HTML 看板(默认,本地只读网页)/ 飞书在线表 / 本地 Excel?"
    "(--storage board|feishu|excel)",
    "2. 简历用哪份:自己给文件(txt/md)/ 让 Agent 去读 BOSS 在线简历 / 不用简历?"
    "(--resume-source local|boss_online|none)",
    "3. 搜索关键词 × 城市,命中词、排除词?(--words/--cities/--match/--exclude;"
    "选了简历的话,我可以先读简历给你提议一组词,你确认)",
    "4. 打招呼模式:先 dry_run 只看表,还是直接发(button_only)?当日打招呼上限?",
    "5. 投递完成后:自动进入沟通回复 / 问你一次 / 收工?(--after-greet)",
    "6. 回复发送:全自动直发 / 每批确认一次?(--reply-send;"
    "高风险话题两种都会留人工)",
    "7. 人设档案:称呼、背景、年限、技能、项目亮点、期望岗位/城市/薪资、"
    "在职状态、语气风格、3~5 条你自己会发的回复示例、常见问答(离职原因等)、"
    "绝对不能说的话。给我素材即可,我来整理(--persona-json)",
]


def load_config():
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def _split(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def cmd_show():
    cfg = load_config()
    p = prof.load()
    ok, missing = prof.completeness(p)
    out = {
        "storage": cfg.get("storage", {"mode": "feishu(默认)"}),
        "resume": cfg.get("resume", {"source": "none"}),
        "flow": cfg.get("flow", {"after_greet": "ask", "reply_send": "auto"}),
        "search": cfg.get("search", {}),
        "mode": cfg.get("mode"), "greet_mode": cfg.get("greet_mode"),
        "daily_greeting": cfg.get("limits", {}).get("daily_greeting"),
        "persona_complete": ok, "persona_missing": missing,
        "has_resume_text": bool(p.get("resume_text")),
    }
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if not ok:
        print("⚠️ 人设档案不全,自动回复将用模板兜底(不像本人)。缺:", "、".join(missing))


def cmd_init(a):
    cfg = load_config()
    if a.storage:
        cfg.setdefault("storage", {})["mode"] = a.storage
    if a.resume_source:
        r = cfg.setdefault("resume", {})
        r["source"] = a.resume_source
        if a.resume_file:
            r["local_path"] = a.resume_file
    if a.resume_file and not a.resume_source:
        cfg.setdefault("resume", {}).update(source="local", local_path=a.resume_file)
    if a.resume_file:
        with open(os.path.expanduser(a.resume_file), encoding="utf-8") as f:
            prof.set_resume_text(f.read())
        print(f"✓ 简历已读入 profile.json.resume_text({a.resume_file})")
    for k, v in (("words", a.words), ("cities", a.cities),
                 ("match", a.match), ("exclude", a.exclude)):
        if v is not None:
            cfg.setdefault("search", {})[k] = v
    if a.greet_mode:
        cfg["greet_mode"] = a.greet_mode
        if a.greet_mode == "dry_run":
            cfg["mode"] = "dry_run"
    if a.after_greet:
        cfg.setdefault("flow", {})["after_greet"] = a.after_greet
    if a.reply_send:
        cfg.setdefault("flow", {})["reply_send"] = a.reply_send
    if a.daily_greeting:
        cfg.setdefault("limits", {})["daily_greeting"] = a.daily_greeting
    if a.persona_json:
        with open(os.path.expanduser(a.persona_json), encoding="utf-8") as f:
            got = json.load(f)
        p = prof.load()
        p.update(got)
        prof.save(p)
        print(f"✓ 人设档案已写入({a.persona_json})")
    save_config(cfg)
    print("✓ config.json 已更新")
    return cmd_check(quiet=True)


def cmd_check(quiet=False):
    """硬错误 → exit 1;不完整但可跑 → 警告。"""
    cfg = load_config()
    errors, warns = [], []

    st = (cfg.get("storage") or {}).get("mode", "feishu")
    if st == "excel":
        try:
            import openpyxl  # noqa: F401
        except ImportError:
            errors.append("storage.mode=excel 但未安装 openpyxl → pip3 install openpyxl")
    elif st == "board":
        import store as _st
        if not os.path.isfile(_st.BOARD_SCRIPT):
            errors.append(f"storage.mode=board 但找不到 job-board: {_st.BOARD_SCRIPT}"
                          "(检查 config.json → board.path)")
    elif st != "feishu":
        errors.append(f"storage.mode 非法: {st}(候选 board|feishu|excel)")

    fl = cfg.get("flow") or {}
    if fl.get("after_greet", "ask") not in ("ask", "auto_reply", "no"):
        errors.append(f"flow.after_greet 非法: {fl.get('after_greet')}")
    if fl.get("reply_send", "auto") not in ("auto", "confirm"):
        errors.append(f"flow.reply_send 非法: {fl.get('reply_send')}")

    rs = (cfg.get("resume") or {}).get("source", "none")
    if rs == "local":
        path = (cfg.get("resume") or {}).get("local_path", "")
        if not path or not os.path.isfile(os.path.expanduser(path)):
            errors.append(f"resume.source=local 但文件不可读: {path!r}")
        elif not prof.load().get("resume_text"):
            warns.append("resume_text 为空 → 跑一次 setup.py init --resume-file 读入")
    elif rs not in ("none", "boss_online"):
        errors.append(f"resume.source 非法: {rs}")
    if rs == "boss_online" and not prof.load().get("resume_text"):
        warns.append("boss_online 但 resume_text 为空 → 进入流程后跑 resume.py fetch")

    cities = (cfg.get("search") or {}).get("cities", "")
    if cities:
        with open(CITIES_PATH, encoding="utf-8") as f:
            known = json.load(f)
        bad = [c for c in _split(cities) if c not in known]
        if bad:
            errors.append(f"城市名不认识: {bad}(必须在 373 城表内)")
    if not (cfg.get("search") or {}).get("words"):
        warns.append("search.words 为空 → 队列构建时需要用户再给关键词")

    ok, missing = prof.completeness()
    if not ok:
        warns.append("人设档案不全(回复将模板兜底): " + "、".join(missing))

    for w in warns:
        print("⚠️", w)
    if errors:
        for e in errors:
            print("✗", e)
        raise SystemExit(1)
    if not quiet:
        print("✓ 配置校验通过")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("questions")
    sub.add_parser("show")
    sub.add_parser("check")
    i = sub.add_parser("init")
    i.add_argument("--storage", choices=["board", "feishu", "excel"])
    i.add_argument("--resume-source", choices=["none", "local", "boss_online"])
    i.add_argument("--resume-file")
    for name in ("words", "cities", "match", "exclude"):
        i.add_argument(f"--{name}")
    i.add_argument("--greet-mode", choices=["dry_run", "button_only"])
    i.add_argument("--after-greet", choices=["ask", "auto_reply", "no"])
    i.add_argument("--reply-send", choices=["auto", "confirm"])
    i.add_argument("--daily-greeting", type=int)
    i.add_argument("--persona-json")

    a = ap.parse_args()
    if a.cmd == "questions":
        print("开局问题清单(一次问完):\n" + "\n".join(QUESTIONS))
    elif a.cmd == "show":
        cmd_show()
    elif a.cmd == "check":
        cmd_check()
    elif a.cmd == "init":
        cmd_init(a)


if __name__ == "__main__":
    main()
