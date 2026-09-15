#!/usr/bin/env python3
"""BOSS 页面数据的解析层 —— 与浏览器无关的纯函数。

## 为什么单独一个模块

因为它们必须能被单元测试,而且是"容易静默出错"的地方:
解析错了不会报错,只会把错数据写进飞书表,事后很难发现。

## ⭐ 薪资是字体反爬(2026-09-11 实测)

BOSS 用自定义字体 `kanzhun-mix` 把**数字**渲染成 Unicode **私有使用区(PUA)**字符。
DOM 里 `textContent` 拿到的是 `0xE031`~`0xE03A`,肉眼看字形才是 `0`~`9`。

实测样本(与截图逐条核对一致):

    "猎头主管"   码位 57401.45.57394.57395.75  → 真实显示 "8-12K"
    "产品运营总监" 码位 57394.57393.45.57394.57398.75 → 真实显示 "10-15K"

由此得出**线性映射**:`码位 - 0xE031 = 数字`

    57393 (0xE031) → 0      57394 (0xE032) → 1      57395 (0xE033) → 2
    57396 (0xE034) → 3      57398 (0xE036) → 5      57401 (0xE039) → 8

非 PUA 字符原样保留:`45`=「-」、`75`=「K」、`183`=「·」、`34218`=「薪」。

**注意**:字体映射可能随 BOSS 改版或按会话轮换。所以解码函数遇到"落在私有区
但超出已知范围"的字符会输出 `?` 并通过 `unknown_pua()` 报出来 —— 宁可标问号,
也不要静默产出一个看着像工资的错数字。

## ⭐ 正文也有兼容字形反爬(2026-09-11 实测)

反爬字体不只用在小字号的薪资上,JD 正文同样中招:
「人工」「应用」在 DOM 里其实是「⼈⼯」「应⽤」(U+2F2F / U+2F64 康熙部首)。
字形靠字体渲染几乎一样,但码位不同 —— 落库后**看着对、搜不到**。
凡要落库的文本统一过 `fold_compat()`;详见本文件 `COMPAT_RANGES` 上方注释。
"""

import unicodedata

# BOSS 薪资字体反爬的 PUA 基准码位:0xE031 对应数字 0
SALARY_PUA_BASE = 0xE031
SALARY_PUA_MAX = 0xE03A          # 0xE031 + 9
PUA_RANGE = (0xE000, 0xF8FF)

# ---------------------------------------------------------------- 兼容字形
#
# ⭐ 2026-09-11 实测:BOSS 的反爬字体不止用在薪资上,**正文也一样**。
# JD 里的「人工」「应用」实际存的是「⼈⼯」「应⽤」——
# U+2F2F KANGXI RADICAL WORK、U+2F64 KANGXI RADICAL USE。
# 字形几乎一模一样(靠字体渲染),但码位完全不同:
#   · 写进飞书/数据库后,肉眼看着对,**搜索和复制都搜不到**
#   · 字符集混用本身也是"这段数据是脚本抓的"的旁证
# 所以凡是要落库的文本,统一过一遍 fold_compat()。
#
# 只折这些"兼容区",**不要**整段上 NFKC:
# 整段 NFKC 会把中文全角标点「,」「:」「( )」压成半角,
# 中文语义没变但排版全乱,读起来像被处理过。
COMPAT_RANGES = (
    (0x2E80, 0x2FFF),   # CJK 部首补充 + 康熙部首
    (0xF900, 0xFAFF),   # CJK 兼容汉字
    (0xFE30, 0xFE4F),   # CJK 兼容形式(直排标点等)
)


def fold_compat(text):
    """把兼容区的"长得像汉字但不是汉字"的字符折回标准汉字。

    >>> fold_compat("熟悉人\\u2f2f智能及应\\u2f64场景")
    '熟悉人工智能及应用场景'
    """
    out = []
    for ch in text or "":
        c = ord(ch)
        if any(lo <= c <= hi for lo, hi in COMPAT_RANGES):
            folded = unicodedata.normalize("NFKC", ch)
            out.append(folded if len(folded) == 1 else ch)
        else:
            out.append(ch)
    return "".join(out)


def compat_chars(text):
    """列出文本里被折过的兼容字符,便于"这次到底改了什么"可核查。"""
    return sorted({ch for ch in (text or "")
                   if any(lo <= ord(ch) <= hi for lo, hi in COMPAT_RANGES)})


def decode_salary(text):
    """把薪资文本里的 PUA 字符解码成数字,其他字符原样保留。

    >>> decode_salary(chr(0xE039) + "-" + chr(0xE032) + chr(0xE033) + "K")
    '8-12K'
    """
    out = []
    for ch in text or "":
        c = ord(ch)
        if SALARY_PUA_BASE <= c <= SALARY_PUA_MAX:
            out.append(str(c - SALARY_PUA_BASE))
        elif PUA_RANGE[0] <= c <= PUA_RANGE[1]:
            out.append("?")                      # 私有区但不在已知范围
        else:
            out.append(ch)
    return "".join(out)


def unknown_pua(text):
    """返回文本里"落在私有区但超出已知映射"的码位列表。

    非空 = 字体映射可能变了,薪资不可信,应停下来人眼核对而不是继续写表。
    """
    bad = []
    for ch in text or "":
        c = ord(ch)
        if PUA_RANGE[0] <= c <= PUA_RANGE[1] and not (SALARY_PUA_BASE <= c <= SALARY_PUA_MAX):
            bad.append(c)
    return bad


# ---------------------------------------------------------------- 列表卡片

CARD_EXTRACT_JS = """(function(){
  var out = [];
  document.querySelectorAll("li.job-card-box").forEach(function(c){
    var t = c.querySelector(".job-name");
    var s = c.querySelector(".job-salary");
    var b = c.querySelector(".boss-name");
    var l = c.querySelector(".company-location");
    var tags = [];
    c.querySelectorAll(".tag-list li").forEach(function(x){
      var v = (x.textContent || "").trim();
      if (v) tags.push(v);
    });
    if (!t) return;
    out.push({
      title: (t.textContent || "").trim(),
      salary_raw: s ? (s.textContent || "").trim() : "",
      company: b ? (b.textContent || "").trim() : "",
      area: l ? (l.textContent || "").trim() : "",
      tags: tags,
      href: t.getAttribute("href") || "",
      ka: (c.querySelector("a.op-btn-chat") || {}).getAttribute
            ? (c.querySelector("a.op-btn-chat").getAttribute("ka") || "") : ""
    });
  });
  return JSON.stringify(out);
})()"""


def job_id_from_href(href):
    """从 /job_detail/<id>.html 取岗位 ID。"""
    if not href:
        return ""
    seg = href.split("?")[0].rstrip("/").split("/")[-1]
    return seg[:-5] if seg.endswith(".html") else seg


def job_id_from_ka(ka):
    """从 ka 属性 `cpc_job_list_chat_<id>` 取岗位 ID。

    实测这个属性只存在于详情面板当前选中岗位的按钮上,**不是逐卡片的** ——
    卡片级 ID 一律走 job_id_from_href。
    """
    if not ka:
        return ""
    marker = "cpc_job_list_chat_"
    return ka[len(marker):] if ka.startswith(marker) else ""


def normalize_cards(raw):
    """把 CARD_EXTRACT_JS 的原始输出整理成干净的结构。

    每个元素新增:
      - `salary`    : 解码后的薪资文本
      - `job_id`    : 岗位 ID
      - `salary_bad`: 薪资里是否有无法解码的私有区字符
    文本字段(岗位/公司/区域/标签)统一过 `fold_compat`,避免兼容字形落库。
    """
    rows = []
    for r in raw or []:
        raw_salary = r.get("salary_raw", "")
        rows.append({
            "title": fold_compat(r.get("title", "")),
            "salary": decode_salary(raw_salary),
            "salary_raw": raw_salary,
            "salary_bad": bool(unknown_pua(raw_salary)),
            "company": fold_compat(r.get("company", "")),
            "area": fold_compat(r.get("area", "")),
            "tags": [fold_compat(t) for t in (r.get("tags") or [])],
            "href": r.get("href", ""),
            "job_id": job_id_from_href(r.get("href", "")),
            "url": "https://www.zhipin.com" + r.get("href", ""),
        })
    return rows


# ---------------------------------------------------------------- 职位详情

DETAIL_EXTRACT_JS = """(function(){
  var box = document.querySelector(".job-detail-box");
  if (!box) return JSON.stringify({ok:false, reason:"no-detail-box"});
  function one(sel){
    var e = box.querySelector(sel);
    return e ? (e.innerText || "").trim() : "";
  }
  var name = box.querySelector(".job-detail-header .job-name");
  var sal  = box.querySelector(".job-detail-header .job-salary");
  var desc = box.querySelector(".job-detail-body p.desc");
  var addr = box.querySelector(".job-address .job-address-desc");
  var active = box.querySelector(".job-boss-info");
  return JSON.stringify({
    ok: true,
    title: name ? (name.innerText || "").trim() : "",
    salary_raw: sal ? (sal.innerText || "").trim() : "",
    jd: desc ? (desc.innerText || "").trim() : "",
    address: addr ? (addr.innerText || "").trim() : "",
    has_map: !!box.querySelector(".job-address .map-box-wrapper"),
    boss_info: active ? (active.innerText || "").replace(/\\s+/g, " ").trim().slice(0, 80) : ""
  });
})()"""


def normalize_detail(raw):
    """整理 DETAIL_EXTRACT_JS 的输出。

    ⚠️ 详情面板里的 JD **也带兼容字形反爬**(「⼯」「⽤」),必须过 fold_compat,
    否则写进飞书表的内容"看着对、搜不到"。
    """
    if not raw or not raw.get("ok"):
        return {"ok": False, "reason": (raw or {}).get("reason", "unknown")}
    raw_salary = raw.get("salary_raw", "")
    return {
        "ok": True,
        "title": fold_compat(raw.get("title", "")),
        "salary": decode_salary(raw_salary),
        "salary_raw": raw_salary,
        "salary_bad": bool(unknown_pua(raw_salary)),
        "jd": fold_compat(raw.get("jd", "")),
        "address": fold_compat(raw.get("address", "")),
        "has_map": bool(raw.get("has_map")),
        "boss_info": fold_compat(raw.get("boss_info", "")),
    }


def jd_excerpt(jd, limit=120):
    """JD 摘要 —— 给飞书表的「职位描述」列一个可读的短版(全文太长扫不动)。"""
    flat = " ".join((jd or "").split())
    return flat[:limit] + ("…" if len(flat) > limit else "")


def same_job(title_a, title_b):
    """宽松比对两个岗位名是否指同一条(用于确认详情面板真的切过去了)。

    只做大小写 + 空白归一,**不做模糊匹配** —— 宁可返回 False 让人工复核,
    也不要"看起来差不多"就当作切换成功,那会让 JD 张冠李戴。
    """
    def k(s):
        return "".join((s or "").split()).lower()
    return bool(k(title_a)) and k(title_a) == k(title_b)


# ---------------------------------------------------------------- 搜索与去重

def search_url(keyword, city_code, page=1):
    """构造职位搜索 URL。

    `city_code` 必须是 boss_cities.json 里的数字编码(如 徐州 = 101190801)。
    """
    from urllib.parse import quote
    url = f"https://www.zhipin.com/web/geek/jobs?query={quote(keyword)}&city={city_code}"
    if page and page > 1:
        url += f"&page={page}"
    return url


def dedup_key(company, title):
    """去重键:公司 + 岗位名。

    以飞书表为唯一总账,同一个 key 已存在就跳过。
    """
    return f"{(company or '').strip()}|{(title or '').strip()}"


def parse_experience(tags):
    """从标签里挑出经验要求(如 5-10年、在校生、应届生)。"""
    for t in tags or []:
        if any(k in t for k in ("年", "应届", "在校", "经验")):
            return t
    return ""


def parse_education(tags):
    """从标签里挑出学历要求(如 大专、本科、硕士)。"""
    for t in tags or []:
        if t in ("初中及以下", "中专/中技", "高中", "大专", "本科", "硕士", "博士", "学历不限"):
            return t
    return ""


if __name__ == "__main__":
    # 自带一个极小的自检,方便单独跑
    s = chr(0xE039) + "-" + chr(0xE032) + chr(0xE033) + "K"
    assert decode_salary(s) == "8-12K", decode_salary(s)
    s2 = chr(0xE032) + chr(0xE031) + "-" + chr(0xE032) + chr(0xE036) + "K"
    assert decode_salary(s2) == "10-15K", decode_salary(s2)
    assert decode_salary("面议") == "面议"
    assert unknown_pua(s) == []
    assert unknown_pua(chr(0xE901)) == [0xE901]
    assert job_id_from_href("/job_detail/73be6e373ae90f4a0nJ43N--E1tV.html") == "73be6e373ae90f4a0nJ43N--E1tV"
    assert job_id_from_ka("cpc_job_list_chat_abc123") == "abc123"
    # 兼容字形归一(2026-09-11 实测的 JD 反爬)
    assert fold_compat("\u2f08\u2f2f\u2f64") == "\u4eba\u5de5\u7528", repr(fold_compat("\u2f08\u2f2f\u2f64"))
    assert fold_compat("熟悉人\u2f2f智能及应\u2f64场景") == "熟悉人工智能及应用场景"
    # 已有端到端实测样本:JD 正文 + 全角标点
    assert fold_compat("具备AI产品实践经验;") == "具备AI产品实践经验;"
    assert fold_compat("正常中文,不受影响") == "正常中文,不受影响"
    # 全角标点**不能**被压成半角(整段 NFKC 的副作用)
    assert fold_compat("测试:全角(括号)") == "测试:全角(括号)"
    assert fold_compat("测试：全角（括号）") == "测试：全角（括号）"
    assert compat_chars("人\u2f2f工") == ["\u2f2f"]
    assert compat_chars("正常中文") == []
    # 详情归一
    d = normalize_detail({"ok": True, "title": "ai产品经理", "salary_raw": "面议",
                          "jd": "熟悉人\u2f2f智能", "address": "徐州贾汪区"})
    assert d["jd"] == "熟悉人工智能", d["jd"]
    assert d["address"] == "徐州贾汪区"
    assert d["salary"] == "面议"
    assert normalize_detail(None)["ok"] is False
    assert normalize_detail({"ok": False, "reason": "no-detail-box"})["reason"] == "no-detail-box"
    # 摘要
    assert jd_excerpt("a" * 200, limit=10) == "a" * 10 + "…"
    assert jd_excerpt("短", limit=10) == "短"
    assert jd_excerpt("第一行\n第二行", limit=50) == "第一行 第二行"
    # 岗位名宽松比对
    assert same_job("AI产品经理", " ai 产品经理 ") is True
    assert same_job("AI产品经理", "AI产品运营") is False
    assert same_job("", "") is False
    print("boss_parse 自检通过")
