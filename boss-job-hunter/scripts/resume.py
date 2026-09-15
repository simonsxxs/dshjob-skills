#!/usr/bin/env python3
"""resume.py —— BOSS 在线简历只读抓取(2026-09-13 v2)

用途:`config.resume.source=boss_online` 时,把在线简历全文抓下来落进
`profile.json` 的 `resume_text`(供匹配关键词建议 / 人岗匹配复核 / 回复人设上下文)。

铁律对齐:
- **全程只读**:只导航 + eval 读文本,不点击、不改简历、不计浏览额度(非职位列表页);
- **不编辑在线简历**:本模块没有任何写操作;
- 页面结构未现场勘测前,先用 `probe`  dump 结构,确认后再 `fetch`(见
  `references/boss-resume.md`);结构对不上就停,不用猜测选择器硬抓。

## 用法

    python3 scripts/resume.py probe            # 只读 dump 页面结构与分段标题(勘测用)
    python3 scripts/resume.py fetch            # 抓取全文 → profile.json.resume_text
    python3 scripts/resume.py fetch --print    # 只打印不落盘(干跑)
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boss_parse  # noqa: E402
import bridge  # noqa: E402
import profile as prof  # noqa: E402

# 候选 URL(2026-09-13 初版,未经现场勘测;probe 时如 404/跳转以实际为准并更新)
RESUME_URL = "https://www.zhipin.com/web/geek/resume"

# 分段标题(BOSS 在线简历的常见区块;fetch 按这些标题切文本,
# 标题不存在时降级为全文保留 —— 宁多勿缺,全文对匹配/拟稿同样可用)
SECTION_HEADS = ["基本信息", "求职期望", "期望职位", "工作经历",
                 "项目经历", "教育经历", "自我评价", "技能"]


def _goto():
    bridge.navigate(RESUME_URL, new_tab=False)
    time.sleep(3)
    return bridge.page_url()


def _body_text():
    """整页正文文本(折兼容字形)。"""
    raw = bridge.evaluate("(()=>document.body?document.body.innerText:'')()")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (ValueError, TypeError):
            pass
    text = raw if isinstance(raw, str) else str(raw or "")
    return boss_parse.fold_compat(text)


def probe():
    """勘测:打印 URL、页面标题、命中的分段标题与前 600 字。"""
    url = _goto()
    text = _body_text()
    found = [h for h in SECTION_HEADS if h in text]
    print(json.dumps({
        "url": url,
        "is_resume_page": "resume" in url,
        "text_len": len(text),
        "section_heads_found": found,
        "head_600": text[:600],
    }, ensure_ascii=False, indent=1))
    print("—— 把这份输出整理进 references/boss-resume.md(勘测记录)")


def fetch(save=True):
    """抓取简历全文。返回文本;save=True 时落 profile.json.resume_text。"""
    url = _goto()
    if "login" in url or "/web/user/" in url:
        raise SystemExit("✗ 未登录(被重定向到登录页)。先过 wait_login.py 登录闸门")
    text = _body_text()
    if len(text) < 50:
        raise SystemExit(f"✗ 页面文本异常短({len(text)} 字),可能没渲染出来或被拦截。"
                         "先跑 resume.py probe 看页面实际状态")
    found = [h for h in SECTION_HEADS if h in text]
    if len(found) < 2:
        raise SystemExit(f"✗ 只命中 {len(found)} 个分段标题({found}),"
                         "页面结构与预期不符 —— 停。先 probe 并更新 "
                         "references/boss-resume.md 的勘测记录")
    if save:
        prof.set_resume_text(text)
        print(f"✓ 简历全文 {len(text)} 字 → profile.json.resume_text;"
              f"命中分段 {len(found)} 个: {found}")
    else:
        print(text)
    return text


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("probe")
    f = sub.add_parser("fetch")
    f.add_argument("--print", dest="dry", action="store_true",
                   help="只打印不落盘(干跑)")
    a = ap.parse_args()
    if a.cmd == "probe":
        probe()
    elif a.cmd == "fetch":
        fetch(save=not a.dry)


if __name__ == "__main__":
    main()
