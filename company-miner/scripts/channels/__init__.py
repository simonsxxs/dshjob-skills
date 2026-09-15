#!/usr/bin/env python3
"""channels/ —— company-miner 采集渠道包(2026-09-15)

每个采集渠道模块暴露统一契约:
    fetch(cfg, http, words, cities, limit) -> list[job_dict]
- cfg   = config.json 全量 dict(httpget.load_config() 的产物);
- http  = httpget.Fetcher(白名单/robots/限速的唯一网络出口);
- words = 本轮搜索词(派生自 config.search.words 或人设);
- cities= 城市偏好(结构化城市渠道做过滤;文本渠道按词面命中或远程放行);
- limit = 本渠道最多返回条数(≤ limits.max_items_per_channel)。

job_dict 统一键(与总账中文键对齐 + 渠道元信息):
    岗位 / 公司 / 薪资 / 城市 / 职位描述 / JD链接 / 联系方式(list) / 渠道名

每个模块维护模块级 STATUS dict(fetch 开头重置),collect 读完出报告:
    {"channel","fetched","items","robots_blocked","reason"}
"""

import re

# ---- 渠道共用小工具(定义在前,渠道模块 `from . import xxx` 才不循环) ----

# 邮箱提取(spec 契约词形;weekly/v2ex/careers_mail 共用)
EMAIL_RE = re.compile(r"[a-zA-Z0-9._+-]+@(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}")

# 薪资速猜:15-30k / 1.2-1.5万 / 3000-6000元 / 8千-1.2万(文本渠道无结构化字段时用)
SALARY_RE = re.compile(
    r"\d{1,3}(?:\.\d+)?\s*[-~到]\s*\d{1,3}(?:\.\d+)?\s*[kK千万]"
    r"|\d{3,6}\s*[-~到]\s*\d{3,6}")


def city_hit(text, cities):
    """城市偏好命中:文本中出现任一城市名;「远程/remote」视为命中(与地点无关)。"""
    t = (text or "").lower()
    if "远程" in t or "remote" in t:
        return True
    return any(c and c in t for c in (cities or []))


def find_emails(text, cap=2):
    """正则提邮箱,去重保序,截断到 cap。"""
    out, seen = [], set()
    for m in EMAIL_RE.findall(text or ""):
        m = m.strip(".")
        if m and m not in seen:
            seen.add(m)
            out.append(m)
            if len(out) >= cap:
                break
    return out


def guess_salary(text):
    """从自由文本速猜薪资区间;猜不到返回 ""(match-eval 对空薪资不排除)。"""
    m = SALARY_RE.search(text or "")
    return m.group(0) if m else ""


def clean_summary(line):
    """摘要行清洗:去 markdown 符号/emoji 圆圈序号/首尾空白。"""
    s = (line or "").strip()
    s = re.sub(r"^[#>\s\-*·|]+", "", s)
    s = s.replace("**", "").replace("`", "")
    return s.strip()


# ---- 渠道注册表(careers_mail 是联系方式补全步骤,不是采集渠道,不在此列) ----

from . import careers_mail, liepin, tencent, v2ex, weekly, zhaopin  # noqa: E402,F401

CHANNELS = {
    "tencent": tencent,
    "zhaopin": zhaopin,
    "liepin": liepin,
    "weekly": weekly,
    "v2ex": v2ex,
}
