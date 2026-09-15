#!/usr/bin/env python3
"""v2ex.py —— V2EX 酷工作 RSS 渠道(company-miner,2026-09-15)

GET https://www.v2ex.com/feed/jobs.xml(Atom RSS,静态免登录;robots.txt
未禁 /feed/,实测可用,单请求覆盖最近 50 条)。

标题形如「[北京] 某公司招某岗位」;description(content)是 HTML 文本,
正则提邮箱;公司名 V2EX 帖子大多不署名,退 f"v2ex#{话题id}"(查重稳定键,
/platform=web 的总账查重键=公司+岗位,稳定公司键防同帖重复入账)。
"""

import re
import xml.etree.ElementTree as ET

from . import city_hit, find_emails, guess_salary

FEED = "https://www.v2ex.com/feed/jobs.xml"
NS = "{http://www.w3.org/2005/Atom}"

STATUS = {"channel": "v2ex", "fetched": 0, "items": 0,
          "robots_blocked": 0, "reason": ""}

_CITY_PREFIX_RE = re.compile(r"^\[([^\]]{2,8})\]\s*")
_TOPIC_ID_RE = re.compile(r"/t/(\d+)")


def _strip_tags(html_text):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html_text or "")).strip()


def parse_feed(xml_text, words, cities, limit):
    """Atom feed → job 列表;词/城市过滤(标题或正文含任一搜索词,或城市命中)。"""
    try:
        root = ET.fromstring(xml_text or "")
    except ET.ParseError:
        return []
    jobs = []
    for e in root.findall(f"{NS}entry"):
        title = " ".join((e.findtext(f"{NS}title") or "").split())   # 标题含换行,归一成单行
        link = ""
        for l in e.findall(f"{NS}link"):
            if l.get("href"):
                link = l.get("href")
                break
        content = _strip_tags(e.findtext(f"{NS}content")
                              or e.findtext(f"{NS}summary") or "")
        if not title or not link:
            continue
        text = title + "\n" + content
        if not (any(w and w.lower() in text.lower() for w in words)
                or city_hit(text, cities)):
            continue
        m_city = _CITY_PREFIX_RE.match(title)
        city = m_city.group(1) if m_city else ""
        if not city:
            city = ("远程" if ("远程" in text or "remote" in text.lower()) else "未标明")
        m_tid = _TOPIC_ID_RE.search(link)
        jobs.append({
            "岗位": _CITY_PREFIX_RE.sub("", title).strip()[:60],
            "公司": f"v2ex#{m_tid.group(1)}" if m_tid else "v2ex发帖",
            "薪资": guess_salary(text),
            "城市": city,
            "职位描述": content,
            "JD链接": link,
            "联系方式": find_emails(content),
            "渠道名": "v2ex",
        })
        if len(jobs) >= limit:
            break
    return jobs


def fetch(cfg, http, words, cities, limit):
    STATUS.update({"fetched": 0, "items": 0, "robots_blocked": 0, "reason": ""})
    r = http.get(FEED)
    if not r["ok"]:
        STATUS["reason"] = f"feed 抓取失败:{r['reason']}"
        if "robots" in r["reason"]:
            STATUS["robots_blocked"] += 1
        return []
    STATUS["fetched"] += 1
    jobs = parse_feed(r["text"], words, cities, limit)
    STATUS["items"] = len(jobs)
    if not jobs:
        STATUS["reason"] = "最近 50 条帖子无一命中搜索词/城市"
    return jobs
