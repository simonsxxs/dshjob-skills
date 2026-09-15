#!/usr/bin/env python3
"""zhaopin.py —— 智联静态搜索列表页渠道(company-miner,2026-09-15)

实测要点(2026-09-15 本机 urllib 实测):
- www.zhaopin.com/sou/<关键词>/ 路径式 URL 直出 HTML(每页 20 条,含职位名/
  薪资/公司/城市·区;字段 name/salary60/workCity/cityDistrict/companyName/
  positionURL);分页 /sou/<词>/p<N>/ 同样是纯路径(pageIndex 随之变化);
- robots.txt 当前被 EdgeOne 验证页替代(非标准 robots 内容,robotparser 解析
  为无限制);按已知勘测策略仍只用路径式 URL,绝不用 ?kw= 带参形态;
- 同一 URL 用 curl 会被 EdgeOne 拦、urllib 诚实 UA 反而放行 —— 若哪天
  返回验证页,looks_like_captcha 命中即整渠道记 0 条,绝不绕验证。

解析策略(标准库 html.parser,不硬抠大段正则):
1) 页面内嵌 window.__INITIAL_STATE__ 的 positionList(键名与智联勘测一致:
   name/salary60/salaryReal/workCity/cityDistrict/companyName/positionURL);
2) DOM 兜底:job-card 系列类名(title-row/company/salary/city)。
"""

from html.parser import HTMLParser
from urllib.parse import quote

BASE = "https://www.zhaopin.com/sou"

STATUS = {"channel": "zhaopin", "fetched": 0, "items": 0,
          "robots_blocked": 0, "reason": ""}


def sou_url(word, page=1):
    """路径式搜索 URL(绝无查询参数,规避 robots 的 Disallow: /*?*)。"""
    base = f"{BASE}/{quote(word)}/"
    return base if page <= 1 else f"{base}pn{page}/"


# ---------- 解析 1:__INITIAL_STATE__ JSON ----------

class _ScriptCollector(HTMLParser):
    """收集全部 <script> 正文(不用正则切大段 HTML)。"""

    def __init__(self):
        super().__init__()
        self.texts, self._in = [], False

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self._in = True

    def handle_endtag(self, tag):
        if tag == "script":
            self._in = False

    def handle_data(self, data):
        if self._in:
            self.texts.append(data)


def _balanced_json(s, start):
    """从 s[start] 是 '{' 起做括号配平(跳过字符串字面量),返回 JSON 子串。"""
    depth, in_str, esc = 0, False, False
    for i in range(start, len(s)):
        ch = s[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return s[start:i + 1]
    return ""


def extract_state(html_text, marker="__INITIAL_STATE__"):
    """script 正文里找 marker,配平提取 JSON;返回 dict 或 None。"""
    import json
    sc = _ScriptCollector()
    try:
        sc.feed(html_text or "")
    except Exception:
        return None
    for t in sc.texts:
        i = t.find(marker)
        if i < 0:
            continue
        j = t.find("{", i)
        if j < 0:
            continue
        raw = _balanced_json(t, j)
        try:
            return json.loads(raw)
        except ValueError:
            continue
    return None


def parse_state(html_text):
    """__INITIAL_STATE__.positionList → 岗位 dict 列表。

    2026-09-15 本机实测:/sou/<词>/ 直出页的 positionList 是 **直接数组**
    (20 条/页);旧勘测的 {ok,count,list} 包装形态也兼容。
    """
    st = extract_state(html_text)
    if not st:
        return []
    node = st.get("positionList")
    if isinstance(node, dict):
        items = node.get("list") or []
    elif isinstance(node, list):
        items = node
    else:
        items = []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        city = "·".join(x for x in (it.get("workCity"), it.get("cityDistrict")) if x)
        url = (it.get("positionURL") or "").strip().replace("http://", "https://", 1)
        out.append({
            "岗位": (it.get("name") or "").strip(),
            "公司": (it.get("companyName") or "").strip(),
            "薪资": (it.get("salary60") or it.get("salaryReal") or "").strip(),
            "城市": city,
            "职位描述": "",
            "JD链接": url,
            "联系方式": [],
            "渠道名": "zhaopin",
        })
    return [j for j in out if j["岗位"] and j["公司"]]


# ---------- 解析 2:DOM 兜底(job-card 系列类名) ----------

class _CardParser(HTMLParser):
    """DOM 兜底解析:job-card 家族类名 → 岗位/公司/薪资/城市。"""

    def __init__(self):
        super().__init__()
        self.cards, self._cur = [], None
        self._field = ""

    @staticmethod
    def _cls(attrs):
        return dict(attrs).get("class") or ""

    def handle_starttag(self, tag, attrs):
        cls = self._cls(attrs)
        if "job-card" in cls and "job-card__" not in cls:
            if self._cur and (self._cur.get("岗位") or self._cur.get("公司")):
                self.cards.append(self._cur)
            self._cur = {"岗位": "", "公司": "", "薪资": "", "城市": "",
                         "职位描述": "", "JD链接": "", "联系方式": [], "渠道名": "zhaopin"}
            return
        if not self._cur:
            return
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if "jobdetail" in href and not self._cur["JD链接"]:
                self._cur["JD链接"] = href if href.startswith("http") else \
                    "https://www.zhaopin.com" + href
        for key, mark in (("岗位", "title-row"), ("公司", "company"),
                          ("薪资", "salary"), ("城市", "city")):
            if mark in cls:
                self._field = key
                return
        self._field = ""

    def handle_data(self, data):
        if self._cur and self._field and data.strip():
            self._cur[self._field] += data.strip()

    def handle_endtag(self, tag):
        self._field = ""

    def close(self):
        super().close()
        if self._cur and (self._cur.get("岗位") or self._cur.get("公司")):
            self.cards.append(self._cur)


def parse_cards(html_text):
    p = _CardParser()
    try:
        p.feed(html_text or "")
        p.close()
    except Exception:
        pass
    return [c for c in p.cards if c.get("岗位") and c.get("公司")]


def parse(html_text):
    """总解析:state JSON 优先,DOM 兜底。"""
    return parse_state(html_text) or parse_cards(html_text)


def fetch(cfg, http, words, cities, limit):
    """逐词采集路径式搜索页;城市过滤(workCity·cityDistrict 包含任一偏好城市)。"""
    STATUS.update({"fetched": 0, "items": 0, "robots_blocked": 0, "reason": ""})
    import httpget as _hg
    pages_max = int((cfg.get("limits") or {}).get("max_pages_per_channel") or 3)
    jobs, seen = [], set()
    for word in words:
        for page in range(1, pages_max + 1):
            r = http.get(sou_url(word, page))
            if not r["ok"]:
                STATUS["reason"] = f"「{word}」第 {page} 页:{r['reason']}"
                if "robots" in r["reason"]:
                    STATUS["robots_blocked"] += 1
                return jobs
            STATUS["fetched"] += 1
            if _hg.looks_like_captcha(r["text"]):
                STATUS["reason"] = (f"「{word}」被人机验证墙拦截"
                                    "(EdgeOne Security Verification),不绕过,整渠道 0 条")
                return jobs
            got = parse(r["text"])
            if not got:
                if page == 1:
                    STATUS["reason"] = (f"「{word}」页面无可解析职位"
                                        "(结构未识别或被风控页替代)")
                break
            for job in got:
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
    STATUS["items"] = len(jobs)
    return jobs
