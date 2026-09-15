#!/usr/bin/env python3
"""yp_parse.py —— 鱼泡搜索页解析(2026-09-14,yupao-hunter-v1)

事实唯一来源:references/yupao-survey-2026-09-13.md(2026-09-13 实测)
+ 2026-09-14 供给/稳定性实测(看板数据/多平台步骤登记.md 鱼泡章)。

🔴 本文件的核心约束:零 class 依赖。
2026-09-14 实测:鱼泡混淆 class 和岗位 URL 形态**一天就全换**
(09-13 勘测的卡片 class 09-14 已全失效;旧 URL /zhaogong/{id}.html
一天即失效,新形态 /zhaogong/{id}/{26位token}.html)。
所以本文件**禁止出现任何混淆 class 字面量**,selftest 有断言钉死。
解析只认结构 + 文本:
- 岗位卡 = 含「元/月」或「元/日」(兼容「元/天」)的叶子节点向上找 <a>
- 岗位 ID = href 正则 /zhaogong/(\\d+)/ (新旧 URL 形态通吃)
- 卡片整卡 target=_blank(勘测实证)→ 自动化取 href 后 nav --same-tab,不点卡

列表事实(勘测实证):
- 搜索 URL = /topic/{城市码}c0/?keywords=<编码>;城市码 a229=徐州(唯一实测)
- 每页固定 23 卡,无翻页控件、无无限滚动 → 不需要 scroll-load
- 0 结果时页面显示「没有找到相关职位」(正常空态,不是 404,不是风控)
- 薪资两形态:「7000-11000元/月」(月结)/「360-400元/天」(日结),解析兼容
"""

import json
import re
import urllib.parse

# 城市码对照表:值 = /topic/{码}c0/ 里的码。
# ⚠️ 只放实测城市。a229=徐州(2026-09-13 勘测 + 2026-09-14 供给实测)。
# 新城市必须逐个实测补码(取法:该城市站搜索一次,看 URL /topic/ 段的码),不要猜。
CITY_CODES = {
    "徐州": "a229",
    # 表外城市待补:补码法 = 人工在该城市站搜索一次,读 URL /topic/{码}c0/ 段的码
}

# 岗位 ID:href 正则,兼容新旧两种 URL 形态
#   旧:/zhaogong/465684165.html(2026-09-13 勘测,09-14 已失效)
#   新:/zhaogong/465684165/{26位token}.html(2026-09-14 实测)
JOB_ID_RE = re.compile(r"/zhaogong/(\d+)")

# 薪资定位文本(零 class 解析的锚点):月结/日结两种形态都认
SALARY_ANCHOR_RE = re.compile(r"元/(月|日|天)")

# 数值薪资解析:「7000-11000元/月」「360-400元/天」「面议」
_SALARY_NUM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*[-~]\s*(\d+(?:\.\d+)?)\s*元/(月|日|天)")

# ---------------------------------------------------------------------------
# 卡片提取 JS(零 class:只认标签、文本、href;selftest 断言本文件无 class 字面量)
# ---------------------------------------------------------------------------
# 思路:
#   1. 全页找「叶子节点」(无子元素)中文本含 元/月|元/日|元/天 的 —— 那是薪资节点
#   2. 从薪资节点 closest('a') 向上找到卡片锚点(整卡即一个 <a>,勘测实证)
#   3. 锚点去重,href 必须命中 /zhaogong/{数字}(过滤底部 SEO 相关搜索链接)
#   4. 卡内取全部叶子文本(按文档序),h3 作职位名(卡片结构里职位名是 h3,
#      这是标签级特征不是 class 特征),文本数组留给 Python 端按序拆字段
CARD_EXTRACT_JS = (
    "(()=>{const re=/元\\/(月|日|天)/;"
    "const seen=new Set();const cards=[];"
    "const leaves=[...document.querySelectorAll('body *')]"
    ".filter(e=>e.children.length===0&&re.test(e.textContent||''));"
    "for(const leaf of leaves){"
    "const a=leaf.closest('a');"
    "if(!a||seen.has(a))continue;"
    "seen.add(a);"
    "const href=a.getAttribute('href')||'';"
    "if(!/\\/zhaogong\\/\\d+/.test(href))continue;"
    "const texts=[...a.querySelectorAll('*')]"
    ".filter(e=>e.children.length===0)"
    ".map(e=>(e.textContent||'').replace(/\\s+/g,' ').trim()).filter(Boolean);"
    "const h=a.querySelector('h3');"
    "let root=a,qi=null;"
    "for(let i=0;i<6&&root;i++){"
    "qi=root.querySelector?root.querySelector('a[href^=\"/qiye/\"]'):null;"
    "if(qi)break;root=root.parentElement;}"
    "const company=qi?(qi.textContent||'').replace(/\\s+/g,' ').trim():'';"
    "let district='';"
    "if(qi&&root){"
    "const rl=[...root.querySelectorAll('*')]"
    ".filter(e=>e.children.length===0)"
    ".map(e=>(e.textContent||'').replace(/\\s+/g,' ').trim()).filter(Boolean);"
    "const ci=rl.indexOf(company);"
    "if(ci>=0&&ci+1<rl.length)district=rl[ci+1];}"
    "cards.push({href:href,"
    "title:h?(h.textContent||'').replace(/\\s+/g,' ').trim():'',"
    "salary:(leaf.textContent||'').replace(/\\s+/g,' ').trim(),"
    "company:company,district:district,"
    "target:a.getAttribute('target')||'',"
    "texts:texts.slice(0,20)});}"
    "return JSON.stringify({ok:true,count:cards.length,list:cards})})()"
)

# 详情页 JD 文本:整页正文(剥 script/style)。更细的 JD 子选择器未勘测,不猜。
DETAIL_TEXT_JS = (
    "(()=>{const c=document.body.cloneNode(true);"
    "c.querySelectorAll('script,style,noscript').forEach(e=>e.remove());"
    "return (c.textContent||'').replace(/\\s+/g,' ').trim().slice(0,6000)})()"
)

# 0 结果空态文案(勘测实证):正常空态,不是 404,不是风控
EMPTY_RESULT_MARK = "没有找到相关职位"

# 仅推广卡探测(2026-09-15 实测):「产品运营」搜索列表整页只有一张「品牌
# 推荐官」推广卡 —— DIV 结构(ant-spin-container 渲染),无 <a>/zhaogong/{id}
# 锚点,不可导航、按红线不采集;薪资也远低于底线。这种「有薪资叶子但 0 锚点
# 卡 + 列表已到底」是良性空态,不应误报改版/风控停轮。
PROMO_ONLY_JS = (
    "(()=>{const re=/元\\/(月|日|天)/;"
    "const leaves=[...document.querySelectorAll('body *')]"
    ".filter(e=>e.children.length===0&&re.test(e.textContent||''));"
    "const anchored=leaves.filter(l=>{const a=l.closest('a');"
    "return a&&/\\/zhaogong\\/\\d+/.test(a.getAttribute('href')||'');}).length;"
    "const noMore=(document.body.innerText||'').includes('暂无更多数据');"
    "return JSON.stringify({salaryLeaves:leaves.length,"
    "anchored:anchored,noMore:noMore})})()"
)


def promo_only(raw):
    """PROMO_ONLY_JS 结果归一:仅推广位(有薪资叶子、0 锚点卡、列表到底)→ True。

    raw = bridge.evaluate(PROMO_ONLY_JS) 的返回(dict 或 JSON 字符串)。
    解析不了/字段不符 → False(保守走 fail 截图路径,宁停勿冲)。
    """
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return False
    if not isinstance(raw, dict):
        return False
    return (int(raw.get("salaryLeaves") or 0) > 0
            and int(raw.get("anchored") or 0) == 0
            and bool(raw.get("noMore")))


def link_probe_js(href):
    """生成探链接存在性的 JS(404 陷阱防线第一步,导航前 eval)。

    鱼泡 404 页 1~3 秒自动跳首页(勘测实证),对失效链接导航 = 白烧导航预算
    还多送一次首页加载。nav 详情页前先 eval 本 JS,确认列表页里这个 href
    的锚点还在(岗位可能刚被下架,锚点已消失)。
    """
    return (
        "(()=>{const a=document.querySelector('a[href=%s]');"
        "return JSON.stringify({exists:!!a,href:%s})})()"
        % (json.dumps(href), json.dumps(href))
    )


def search_url(kw, city="徐州"):
    """生成搜索 URL:/topic/{城市码}c0/?keywords=<编码>。表外城市直接拒绝,不猜码。"""
    if city not in CITY_CODES:
        raise SystemExit(
            f"✗ 城市「{city}」不在城市码表里(现有: {list(CITY_CODES)})。"
            "鱼泡城市码要逐个实测(该城市站搜索一次,读 URL /topic/ 段的码),"
            "先补码再加,不要猜。")
    q = urllib.parse.quote(kw or "")
    return f"https://www.yupao.com/topic/{CITY_CODES[city]}c0/?keywords={q}"


def job_id_from_href(href):
    """从卡片 href 取岗位 ID。新旧 URL 形态通吃,取不到返回空串。"""
    m = JOB_ID_RE.search(href or "")
    return m.group(1) if m else ""


def abs_url(href):
    """卡片 href 可能是相对路径(/zhaogong/...),补全成绝对 URL。"""
    href = (href or "").strip()
    if href.startswith("http"):
        return href
    if href.startswith("/"):
        return "https://www.yupao.com" + href
    return href


def parse_salary(text):
    """薪资文本 → 结构化。兼容月结/日结两形态;「面议」等非数值如实保留。

    返回 {"raw": 原文, "period": "monthly"|"daily"|"", "min": 数|None, "max": 数|None}
    """
    raw = (text or "").strip()
    m = _SALARY_NUM_RE.search(raw)
    if not m:
        return {"raw": raw, "period": "", "min": None, "max": None}
    period = "monthly" if m.group(3) == "月" else "daily"
    return {"raw": raw, "period": period,
            "min": float(m.group(1)), "max": float(m.group(2))}


def normalize_cards(raw):
    """CARD_EXTRACT_JS 提取结果 → 规范卡片列表。

    raw = bridge.evaluate(CARD_EXTRACT_JS) 的返回(dict)。
    公司名以「/qiye/ 企业链接」为准(JS 端从岗位锚点向上找含 /qiye/ 链接的
    最近祖先,取该链接文本;2026-09-14 实测公司名不在岗位锚点内,薪资后
    第 1 个文本是职称不是公司——此前启发式把 8 张卡全写成 公司=猎头顾问,
    触发查重键塌陷,已修);地区 = 公司链接后一个叶子文本;
    texts 结构序拆解仅作兜底。
    ⚠️ 这是结构序启发式,不是 class 定位;字段宁缺毋滥,公司/地区取不到就空,
       详情核对(same_job)才是防脏数据的最后一道闸。
    """
    if not raw or not isinstance(raw, dict) or not raw.get("ok"):
        return []
    out = []
    for c in raw.get("list") or []:
        href = c.get("href", "")
        jid = job_id_from_href(href)
        if not jid:
            continue   # 没有岗位 ID 的锚点不是岗位卡(SEO 链接等),跳过
        texts = c.get("texts") or []
        salary = (c.get("salary") or "").strip()
        title = (c.get("title") or "").strip()
        if not title and texts:
            title = texts[0]   # h3 缺失时退第一个叶子文本
        company = (c.get("company") or "").strip()
        district = (c.get("district") or "").strip()
        if not company and salary in texts:
            si = texts.index(salary)
            if si + 1 < len(texts):
                company = texts[si + 1]          # 兜底:薪资后第 1 个(结构序)
        if not district and len(texts) >= 2 and texts[-1] != salary:
            district = texts[-1]                 # 兜底:卡末(如「铜山区」)
        sal = parse_salary(salary)
        out.append({
            "job_id": jid,
            "title": title,
            "salary": sal["raw"],
            "salary_period": sal["period"],
            "company": company,
            "district": district,
            "url": abs_url(href),
            "href": href,
            "target_blank": c.get("target") == "_blank",
            "source": "dom-structure",
        })
    return out


def same_job(title_a, title_b):
    """核对详情页文本与卡片标题是不是同一个岗位(防张冠李戴)。

    title_b 传详情页整页文本也可以(包含判断)。空值保守返回 False。
    """
    a, b = (title_a or "").strip().lower(), (title_b or "").strip().lower()
    if not a or not b:
        return False
    return a in b or b in a


def detail_landed(cur_url, job_id):
    """404 陷阱防线第二步(导航后):确认没有掉进 404 自动跳首页的坑。

    鱼泡 404 页 1~3s 自动跳首页(勘测实证)。落地判定:
    当前 URL 必须仍含该岗位 ID;跳成首页/其他页 = 掉坑,本条不取 JD。
    """
    cur = cur_url or ""
    if job_id and job_id in cur:
        return True, "ok"
    if cur.rstrip("/") in ("https://www.yupao.com", "http://www.yupao.com"):
        return False, "疑似 404 陷阱:已被弹回首页(失效岗位/链接),本条跳过"
    return False, f"详情页落地异常:当前 URL 不含岗位 ID {job_id}: {cur}"
