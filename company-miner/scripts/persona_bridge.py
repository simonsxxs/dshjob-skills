#!/usr/bin/env python3
"""persona_bridge.py —— job-persona CLI 封装(company-miner,2026-09-15)

跨 skill 只走 persona.py CLI 契约(不做代码级 import):
- summary → 偏好全量 JSON(expect.roles/cities/salary、industries、company 等)
- keywords → search_keywords(words 为确认过的搜索词)
- match-eval:stdin {"title","salary","jd","company"} → {"verdict","reason"}
- contact-policy → granted/require_match/confirmed

任何失败都安全降级(空 dict/[]/edge 判定),绝不让采集流程崩在辅助模块上。
"""

import json
import os
import subprocess
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(SKILL_DIR, "config.json")


def _persona_script(cfg=None):
    cfg = cfg or {}
    if not cfg:
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                cfg = json.load(f)
        except (OSError, json.JSONDecodeError):
            cfg = {}
    return os.path.normpath(os.path.join(
        SKILL_DIR, (cfg.get("persona") or {}).get("path") or "../job-persona",
        "scripts", "persona.py"))


def _cli(args, stdin_text=None, timeout=15):
    """跑 persona.py 子命令,stdout 解析 JSON;失败返回 None。"""
    script = _persona_script()
    try:
        p = subprocess.run([sys.executable, script] + args, input=stdin_text,
                           capture_output=True, text=True, timeout=timeout)
        return json.loads(p.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def summary():
    """人设摘要(不含 resume_text)。不可达返回 {}。"""
    return _cli(["summary"]) or {}


def keywords():
    """确认过的搜索词表。不可达返回 []。"""
    d = _cli(["keywords"]) or {}
    return [w for w in (d.get("words") or []) if w]


def match_eval(title, salary, jd="", company=""):
    """单岗匹配判定 → (verdict, reason)。verdict ∈ pass|edge|exclude。

    CLI 不可用时返回 edge(人设判定失败按待人工处理,安全默认,不自动 pass)。
    """
    payload = json.dumps({"title": title, "salary": salary, "jd": jd,
                          "company": company}, ensure_ascii=False)
    d = _cli(["match-eval"], stdin_text=payload)
    if not d or d.get("verdict") not in ("pass", "edge", "exclude"):
        return "edge", "人设 match-eval 不可用,保守按待人工"
    return d.get("verdict"), d.get("reason", "")


def contact_policy():
    """联系资料授予偏好。不可达返回 {}。"""
    return _cli(["contact-policy"]) or {}


def main():
    print(json.dumps({"summary_ok": bool(summary()), "keywords": keywords(),
                      "contact_policy": contact_policy()}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
