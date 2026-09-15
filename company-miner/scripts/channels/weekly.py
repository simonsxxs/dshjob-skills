#!/usr/bin/env python3
"""weekly.py —— 阮一峰周刊「谁在招人」渠道(company-miner,2026-09-15)

api.github.com 免登录:
1) 定位月度 issue:Search API 一发定位(is:issue is:open,in:title 谁在招人,
   sort=created desc)。
   🔴 2026-09-15 实测修正:月度 issue 被大量投稿 issue 淹没(>200 条/两周),
   按开 issue 列表翻页永远翻不到 —— search 一发即中,请求预算反而更省;
   search 被限流时退回 issues 列表翻 2 页兜底。
2) GET /repos/ruanyf/weekly/issues/<n>/comments?per_page=100 → 每条评论一家公司。

条目解析:每条评论 = 一行摘要(首行清洗)+ 正文;
- 公司:首行【】组优先,取不到退 f"weekly评论#{comment_id}"(查重稳定键);
- 城市:正文/首行的城市词面或【城市】;
- 联系方式:正则提邮箱;JD链接 = 评论 html_url;职位描述 = 正文。
未认证 GitHub API 限 60 次/时,本轮请求预算:robots 1 + search 1 + comments 1
(兜底 +2),绝不加 token、绝不登录。
"""

import json
import re
from urllib.parse import quote

from . import city_hit, clean_summary, find_emails

API = "https://api.github.com/repos/ruanyf/weekly"
SEARCH = "https://api.github.com/search/issues?q=" + quote(
    "repo:ruanyf/weekly is:issue is:open 谁在招人 in:title") + "&sort=created&order=desc&per_page=5"

STATUS = {"channel": "weekly", "fetched": 0, "items": 0,
          "robots_blocked": 0, "reason": ""}

_BRACKET_RE = re.compile(r"【([^】]{1,40})】")
_COMMENT_ID_RE = re.compile(r"#issuecomment-(\d+)")


def _first_line(body):
    for ln in (body or "").splitlines():
        if ln.strip():
            return clean_summary(ln)
    return ""


def _company_of(summary, html_url):
    """公司名:首行【】组取第一个非城市样组;取不到退评论锚点(查重稳定)。"""
    cands = [g.strip() for g in _BRACKET_RE.findall(summary or "")]
    for c in cands:
        if len(c) >= 2 and not re.fullmatch(r"[\w\u4e00-\u9fa5]{2,3}(市)?", c):
            return c
    if cands:
        return cands[0]
    m = _COMMENT_ID_RE.search(html_url or "")
    return f"weekly评论#{m.group(1)}" if m else ""


def _city_of(text, cities):
    """城市:【】组里的城市样组(且在偏好城市内);远程语义退「远程」。"""
    for g in _BRACKET_RE.findall(text):
        if re.fullmatch(r"[\u4e00-\u9fa5]{2,4}(市)?", g) and any(c in g for c in (cities or [])):
            return g
    if "远程" in text or "remote" in text.lower():
        return "远程"
    return ""


def parse_comments(comments, words, cities, limit):
    """评论 JSON 列表 → job 列表;词/城市过滤(正文含任一搜索词,或城市命中)。"""
    jobs = []
    for c in comments:
        if not isinstance(c, dict):
            continue
        body = c.get("body") or ""
        summary = _first_line(body)
        if not summary:
            continue
        text = summary + "\n" + body
        if not (any(w and w.lower() in text.lower() for w in words)
                or city_hit(text, cities)):
            continue
        html_url = c.get("html_url") or ""
        company = _company_of(summary, html_url)
        if not company:
            continue
        jobs.append({
            "岗位": summary[:60],
            "公司": company,
            "薪资": "",
            "城市": _city_of(text, cities),
            "职位描述": body.strip(),
            "JD链接": html_url,
            "联系方式": find_emails(body),
            "渠道名": "weekly",
        })
        if len(jobs) >= limit:
            break
    return jobs


def _locate_issue(http):
    """定位最新开着的「谁在招人」issue。search 优先,限流退列表翻页。"""
    r = http.get(SEARCH)
    if r["ok"]:
        STATUS["fetched"] += 1
        try:
            items = json.loads(r["text"]).get("items") or []
            it = next((x for x in items
                       if "谁在招人" in (x.get("title") or "") and "issue" in (x.get("html_url") or "")), None)
            if it:
                return it
        except ValueError:
            pass
    for page in (1, 2):                  # 兜底:开 issue 列表翻 2 页
        r = http.get(f"{API}/issues?state=open&per_page=100&page={page}")
        if not r["ok"]:
            STATUS["reason"] = f"issues 第 {page} 页:{r['reason']}"
            if "robots" in r["reason"]:
                STATUS["robots_blocked"] += 1
            return None
        STATUS["fetched"] += 1
        try:
            issues = json.loads(r["text"])
        except ValueError:
            STATUS["reason"] = "issues 返回非 JSON"
            return None
        it = next((x for x in issues
                   if isinstance(x, dict) and "谁在招人" in (x.get("title") or "")), None)
        if it:
            return it
    return None


def fetch(cfg, http, words, cities, limit):
    STATUS.update({"fetched": 0, "items": 0, "robots_blocked": 0, "reason": ""})
    issue = _locate_issue(http)
    if not issue:
        STATUS["reason"] = STATUS["reason"] or "未定位到开着的「谁在招人」issue(月度issue可能未开)"
        return []
    r2 = http.get(f"{API}/issues/{issue['number']}/comments?per_page=100")
    if not r2["ok"]:
        STATUS["reason"] = f"comments:{r2['reason']}"
        return []
    STATUS["fetched"] += 1
    try:
        comments = json.loads(r2["text"])
    except ValueError:
        STATUS["reason"] = "comments 返回非 JSON"
        return []
    jobs = parse_comments(comments, words, cities, limit)
    STATUS["items"] = len(jobs)
    if not jobs:
        STATUS["reason"] = f"issue #{issue['number']} {len(comments)} 条评论无一命中搜索词/城市"
    return jobs
