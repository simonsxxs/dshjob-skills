#!/usr/bin/env python3
"""profile.py —— 薄壳(shim):转发到 job-persona skill 的 persona.py CLI。

2026-09-13 job-persona-skill 拆分:人设档案迁至平台无关的 job-persona skill,
唯一真源 ~/.job-persona/profile.json(本 skill 目录的 profile.json 已迁移删除)。
本文件保持原函数签名不变,chat.py / resume.py / setup.py / enrich.py / pipeline.py
零改动,经 subprocess CLI 走全链路(仿 store.py → board.py 的 _b 模式)。

⚠️ 含个人信息,不进 git。
"""

import json
import os
import subprocess
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(SKILL_DIR, "config.json"), encoding="utf-8") as _f:
    _PERSONA_CFG = (json.load(_f).get("persona") or {})
PERSONA_SCRIPT = os.path.normpath(os.path.join(
    SKILL_DIR, _PERSONA_CFG.get("path") or "../job-persona",
    "scripts", "persona.py"))

# 与 job-persona/scripts/persona.py 的 DEFAULT 保持一致(selftest 直接引用本常量;
# 纯函数判定时不需要起子进程)。
DEFAULT = {
    "name": "",            # 姓名称呼(HR 怎么称呼你)
    "background": "",      # 身份背景一句话(如:5年AI产品经理,做过外呼机器人)
    "years": "",           # 工作年限
    "skills": [],          # 核心技能
    "highlights": [],      # 项目/经历亮点(回复时可引用)
    "expect": {"roles": [], "cities": [], "salary": ""},   # 期望岗位/城市/薪资
    "status": "",          # 在职状态(在职看机会/离职随时到岗)
    "arrive": "",          # 到岗时间
    "tone": "",            # 语气风格(如:直接、礼貌、不绕弯)
    "voice_samples": [],   # 本人话术示例 3~5 条(像本人的关键素材)
    "qa": [],              # 常见问答 [{"q":"为什么离职","a":"..."}]
    "never_say": [],       # 禁区:不承诺/不说的事(如不承诺具体薪资数字)
    "resume_text": "",     # 简历全文(本地文件或 resume.py 抓取)
}


def _p(cmd, stdin_text=None):
    """调 job-persona 的 persona.py CLI,返回 stdout 解析的 JSON;失败 → SystemExit。"""
    p = subprocess.run([sys.executable, PERSONA_SCRIPT, cmd],
                       input=stdin_text, capture_output=True, text=True, timeout=30)
    if p.returncode != 0:
        raise SystemExit(f"✗ persona.py {cmd} 失败: {p.stderr[:300]}")
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise SystemExit(f"✗ persona.py {cmd} 无 JSON 输出: {p.stdout[:200]}")


def load():
    """读完整档案(经 persona.py get,缺字段由 persona.py 用 DEFAULT 补齐)。"""
    return _p("get")


def save(p):
    _p("put", json.dumps(p, ensure_ascii=False))


def set_resume_text(text):
    _p("set-resume", text)


def completeness(p=None):
    """返回 (是否可用, 缺项清单)。「可用」= 足以让回复像本人。"""
    p = p or load()
    missing = []
    if not p.get("background"):
        missing.append("background(身份背景)")
    if not p.get("voice_samples"):
        missing.append("voice_samples(本人话术示例)")
    if not p.get("tone"):
        missing.append("tone(语气风格)")
    return (not missing), missing


def persona_summary(p=None):
    """prepare 用的人设摘要(不含 resume_text 全文,避免上下文爆炸)。"""
    p = p or load()
    return {k: p.get(k) for k in
            ("name", "background", "years", "skills", "highlights",
             "expect", "status", "arrive", "tone", "voice_samples",
             "qa", "never_say")}


if __name__ == "__main__":
    p = load()
    ok, missing = completeness(p)
    print(json.dumps({"persona_script": PERSONA_SCRIPT, "complete": ok,
                      "missing": missing,
                      "has_resume": bool(p.get("resume_text"))},
                     ensure_ascii=False, indent=1))
