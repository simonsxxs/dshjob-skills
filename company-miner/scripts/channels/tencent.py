#!/usr/bin/env python3
"""tencent.py —— 腾讯招聘官网 API 渠道(company-miner,2026-09-15)

GET https://careers.tencent.com/tencentcareer/api/post/Query
    ?pageIndex=N&pageSize=100&keyword=<urlencoded>
纯 JSON、免登录(2026-09-15 本机实测可用;careers.tencent.com/robots.txt
302 → 404,按标准视为无 robots 限制,查询参数形态可用)。

实测字段(先抓一次确认过键名):
- RecruitPostName 岗位名 / LocationName 城市 / BGName 事业群 / ProductName 产品线
- Responsibility JD 正文 / PostURL 详情页 / CategoryName 职类 / RequireWorkYearsName 年限
公司名统一记「腾讯-BG」(ComName 实测为空);薪资官网不披露,留空(match-eval 不按空薪资排除)。
"""

import json
from urllib.parse import quote

API = "https://careers.tencent.com/tencentcareer/api/post/Query"

STATUS = {"channel": "tencent", "fetched": 0, "items": 0,
          "robots_blocked": 0, "reason": ""}


def parse_posts(text):
    """解析 Query 接口 JSON → 职位原始 dict 列表;结构不符返回 []。"""
    try:
        d = json.loads(text)
        posts = ((d.get("Data") or {}).get("Posts")) or []
        return [p for p in posts if isinstance(p, dict)]
    except (ValueError, AttributeError):
        return []


def _to_job(p):
    bg = (p.get("BGName") or "").strip()
    return {
        "岗位": (p.get("RecruitPostName") or "").strip(),
        "公司": f"腾讯-{bg}" if bg else "腾讯",
        "薪资": "",   # 官网 API 不披露薪资
        "城市": (p.get("LocationName") or "").strip(),
        "职位描述": (p.get("Responsibility") or "").strip(),
        "JD链接": ((p.get("PostURL") or "").strip()).replace("http://", "https://", 1),
        "联系方式": [],
        "渠道名": "tencent",
    }


def fetch(cfg, http, words, cities, limit):
    """逐词逐页采集,城市偏好过滤(LocationName 精确城市名),截断到 limit。"""
    STATUS.update({"fetched": 0, "items": 0, "robots_blocked": 0, "reason": ""})
    pages_max = int((cfg.get("limits") or {}).get("max_pages_per_channel") or 3)
    jobs, seen = [], set()
    for word in words:
        for page in range(1, pages_max + 1):
            url = f"{API}?pageIndex={page}&pageSize=100&keyword={quote(word)}"
            r = http.get(url)
            if not r["ok"]:
                STATUS["reason"] = f"「{word}」第 {page} 页抓取失败:{r['reason']}"
                if "robots" in r["reason"]:
                    STATUS["robots_blocked"] += 1
                return jobs
            STATUS["fetched"] += 1
            posts = parse_posts(r["text"])
            if not posts:
                break                      # 该词翻完了
            for p in posts:
                job = _to_job(p)
                if not job["岗位"] or not job["公司"]:
                    continue
                if cities and not any(c in job["城市"] for c in cities):
                    continue
                key = (job["公司"], job["岗位"])
                if key in seen:
                    continue
                seen.add(key)
                jobs.append(job)
                if len(jobs) >= limit:
                    STATUS["items"] = len(jobs)
                    return jobs
            if len(posts) < 100:
                break                      # 最后一页
    STATUS["items"] = len(jobs)
    return jobs
