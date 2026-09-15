#!/usr/bin/env python3
"""liepin.py —— 猎聘 SEO 落地页渠道(company-miner,2026-09-15)

robots 纪律:liepin robots Disallow /*?*(禁带参 URL),搜索只能走路径式:
1) GET https://www.liepin.com/zhaopin/(壳页,robots 允许的路径 URL);
2) 从壳页「热门职位」锚点提取 /career/<id>/ 落地页链接与词面;
3) 命中搜索词的落地页才是真列表(2026-09-15 实测:career 页直出完整卡片,
   岗位/薪资/区/经验学历/公司/行业/规模;分页 /career/<id>/pn<N>/,N 从 1 起
   表示第 2 页)。
壳页只暴露少量热门落地页,搜索词对不上时如实记 0 条并说明,不用带参 URL。

注意:落地页卡片只有「区」没有城市维度,本渠道不做城市过滤(报告注明),
城市列填区名供人工参考;免登录可见,无需任何账号。
"""

import re
from html.parser import HTMLParser

SHELL = "https://www.liepin.com/zhaopin/"

STATUS = {"channel": "liepin", "fetched": 0, "items": 0,
          "robots_blocked": 0, "reason": ""}


# ---------- 壳页:career 落地页锚点 ----------

class _AnchorParser(HTMLParser):
    """收集 <a href="/career/<id>/">锚文本(热门职位词)。"""

    CAREER_RE = re.compile(r"^https?://www\.liepin\.com/career/\d+/?$")

    def __init__(self):
        super().__init__()
        self.pairs, self._href, self._buf = [], None, []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if self.CAREER_RE.match(href):
                self._href = href if href.endswith("/") else href + "/"
                self._buf = []

    def handle_data(self, data):
        if self._href is not None and data.strip():
            self._buf.append(data.strip())

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            text = "".join(self._buf).strip()
            if text:
                self.pairs.append((self._href, text))
            self._href, self._buf = None, []


def career_anchors(html_text):
    p = _AnchorParser()
    try:
        p.feed(html_text or "")
    except Exception:
        pass
    out, seen = [], set()
    for url, text in p.pairs:
        if url not in seen:
            seen.add(url)
            out.append((url, text))
    return out


def word_match(anchor_text, words):
    """锚文本(去「招聘」后缀)与搜索词互为子串即命中。"""
    label = re.sub(r"招聘$", "", anchor_text or "").strip().lower()
    return any(label and (label in w.lower() or w.lower() in label) for w in words)


# ---------- 落地页:职位卡片 ----------

class _CardParser(HTMLParser):
    """job-list-item 卡片解析(2026-09-15 实测结构)。

    状态机:字段由特征类名开启,记录开标签名(_field_tag),只有对应的
    闭标签才关闭字段 —— 区名 span(类名 ellipsis-1)包在 job-dq-box 里的
    【九原区】才能完整收进来(标签 span 的 </span> 不误伤)。
    标题取 job-title-box 内带 title 属性的 div(实测与文本一致且更稳)。
    """

    def __init__(self):
        super().__init__()
        self.cards, self._cur = [], None
        self._field, self._field_tag = "", ""

    @staticmethod
    def _cls(attrs):
        return dict(attrs).get("class") or ""

    def _flush(self):
        if self._cur and self._cur.get("岗位") and self._cur.get("公司"):
            self.cards.append(self._cur)
        self._cur = None

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        cls = d.get("class") or ""
        if "job-list-item" in cls:
            self._flush()
            self._cur = {"岗位": "", "公司": "", "薪资": "", "城市": "",
                         "职位描述": "", "JD链接": "", "联系方式": [], "渠道名": "liepin"}
            self._field, self._field_tag = "", ""
            return
        if not self._cur:
            return
        if tag == "a":
            href = d.get("href") or ""
            if "/job/" in href and not self._cur["JD链接"]:
                self._cur["JD链接"] = href
            return                          # a 标签本身不收割文本
        if "job-title-box" in cls:
            self._field, self._field_tag = "岗位", tag
            return
        if self._field == "岗位" and d.get("title"):
            self._cur["岗位"] = d["title"].strip()   # 标题子 div 的 title 属性
            return
        if "job-dq-box" in cls:
            self._field, self._field_tag = "城市", tag
            return
        if "job-salary" in cls:
            self._field, self._field_tag = "薪资", tag
            return
        if "company-name" in cls:
            self._field, self._field_tag = "公司", tag
            return
        # labels-tag/company-tags-box/job-labels-box/dq-bracket/未知类:不动字段
        # (岗位/城市的子元素文本继续由 handle_data 收,深度由 _field_tag 控制)

    def handle_data(self, data):
        if self._cur and self._field and data.strip():
            if self._field == "城市":
                self._cur["城市"] += data.strip()     # 【九原区】→ 后处理剥括号
            elif not self._cur[self._field]:
                self._cur[self._field] = data.strip()

    def handle_endtag(self, tag):
        if self._field_tag and tag == self._field_tag:
            self._field, self._field_tag = "", ""

    def close(self):
        super().close()
        self._flush()


def parse_cards(html_text):
    p = _CardParser()
    try:
        p.feed(html_text or "")
        p.close()
    except Exception:
        pass
    for c in p.cards:
        c["城市"] = re.sub(r"[【】\s]+", "", c.get("城市") or "")   # 【九原区】→ 九原区
    return p.cards


def fetch(cfg, http, words, cities, limit):
    """壳页找词 → 命中的 career 落地页逐页采(最多 2 个词面/轮,防请求膨胀)。"""
    STATUS.update({"fetched": 0, "items": 0, "robots_blocked": 0,
                   "reason": "落地页无城市维度,不做城市过滤(城市列=区名)"})
    pages_max = int((cfg.get("limits") or {}).get("max_pages_per_channel") or 3)
    r = http.get(SHELL)
    if not r["ok"]:
        STATUS["reason"] = f"壳页抓取失败:{r['reason']}"
        if "robots" in r["reason"]:
            STATUS["robots_blocked"] += 1
        return []
    STATUS["fetched"] += 1
    anchors = career_anchors(r["text"])
    matched = [(u, t) for u, t in anchors if word_match(t, words)]
    if not matched:
        STATUS["reason"] += f";壳页 {len(anchors)} 个热门落地页无一命中搜索词(robots 禁带参搜索,不用 ?key=)"
        return []
    jobs, seen = [], set()
    for url, label in matched[:2]:
        for page in range(1, pages_max + 1):
            page_url = url if page == 1 else f"{url}pn{page - 1}/"
            r2 = http.get(page_url)
            if not r2["ok"]:
                STATUS["reason"] += f";「{label}」第 {page} 页:{r2['reason']}"
                if "robots" in r2["reason"]:
                    STATUS["robots_blocked"] += 1
                return jobs
            STATUS["fetched"] += 1
            got = parse_cards(r2["text"])
            if not got:
                break
            for job in got:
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
