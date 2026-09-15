#!/usr/bin/env python3
"""careers_mail.py —— 官网招聘邮箱补全(company-miner,2026-09-15)

对匹配 pass 的候选做「公司官网招聘邮箱」补全,只读、只 GET:
- 前提:该岗位的来源内容(JD链接/职位描述/weekly 评论正文)中出现过某域名
  URL,且该域名不是招聘平台/CDN(见 PLATFORM_DOMAINS)—— 绝不凭公司名
  猜域名、绝不访问来源里没有的站点;
- 域名经 httpget.allow_host() 登记为临时允许后才访问(白名单纪律不破);
- 单域名最多试 config.contact.careers_paths 前 3 个路径(默认 / /careers
  /join),只 GET,正则提 jobs@/hr@/campus@/career(s)@ 或 mailto:;
- 找不到就返回空,绝不编造邮箱;每轮总上限 10 个域名(config 外的硬顶)。
"""

import re
import time
from urllib.parse import urlsplit

from . import find_emails

STATUS = {"channel": "careers_mail", "fetched": 0, "items": 0,
          "robots_blocked": 0, "reason": ""}

MAX_DOMAINS_PER_ROUND = 10
MAX_PATHS_PER_DOMAIN = 3

# 招聘平台/代码托管/CDN 等:来源内容里出现也不当"公司官网"访问
PLATFORM_DOMAINS = {
    "zhaopin.com", "sou.zhaopin.com", "liepin.com", "lietou-static.com",
    "careers.tencent.com", "tencent.com", "qq.com",
    "v2ex.com", "github.com", "githubusercontent.com", "github.io",
    "mokahr.com", "feishu.cn", "zhipin.com", "lagou.com", "51job.com",
    "kanzhun.com", "maimai.cn", "bosszhipin.com", "mp.weixin.qq.com",
}

_URL_RE = re.compile(r"https?://[a-zA-Z0-9.-]+(?::\d+)?(?:/[^\s\"'<>)]*)?")
# 招聘邮箱词形(spec 契约:jobs@/hr@/campus@/career@ 或任意 mailto)
_CAREER_MAIL_RE = re.compile(
    r"(?:mailto:)?\b(?:jobs|hr|campus|careers?|recruit|join)\s?@"
    r"(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}\b", re.IGNORECASE)
_MAILTO_RE = re.compile(r"mailto:([a-zA-Z0-9._+-]+@(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,})",
                        re.IGNORECASE)


def domains_from_source(job, blocked=None):
    """从 JD链接+职位描述 提候选公司域名(www. 剥离,平台域名排除,去重保序)。"""
    blocked = PLATFORM_DOMAINS | set(blocked or [])
    text = f"{job.get('JD链接', '')}\n{job.get('职位描述', '')}"
    out, seen = [], set()
    for u in _URL_RE.findall(text):
        host = (urlsplit(u if "//" in u else "http://" + u).hostname or "").lower()
        host = host[4:] if host.startswith("www.") else host
        if not host or host in seen:
            continue
        if any(host == b or host.endswith("." + b) for b in blocked):
            continue
        if "." not in host or len(host) > 60:
            continue
        seen.add(host)
        out.append(host)
    return out


def extract_career_mails(html_text, cap):
    """提招聘邮箱:限定词形(jobs@/hr@/campus@/career@/recruit/join)或 mailto:。
    一般邮箱不收 —— 官网页面上随便一个员工邮箱不是投递入口。"""
    out, seen = [], set()
    for m in _CAREER_MAIL_RE.findall(html_text or ""):
        mail = m.replace("mailto:", "").replace(" ", "").strip(".")
        if mail and mail not in seen:
            seen.add(mail)
            out.append(mail)
    for m in _MAILTO_RE.findall(html_text or ""):
        if m not in seen:
            seen.add(m)
            out.append(m)
    return out[:cap]


def enrich(cfg, http, jobs):
    """就地补全 pass 候选的联系方式。返回 (补到邮箱的岗位数, 说明)。"""
    contact_cfg = cfg.get("contact") or {}
    cap = int(contact_cfg.get("max_emails_per_job") or 2)
    paths = [p if p.startswith("/") else "/" + p
             for p in (contact_cfg.get("careers_paths")
                       or ["/careers", "/join", "/jobs", "/join-us"])][:MAX_PATHS_PER_DOMAIN]
    STATUS.update({"fetched": 0, "items": 0, "robots_blocked": 0, "reason": ""})
    enriched, domains_used = 0, []
    for job in jobs:
        if len(domains_used) >= MAX_DOMAINS_PER_ROUND:
            STATUS["reason"] = f"单轮域名上限 {MAX_DOMAINS_PER_ROUND} 已用完,其余岗位跳过补全"
            break
        if job.get("联系方式"):
            continue                     # 来源里已有邮箱,不重复访问官网
        domain = (domains_from_source(job) or [None])[0]
        if not domain:
            continue
        domains_used.append(domain)
        http.allow_host(domain)          # 临时登记(白名单纪律:登记后才访问)
        found = []
        for path in paths:
            r = http.get(f"https://{domain}{path}")
            if not r["ok"]:
                if "robots" in r["reason"]:
                    STATUS["robots_blocked"] += 1
                continue
            STATUS["fetched"] += 1
            found = extract_career_mails(r["text"], cap)
            if found:
                break
            time.sleep(1)                # 同域名多路径之间的礼貌间隔
        if found:
            job["联系方式"] = (job.get("联系方式") or []) + found
            enriched += 1
    STATUS["items"] = enriched
    if not domains_used:
        STATUS["reason"] = "无候选岗位的来源内容含可访问的公司域名,零访问"
    return enriched, f"{len(domains_used)} 域名/{enriched} 岗位补到邮箱"


def fetch(cfg, http, words, cities, limit):
    """契约兼容入口:careers_mail 是联系方式补全步骤,不是采集渠道。"""
    STATUS.update({"fetched": 0, "items": 0, "robots_blocked": 0,
                   "reason": "careers_mail 是 pass 候选的邮箱补全步骤,不产岗位"})
    return []
