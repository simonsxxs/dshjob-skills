#!/usr/bin/env python3
"""lp_parse.py —— 猎聘搜索页解析(2026-09-14,liepin-hunter-v1)

事实唯一来源:references/liepin-survey-2026-09-13.md(2026-09-13 实测 + 两轮补测)。
未勘测的结构不猜;勘测期踩到的坑直接写进对应注释。

核心事实(全部勘测实证):
- 卡片容器 `div.job-card-pc-container`,内层 class 几乎全是构建哈希
  (`_40108RMa4s` 等,前缀 `_40108` 每次部署可能变)。**稳定锚点只有语义片段**:
  job-card-pc-container / job-detail-box / job-card-right-box / recruiter-info-box。
  → 本文件任何 JS 都不许出现哈希 class,字段定位按语义锚点 + 文本序/正则。
- 岗位 ID 最稳取法:卡片根 `data-tlg-ext` 属性是 URL 编码 JSON,解码后含
  jobId / jobKind(实测 "jobId":"79863997","jobKind":"1")。
- 两种详情页 URL,由 jobKind 决定:
  kind=1(猎头职位)→ https://www.liepin.com/a/<jobId>.shtml
  kind=2(企业直招)→ https://www.liepin.com/job/19<jobId>.shtml(⚠️ 拼「19」前缀,
  实测 jobId=84471501 → /job/1984471501.shtml)
  列表 <a> 的 href 已带完整追踪参数,kind 缺失时直接退 href,不猜。
- 搜索 URL:https://www.liepin.com/zhaopin/?key=<编码关键词>&dq=<城市码>
  城市必须是数字码(dq=上海 空结果,dq=020 正常);翻页用 URL 参数
  currentPage(从 0 起,实测 curPage 无效),不点分页器。
- 薪资明码文本,无字体反爬(勿照抄 BOSS 的 decode_salary)。
- 列表卡片无「发布时间」字段,只有招聘者在线时间。

解析策略:JS 侧只取「叶子元素文本段」(叶子 = 无子元素的节点)。
为什么不用整框 textContent:textContent 会把相邻元素文本**无缝粘连**
(<div>A</div><div>B</div> → "AB"),文本序解析被粘死;叶子段天然带边界。
字段分类、标题切分、公司划界全部在 Python 侧做,方便 selftest 钉死。
"""

import json
import re
import urllib.parse

# 城市码对照表:⚠️ 只放实测值。猎聘城市必须数字码,中文城市名直接空结果。
# 已实测:上海=020(2026-09-13 勘测,dq=020 正常出结果,dq=上海 空结果)。
# 待补:徐州(用户意向城市,建设期无浏览器窗口未实测,先不放)。
# 补码法:导航 https://www.liepin.com/zhaopin/?key=<任意词> (不带 dq),
# 在页面城市筛选里选目标城市后读地址栏 URL 的 dq/city 参数(分页器跳转会暴露
# 完整参数形态 city=020&dq=020&...);猎聘码沿用电话区号体系(北京=010 待验证),
# 但每个码都必须实测过一次才许进表,不许只按区号推。
CITY_CODES = {
    "上海": "020",  # 勘测实测
}

# 卡片文本正则(文本序解析,不依赖任何 class)
RE_CITY = re.compile(r"【([^】]+)】")                     # 「【上海-杨浦区】」
RE_SALARY = re.compile(r"(\d+-\d+[kK](?:·\d+薪)?|\d+-\d+万|面议)")
RE_EXP = re.compile(r"(\d+年以上|\d+-\d+年|经验不限|应届生|在校/应届)")
RE_EDU = re.compile(r"(学历不限|博士|硕士|MBA|EMBA|统招本科|本科|大专|高中|中技|中专)")
# 在线时间(「9分钟前在线/2天前在线/当前在线」),招聘者区剥掉它再取人名·身份
RE_ONLINE = re.compile(r"(\d+分钟前在线|\d+小时前在线|\d+天前在线|当前在线|刚刚在线)")
# 公司行业/规模段(「50-99人」「已上市」「A轮」等),用于和公司名划界
RE_INDUSTRY = re.compile(r"^(\d+人以上|\d+-\d+人|少于\d+人|已上市|不需要融资|"
                         r"[A-E]轮|战略融资|天使轮|未融资)$")

_FIELD_RES = (RE_CITY, RE_SALARY, RE_EXP, RE_EDU)

# 卡片提取 JS:只用语义锚点(勘测实证稳定片段),零哈希 class。
# 叶子元素文本段替代整框 textContent,防相邻元素文本粘连(见文件头)。
CARD_EXTRACT_JS = (
    "(()=>{const cards=[...document.querySelectorAll('div.job-card-pc-container')];"
    "const norm=s=>s?(s||'').replace(/\\s+/g,' ').trim():'';"
    "const leaves=el=>el?[...el.querySelectorAll('*')]"
    ".filter(e=>!e.children.length).map(e=>norm(e.textContent)).filter(Boolean):[];"
    "return JSON.stringify({ok:true,count:cards.length,list:cards.map(c=>{"
    "const box=c.querySelector('div[class*=job-detail-box]');"
    "const a=box?box.querySelector('a'):null;"
    "const rec=c.querySelector('div[class*=recruiter-info-box]');"
    "return{"
    "tlg:c.getAttribute('data-tlg-ext')||'',"
    "href:a?a.href:'',"
    "segs:leaves(box),"
    "recSegs:leaves(rec)"
    "}})})})()"
)

# 详情页探针:读「聊一聊」按钮只读信息(greet.py probe 用,不点)。
# div.job-apply-operate a.btn-main 勘测实证;data-params 含 jobId/jobKind/
# recruiterId/imId/imUserType/recruiterName 等 IM 参数。只取键名不取值。
GREET_PROBE_JS = (
    "(()=>{const q=s=>document.querySelector(s);"
    "const btn=q('div.job-apply-operate a.btn-main');"
    "const side=q('section.recruiter-container a.btn-chat');"
    "let keys=[],paramsOk=false;"
    "if(btn){try{const p=JSON.parse((btn.getAttribute('data-params')||'')"
    ".replace(/&quot;/g,'\"'));"
    "keys=Object.keys(p);paramsOk=true}catch(e){}}"
    "return JSON.stringify({"
    "url:location.href,"
    "main_exists:!!btn,"
    "main_text:btn?(btn.textContent||'').trim():'',"
    "main_selector_attr:btn?btn.getAttribute('data-selector')||'':'',"
    "params_ok:paramsOk,params_keys:keys,"
    "side_chat_exists:!!side,"
    "favor_exists:!!q('div.job-apply-operate a.favor-box')"
    "})})()"
)


def search_url(kw, city="上海"):
    """生成搜索 URL。城市必须在 CITY_CODES(只放实测码),表外城市直接拒绝,不许猜码。"""
    if city not in CITY_CODES:
        raise SystemExit(
            f"✗ 城市「{city}」不在城市码表里(现有: {list(CITY_CODES)})。"
            "猎聘城市码要逐个实测(中文名直接空结果),先勘测补码再加,不要猜。"
            "补码法见 lp_parse.py CITY_CODES 注释。")
    q = urllib.parse.quote(kw or "")
    return f"https://www.liepin.com/zhaopin/?key={q}&dq={CITY_CODES[city]}"


def page_url(list_url, page):
    """翻页 URL:URL 参数 currentPage(从 0 起,勘测实证;curPage 无效)。不点分页器。"""
    parts = urllib.parse.urlsplit(list_url)
    qs = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    qs = [(k, v) for k, v in qs if k != "currentPage"]
    qs.append(("currentPage", str(int(page))))
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, parts.path,
         urllib.parse.urlencode(qs), parts.fragment))


def detail_url(job_id, kind):
    """按 jobKind 拼详情 URL(勘测实证两族)。kind 表外直接拒绝,不许猜。"""
    job_id, kind = str(job_id or ""), str(kind or "")
    if kind == "1":
        return f"https://www.liepin.com/a/{job_id}.shtml"
    if kind == "2":
        return f"https://www.liepin.com/job/19{job_id}.shtml"
    raise SystemExit(
        f"✗ jobKind={kind!r} 不在实测两族(1=猎头 /a/, 2=企业 /job/19+id)。"
        "新 kind 要勘测实证后再加,不许猜。")


def resolve_detail_url(card):
    """取样用详情 URL:kind 实测两族 → 按规则拼;否则退卡片 href(已带追踪参数)。"""
    jid, kind = card.get("job_id", ""), card.get("job_kind", "")
    if jid and kind in ("1", "2"):
        return detail_url(jid, kind)
    return card.get("href", "")


def decode_tlg(tlg):
    """data-tlg-ext(URL 编码 JSON)→ dict。解码失败保守返回 {},不抛。"""
    if not tlg:
        return {}
    try:
        return json.loads(urllib.parse.unquote(tlg))
    except (ValueError, TypeError):
        return {}


def _first_field_match(seg):
    """段内第一个字段模式命中(city/salary/exp/edu),无命中返回 None。"""
    hits = [rx.search(seg) for rx in _FIELD_RES]
    hits = [m for m in hits if m]
    return min(hits, key=lambda m: m.start()) if hits else None


def parse_cards(raw):
    """CARD_EXTRACT_JS 结果 → 规范卡片列表(叶子段文本序/正则解析,零 class 依赖)。

    输出字段缺省空串,调用方不用判 None。
    """
    if not raw or not isinstance(raw, dict) or not raw.get("ok"):
        return []
    out = []
    for c in raw.get("list") or []:
        segs = [s for s in (c.get("segs") or []) if s]
        rec_segs = [s for s in (c.get("recSegs") or []) if s]

        tlg = decode_tlg(c.get("tlg"))
        job_id = str(tlg.get("jobId") or "")
        job_kind = str(tlg.get("jobKind") or "")

        # --- 文本序:标题在字段段之前;锚区 = 标题到 城市/薪资/经验/学历 ---
        title, anchor_max = "", -1
        for i, seg in enumerate(segs):
            m = _first_field_match(seg)
            if m:
                anchor_max = max(anchor_max, i)
                if m.start() > 0 and not title:
                    title = seg[:m.start()].strip()   # 标题与字段粘在同一段
            elif not title:
                title = seg.strip()
        anchor_text = " ".join(segs[:anchor_max + 1])
        m_city = RE_CITY.search(anchor_text)
        city_dist = m_city.group(1) if m_city else ""
        city, _, district = city_dist.partition("-")
        m_sal = RE_SALARY.search(anchor_text)
        m_exp = RE_EXP.search(anchor_text)
        m_edu = RE_EDU.search(anchor_text)

        # --- 公司区 = 锚区之后的段:首个非行业/规模段是公司名,其余为标签 ---
        company, tags = "", []
        for seg in segs[anchor_max + 1:]:
            if not company and not RE_INDUSTRY.match(seg):
                company = seg
            else:
                tags.append(seg)

        # --- 招聘者区:剥掉在线时间,剩下「姓名·身份」 ---
        rec_text = " ".join(rec_segs)
        m_on = RE_ONLINE.search(rec_text)
        online = m_on.group(1) if m_on else ""
        recruiter = rec_text.replace(online, " ").strip() if online else rec_text

        out.append({
            "job_id": job_id,
            "job_kind": job_kind,
            "title": title,
            "salary": m_sal.group(1) if m_sal else "",
            "city": city.strip(),
            "district": district.strip(),
            "education": m_edu.group(1) if m_edu else "",
            "experience": m_exp.group(1) if m_exp else "",
            "url": resolve_detail_url({"job_id": job_id, "job_kind": job_kind,
                                       "href": c.get("href", "")}),
            "href": c.get("href", ""),
            "company": company,
            "recruiter": recruiter.strip(" ·"),
            "online": online,
            "tags": tags,
            "source": "dom",
        })
    return out


def same_job(title_a, title_b):
    """核对两个标题是不是同一个岗位(防详情张冠李戴)。空值保守返回 False。"""
    a, b = (title_a or "").strip().lower(), (title_b or "").strip().lower()
    if not a or not b:
        return False
    return a in b or b in a
