#!/usr/bin/env python3
"""zl_parse.py —— 智联搜索页解析(2026-09-14,zhilian-hunter-v1)

事实唯一来源:references/zhilian-survey-2026-09-13.md(2026-09-13 实测)。
未勘测的结构不猜;勘测期踩到的坑直接写进对应函数注释。

核心事实:
- 列表数据全量镜像在 window.__INITIAL_STATE__.positionList(20 条/屏,
  与卡片 DOM 一一对应),单项含 positionNumber/name/salary60/salaryReal/
  workCity/cityDistrict/education/workingExp/publishTime/positionURL 等。
  → 采集以读 state 为主,DOM 只作兜底。
- ⚠️ 卡片标题反爬:.vue-clamp__text 的 innerText / aria-label 读出来是空字符串
  (标题肉眼可见),DOM 兜底读标题必须用 .job-card__title-row 的 textContent。
- 岗位 ID = positionNumber(形如 CC138117190J40894234105),卡片 DOM 无 href/data-id。
- 点卡片不新开标签,右栏 .job-detail-panel 内联刷新,state.selectedJobId 跟着变
  → 核对详情用 selectedJobId == 卡片 positionNumber,防张冠李戴。
- 搜索 URL 规范形态:https://www.zhaopin.com/jobs?jl=<城市码>&kw=<编码关键词>
  (sou.zhaopin.com 会 302 到此)。jl 实测 530=北京;徐州码未取 ——
  首页默认就是徐州站,所以徐州用不带 jl 的 URL,让站点用默认城市。
"""

import json
import re
import urllib.parse

# 城市码对照表:值 = jl 参数;None = 码未实测,search_url 会省略 jl 让站点用默认城市。
# ⚠️ 只放实测/用户指定的城市,新城市必须逐个实测补码(勘测报告「未勘测清单」第 4 条)。
CITY_CODES = {
    "徐州": None,   # 首页默认徐州站;不带 jl 即徐州
    "徐州": "637",  # 2026-09-14 建设期实测:首页 state cookieCity = {id:"637",name:"徐州"}
    "北京": "530",  # 勘测实测 jl=530=北京
}

POSITION_NUMBER_RE = re.compile(r"CC[A-Z0-9]*J\d{6,}")

# state 单项里我们认的字段。⚠️ 2026-09-14 建设期实测修正:
# 岗位 ID 字段名**不固定** —— 勘测样本(jl=530 北京)里是 positionNumber,
# 无 jl 全国搜索页里没有 positionNumber,同名字段是 number(另有 jobId);
# 公司字段 companyName 其实就在 state 单项里(勘测报告写"等字段"没列全)。
# 所以 ID 按 positionNumber → number → jobId 顺序取,公司直接读 companyName。
STATE_FIELDS = ["positionNumber", "number", "jobId", "name", "salary60", "salaryReal",
                "workCity", "cityDistrict", "cityId", "education", "workingExp",
                "publishTime", "positionURL", "positionUrl", "companyName",
                "companyNumber", "applyType", "chatWindow"]

# 读整份列表 state。一次 eval 拿全:卡片数组 + 滚动/详情核对要用的字段。
STATE_EXTRACT_JS = (
    "(()=>{const s=window.__INITIAL_STATE__||{};"
    "const list=(s.positionList||[]).map(p=>{const o={};"
    "%s.forEach(k=>{o[k]=(p[k]===undefined||p[k]===null)?'':String(p[k])});return o});"
    "return JSON.stringify({ok:true,count:list.length,list:list,"
    "selectedJobId:s.selectedJobId||'',"
    "hasMore:!!s.hasMore,loadingMore:!!s.loadingMore,"
    "pageSize:s.pageSize||0})})()"
    % json.dumps(STATE_FIELDS)
)

# DOM 兜底:state 读不到时才用。
# 🔴 标题必须 textContent(.vue-clamp__text 的 innerText 是空的,勘测报告第三节)。
CARD_EXTRACT_JS = (
    "(()=>{const cards=[...document.querySelectorAll('.job-card')];"
    "return JSON.stringify({ok:true,count:cards.length,list:cards.map(c=>{"
    "const t=c.querySelector('.job-card__title-row');"
    "const s=c.querySelector('.job-card__salary');"
    "const co=c.querySelector('.job-card__company-name');"
    "const loc=c.querySelector('.job-card__location');"
    "return{"
    "title:t?(t.textContent||'').replace(/\\s+/g,' ').trim():'',"
    "salary:s?(s.textContent||'').trim():'',"
    "company:co?(co.textContent||'').trim():'',"
    "location:loc?(loc.textContent||'').trim():'',"
    "tags:[...c.querySelectorAll('.job-card__skill-tag')]"
    ".map(e=>(e.textContent||'').trim()).filter(Boolean)}"
    "})})})()"
)

# 右栏内联详情探针(勘测实证:点卡片后右栏 .job-detail-panel 内联刷新,
# state.selectedJobId 变成被点岗位的 positionNumber)。
# 核对链:点击卡片 → 读 selectedJobId → 必须等于该卡 positionNumber,否则 JD 张冠李戴。
# JD 文本取 .job-detail-panel 容器文本(容器本身勘测实证;更细的 JD 子选择器未勘测,不猜)。
DETAIL_PROBE_JS = (
    "(()=>{const s=window.__INITIAL_STATE__||{};"
    "const panel=document.querySelector('.job-detail-panel');"
    "const pre=document.querySelector('.job-detail-summary__prechat');"
    "const app=document.querySelector('.job-detail-summary__apply');"
    "return JSON.stringify({"
    "selectedJobId:s.selectedJobId||'',"
    "hasPanel:!!panel,"
    "panelText:panel?(panel.textContent||'').replace(/\\s+/g,' ').trim().slice(0,4000):'',"
    "hasPrechat:!!pre,prechatText:pre?(pre.textContent||'').trim():'',"
    "hasApply:!!app,applyText:app?(app.textContent||'').trim():''})})()"
)


def search_url(kw, city="徐州"):
    """生成搜索 URL。城市码未知(None)时省略 jl,站点用默认城市(首页默认徐州站)。"""
    q = urllib.parse.quote(kw or "")
    url = f"https://www.zhaopin.com/jobs?kw={q}"
    code = CITY_CODES.get(city)
    if city not in CITY_CODES:
        raise SystemExit(
            f"✗ 城市「{city}」不在城市码表里(现有: {list(CITY_CODES)})。"
            "智联城市码要逐个实测,先勘测补码再加,不要猜。")
    if code:
        url += f"&jl={code}"
    return url


def detail_url(position_number):
    """独立详情页 URL(勘测实测形态,/jobdetail/<positionNumber>.htm)。"""
    return f"https://www.zhaopin.com/jobdetail/{position_number}.htm"


def parse_state(raw):
    """state 提取结果 → 规范卡片列表。

    raw = bridge.evaluate(STATE_EXTRACT_JS) 的返回(dict)。
    输出字段与 DOM 兜底对齐,缺省空串,调用方不用判 None。
    """
    if not raw or not isinstance(raw, dict) or not raw.get("ok"):
        return []
    out = []
    for p in raw.get("list") or []:
        # ID 字段名不固定(见 STATE_FIELDS 注释):positionNumber → number → jobId
        pn = p.get("positionNumber") or p.get("number") or p.get("jobId") or ""
        url = p.get("positionURL") or p.get("positionUrl") or ""
        if url.startswith("http://"):
            url = "https://" + url[len("http://"):]
        out.append({
            "position_number": pn,
            "title": p.get("name", "").strip(),
            "salary": (p.get("salary60") or p.get("salaryReal") or "").strip(),
            "city": p.get("workCity", "").strip(),
            "district": p.get("cityDistrict", "").strip(),
            "education": p.get("education", "").strip(),
            "experience": p.get("workingExp", "").strip(),
            "publish_time": p.get("publishTime", "").strip(),
            "url": url or (detail_url(pn) if pn else ""),
            "company": p.get("companyName", "").strip(),  # 2026-09-14 实测:state 单项带 companyName
            "tags": [],
            "source": "state",
        })
    return out


def normalize_cards(raw):
    """DOM 兜底提取结果 → 规范卡片列表(与 parse_state 输出同形,缺 position_number)。"""
    if not raw or not isinstance(raw, dict) or not raw.get("ok"):
        return []
    out = []
    for c in raw.get("list") or []:
        title = c.get("title", "").strip()
        # title-row textContent 形如「青松问答机器人评测产品经理 1-1.3万」(标题+薪资连排),
        # 薪资单独有 .job-card__salary,把尾部薪资剥掉,留下的才是岗位名
        salary = c.get("salary", "").strip()
        if salary and title.endswith(salary):
            title = title[: -len(salary)].strip()
        out.append({
            "position_number": "",
            "title": title,
            "salary": salary,
            "city": "",
            "district": c.get("location", "").strip(),
            "education": "",
            "experience": "",
            "publish_time": "",
            "url": "",
            "company": c.get("company", "").strip(),
            "tags": c.get("tags") or [],
            "source": "dom",
        })
    return out


def merge_state_dom(state_cards, dom_cards):
    """state 为主、DOM 同序补缺(公司/标签/标题)。

    勘测实证:positionList 与卡片 DOM 一一对应(20 条/屏同序)。
    2026-09-14 实测 state 单项自带 companyName,DOM 只补 state 缺的,不覆盖。
    长度不一致时只按重叠区间合并,不硬凑 —— 错位的公司名比空公司名更糟。
    """
    for i, card in enumerate(state_cards):
        if i < len(dom_cards):
            dom = dom_cards[i]
            if not card["company"]:
                card["company"] = dom.get("company", "")
            if not card["tags"]:
                card["tags"] = dom.get("tags") or []
            if not card["title"] and dom.get("title"):
                card["title"] = dom["title"]
    return state_cards


def same_job(title_a, title_b):
    """核对两个标题是不是同一个岗位(防详情张冠李戴)。空值保守返回 False。"""
    a, b = (title_a or "").strip().lower(), (title_b or "").strip().lower()
    if not a or not b:
        return False
    return a in b or b in a


def position_numbers_from_html(html):
    """应急通道:整页 HTML 正则取 positionNumber(勘测实证 20 条命中 20 卡)。"""
    seen, out = set(), []
    for m in POSITION_NUMBER_RE.finditer(html or ""):
        if m.group(0) not in seen:
            seen.add(m.group(0))
            out.append(m.group(0))
    return out
