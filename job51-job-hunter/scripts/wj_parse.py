#!/usr/bin/env python3
"""wj_parse.py —— 51JOB 搜索页解析(2026-09-14,job51-hunter-v1)

事实唯一来源:references/job51-survey-2026-09-13.md(2026-09-13 实测)。
未勘测的结构不猜;勘测结论直接写进对应函数注释。

核心事实:
- 列表容器 .joblist(唯一),卡片 .joblist-item;Element-UI 数字分页器
  .el-pagination,非无限滚动(滚到底卡片数不变)。
- 最稳取数口:卡片 div[sensorsname="JobShortExposure"] 的 sensorsdata JSON 属性
  —— jobId/jobTitle/jobSalary/jobArea/jobYear/jobDegree/companyId/jobTime 全有,
  免解析文本。DOM 文本(.jname/.sal/.cname/.tags)仅作兜底。
- 岗位 ID = sensorsdata.jobId(数字,实测 172680253/172001931)。
- 详情 URL 直拼:https://jobs.51job.com/{城市拼音}/{jobId}.html(实测有效),
  省去点击卡片(卡片标题点击由 JS 处理,预期新开标签,未验证)。
- 搜索 URL:https://we.51job.com/pc/search?keyword=<编码>&searchType=2&sortType=0;
  URL 无城市参数,城市走账号意向地/页内筛选(勘测实证,参数名未验证)。
"""

import json
import re
import urllib.parse

# 城市拼音映射:值 = 详情 URL 里的城市段。只放实测城市,新城市逐个实测补
# (补法:随便找该城市一个岗位,看详情 URL 的城市段)。不许猜。
# 待补:北京/上海/广州/深圳/杭州…(勘测未覆盖,URL 城市参数也未验证)
CITY_PINYIN = {
    "徐州": "xuzhou",   # 勘测实测:jobs.51job.com/xuzhou/172680253.html 有效
}

# sensorsdata JSON 里我们认的字段(勘测实证全有)
SENSORS_FIELDS = ["jobId", "jobTitle", "jobSalary", "jobArea", "jobYear",
                  "jobDegree", "jobTime", "companyId", "jobRank", "pageNum"]

# 卡片提取:sensorsdata 原文 + DOM 兜底字段一次 eval 拿全。
# sensorsdata 是 HTML 属性,getAttribute 拿到解码后的字符串;
# JSON.parse 失败时(JS 侧)原样返回字符串,Python 侧再兜底正则。
CARD_EXTRACT_JS = (
    "(()=>{const cards=[...document.querySelectorAll('.joblist-item')];"
    "return JSON.stringify({ok:true,count:cards.length,list:cards.map(c=>{"
    "const sd=c.matches('[sensorsname=\"JobShortExposure\"]')?c:"
    "c.querySelector('[sensorsname=\"JobShortExposure\"]');"
    "const t=c.querySelector('.jname');"
    "const s=c.querySelector('.sal');"
    "const co=c.querySelector('.cname');"
    "return{"
    "sensorsdata:sd?(sd.getAttribute('sensorsdata')||''):'',"
    "jname:t?(t.textContent||'').replace(/\\s+/g,' ').trim():'',"
    "sal:s?(s.textContent||'').trim():'',"
    "cname:co?(co.textContent||'').trim():'',"
    "tags:[...c.querySelectorAll('.tags')]"
    ".map(e=>(e.textContent||'').replace(/\\s+/g,' ').trim()).filter(Boolean)"
    "}})})})()"
)

# 详情页文本提取(读 JD 用;51JOB 详情是独立页面,整页文本,更细的 JD
# 子选择器未勘测,不猜)。⚠️ 这份文本可能含「拖动/滑块」等业务词,
# 只用于 JD 与标题核对,不要拿去跑熔断检测。
DETAIL_TEXT_JS = (
    "(()=>{const c=document.body.cloneNode(true);"
    'c.querySelectorAll("script,style,noscript").forEach(e=>e.remove());'
    "return (c.textContent||'').replace(/\\s+/g,' ').trim().slice(0,6000)})()"
)


def search_url(kw):
    """搜索 URL(勘测实测形态)。URL 无城市参数 —— 城市走账号意向地/cookie,
    筛选参数 key 未验证,不猜。"""
    q = urllib.parse.quote(kw or "")
    return f"https://we.51job.com/pc/search?keyword={q}&searchType=2&sortType=0"


def detail_url(job_id, city="徐州"):
    """直拼详情 URL(勘测实测形态 jobs.51job.com/{城市拼音}/{jobId}.html)。

    城市拼音只放实测值,表外城市直接拒绝 —— 不许猜拼音。
    """
    pinyin = CITY_PINYIN.get(city)
    if not pinyin:
        raise SystemExit(
            f"✗ 城市「{city}」不在城市拼音表里(现有: {list(CITY_PINYIN)})。"
            "拼音要逐个实测(看该城市任一岗位的详情 URL 城市段),先补表再用,不要猜。")
    job_id = str(job_id or "").strip()
    if not job_id.isdigit():
        raise SystemExit(f"✗ jobId「{job_id}」不是数字(sensorsdata.jobId 应为纯数字)。")
    return f"https://jobs.51job.com/{pinyin}/{job_id}.html"


def parse_sensors(raw_str):
    """sensorsdata 属性字符串 → dict。JSON.parse 失败时正则兜底单字段。

    属性值在 DOM 里可能被转义/截断,宽容处理:能解 JSON 用 JSON,
    解不了就逐字段正则抓 "key":"value" / "key":123。
    """
    s = (raw_str or "").strip()
    if not s:
        return {}
    try:
        d = json.loads(s)
        if isinstance(d, dict):
            return {k: ("" if d.get(k) is None else str(d.get(k))) for k in SENSORS_FIELDS}
    except (ValueError, TypeError):
        pass
    out = {}
    for k in SENSORS_FIELDS:
        m = re.search(r'"%s"\s*:\s*"((?:[^"\\]|\\.)*)"' % re.escape(k), s)
        if not m:
            m = re.search(r'"%s"\s*:\s*(\d+)' % re.escape(k), s)
        if m:
            out[k] = m.group(1)
    return out


def parse_cards(raw):
    """CARD_EXTRACT_JS 的返回 → 规范卡片列表。

    sensorsdata 优先(jobId/jobTitle/jobSalary/jobArea/jobYear/jobDegree/jobTime);
    DOM(.jname/.sal/.cname/.tags)只补 sensorsdata 缺的字段。
    """
    if not raw or not isinstance(raw, dict) or not raw.get("ok"):
        return []
    out = []
    for c in raw.get("list") or []:
        sd = parse_sensors(c.get("sensorsdata"))
        title = (sd.get("jobTitle") or c.get("jname") or "").strip()
        salary = (sd.get("jobSalary") or c.get("sal") or "").strip()
        job_id = (sd.get("jobId") or "").strip()
        out.append({
            "job_id": job_id,
            "title": title,
            "salary": salary,
            "company": (c.get("cname") or "").strip(),  # sensorsdata 只有 companyId,公司名走 DOM
            "area": (sd.get("jobArea") or "").strip(),
            "experience": (sd.get("jobYear") or "").strip(),
            "education": (sd.get("jobDegree") or "").strip(),
            "publish_time": (sd.get("jobTime") or "").strip(),
            "tags": c.get("tags") or [],
            "source": "sensorsdata" if job_id else "dom",
        })
    return out


def same_job(title_a, title_b):
    """核对两个标题是不是同一个岗位(防详情张冠李戴)。空值保守返回 False。"""
    a, b = (title_a or "").strip().lower(), (title_b or "").strip().lower()
    if not a or not b:
        return False
    return a in b or b in a
