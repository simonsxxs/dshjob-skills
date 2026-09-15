#!/usr/bin/env python3
"""selftest.py —— company-miner 断言测试(无框架,全离线)

跑法:python3 scripts/selftest.py
覆盖:config 契约 / 各渠道解析器(内嵌 fixture)/ guard 静默时段数学(含跨午夜
22→6)/ httpget robots 判定(canned robots.txt)与域名白名单 / persona CLI
可达性 / board CLI(隔离总账)。全程环境变量隔离(CM_OFFLINE / JOB_BOARD_DIR
/ COMPANY_MINER_DIR),不出网、不碰真实总账、不写真实状态文件。
"""

import ast
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

# --- 测试隔离:总账/看板渲染/状态文件全指到临时目录;网络关闭 ---
_TMP = tempfile.mkdtemp(prefix="cm-selftest-")
os.environ["JOB_BOARD_DIR"] = _TMP
os.environ["JOB_BOARD_OUT"] = os.path.join(_TMP, "board.html")
os.environ["COMPANY_MINER_DIR"] = os.path.join(_TMP, "state")
os.environ["CM_OFFLINE"] = "1"

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard                       # noqa: E402
import httpget                     # noqa: E402
import persona_bridge              # noqa: E402
import board_store as store        # noqa: E402
import collect                     # noqa: E402
from channels import careers_mail, liepin, tencent, v2ex, weekly, zhaopin  # noqa: E402
import urllib.robotparser          # noqa: E402

SKILL = Path(__file__).resolve().parent.parent
PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"{'✓' if cond else '✗'} {name}" + (f"  → {detail}" if detail and not cond else ""))


print("=== 1. 脚本语法(ast.parse 全量真查) ===")

for p in sorted((SKILL / "scripts").rglob("*.py")):
    try:
        ast.parse(p.read_text(encoding="utf-8"))
        check(f"语法 OK: scripts/{p.relative_to(SKILL / 'scripts')}", True)
    except SyntaxError as e:
        check(f"语法 OK: scripts/{p.relative_to(SKILL / 'scripts')}", False, str(e))

print("=== 2. config 契约(优先 config.example.json,缺则退 config.json) ===")

cfg_path = SKILL / "config.example.json"
if not cfg_path.exists():
    cfg_path = SKILL / "config.json"
check("config(.example).json 存在", cfg_path.exists(), str(cfg_path))
if cfg_path.exists():
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    check("skill = company-miner", cfg.get("skill") == "company-miner", str(cfg.get("skill")))
    check("mode 默认 dry_run", cfg.get("mode") == "dry_run", str(cfg.get("mode")))
    check("storage.mode = board(唯一后端)", (cfg.get("storage") or {}).get("mode") == "board")
    check("board.path 登记且 board.py 存在",
          (SKILL / (cfg.get("board") or {}).get("path", "") / "scripts" / "board.py").exists())
    check("persona.path 登记且 persona.py 存在",
          (SKILL / (cfg.get("persona") or {}).get("path", "") / "scripts" / "persona.py").exists())
    lm = cfg.get("limits") or {}
    need = ["per_host_min_interval_sec", "max_pages_per_channel", "max_items_per_channel",
            "daily_new_jobs", "fetch_timeout_sec", "fetch_retries",
            "quiet_hours_start", "quiet_hours_end"]
    check("limits 必备键齐全", all(k in lm for k in need),
          str([k for k in need if k not in lm]))
    ch = cfg.get("channels") or {}
    check("channels 六渠道齐(tencent/zhaopin/liepin/weekly/v2ex/careers_mail)",
          all(k in ch for k in ("tencent", "zhaopin", "liepin", "weekly", "v2ex", "careers_mail")))
    check("search 三键(words/cities/exclude)", set((cfg.get("search") or {})) >=
          {"words", "cities", "exclude"})
    check("allowed_hosts 非空且含 careers.tencent.com",
          any("careers.tencent.com" in h for h in (cfg.get("allowed_hosts") or [])))
    check("store 生效后端 board/platform=web",
          store.MODE == "board" and store.PLATFORM == "web")

print("=== 3. guard 静默时段数学(含跨午夜 22→6) ===")

q_default = (guard.LIMITS["quiet_hours_start"], guard.LIMITS["quiet_hours_end"])
check("默认静默时段 0→7", q_default == (0, 7), str(q_default))
check("3 点拒绝(默认 0→7)", not guard.check_hours(datetime(2026, 9, 15, 3, 0), (0, 7))[0])
check("0 点拒绝(区间左闭)", not guard.check_hours(datetime(2026, 9, 15, 0, 0), (0, 7))[0])
check("7 点整放行(右开)", guard.check_hours(datetime(2026, 9, 15, 7, 0), (0, 7))[0])
check("13 点放行", guard.check_hours(datetime(2026, 9, 15, 13, 0), (0, 7))[0])
check("22→6:22 点拒绝", not guard.check_hours(datetime(2026, 9, 15, 22, 0), (22, 6))[0])
check("22→6:23 点拒绝(跨午夜)", not guard.check_hours(datetime(2026, 9, 15, 23, 30), (22, 6))[0])
check("22→6:3 点拒绝", not guard.check_hours(datetime(2026, 9, 15, 3, 0), (22, 6))[0])
check("22→6:6 点整放行", guard.check_hours(datetime(2026, 9, 15, 6, 0), (22, 6))[0])
check("22→6:12 点放行", guard.check_hours(datetime(2026, 9, 15, 12, 0), (22, 6))[0])
check("lo==hi 恒放行(空区间)", guard.check_hours(datetime(2026, 9, 15, 3, 0), (5, 5))[0])

print("=== 4. guard 日额度 / 轮间隔(状态文件隔离) ===")

check("load_state 跨天清零(date 不符 → added_today=0)", guard.load_state()["added_today"] == 0)
check("daily_add 计数累加", guard.daily_add(3) == 3 and guard.load_state()["added_today"] == 3)
guard.save_state({"date": time.strftime("%Y-%m-%d"), "added_today": guard.LIMITS["daily_new_jobs"]})
check("当日达上限 → daily_left=0(拒绝落账)", guard.daily_left() == 0)
guard.save_state({"date": "2020-01-01", "added_today": 999})
check("跨天读自动清零", guard.load_state()["added_today"] == 0)
guard.save_state({"date": time.strftime("%Y-%m-%d"), "added_today": 0, "last_round_ts": time.time()})
check("轮间隔:刚跑过一轮 → 拒绝启动", not guard.check_round()[0])
st = guard.load_state()
st["last_round_ts"] = time.time() - guard.LIMITS["round_interval_sec_min"] - 5
guard.save_state(st)
check("轮间隔:超过 min 间隔 → 放行", guard.check_round()[0])

print("=== 5. httpget:白名单 / robots 判定 / offline ===")

http = httpget.Fetcher({"per_host_min_interval_sec": 0}, ["careers.tencent.com", "www.zhaopin.com"])
check("host 白名单:精确命中", http.host_allowed("careers.tencent.com"))
check("host 白名单:子域后缀放行", http.host_allowed("api.careers.tencent.com"))
check("host 白名单:白名单外拒绝", not http.host_allowed("evil.com"))
check("host 白名单:前缀伪造不放行(notcareers≠子域)",
      not http.host_allowed("notcareers.tencent.com"))
check("host 白名单:临时登记域名(careers_mail)生效",
      (http.allow_host("upay.com"), http.host_allowed("upay.com")
       and http.host_allowed("www.upay.com"))[1])
check("CM_OFFLINE=1 时 get() 直接失败不出网",
      not http.get("https://careers.tencent.com/x")["ok"]
      and "offline" in http.get("https://careers.tencent.com/x")["reason"])
check("robots 抓取失败(offline)→ 保守拒绝",
      not http.robots_verdict("https://fresh-host.example.com/a")[0])


def canned_rp(text):
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(text.splitlines())
    return rp


# canned robots 1:禁带参 URL(liepin 实测策略)
http2 = httpget.Fetcher({"per_host_min_interval_sec": 0}, ["www.liepin.com"])
http2._robots["www.liepin.com"] = {"ok": True, "reason": "",
                                   "parser": canned_rp("User-agent: *\nDisallow: /*?*\n")}
check("canned robots:路径式 URL 放行",
      http2.robots_verdict("https://www.liepin.com/career/170203/")[0])
check("canned robots:带参 URL 拒绝",
      not http2.robots_verdict("https://www.liepin.com/zhaopin/?key=x")[0])
# canned robots 2:全禁
http3 = httpget.Fetcher({"per_host_min_interval_sec": 0}, ["a.com"])
http3._robots["a.com"] = {"ok": True, "reason": "", "parser": canned_rp("User-agent: *\nDisallow: /\n")}
check("canned robots:Disallow: / 全拒", not http3.robots_verdict("https://a.com/any")[0])
# canned robots 3:404 → parser None → 全允许
http4 = httpget.Fetcher({"per_host_min_interval_sec": 0}, ["b.com"])
http4._robots["b.com"] = {"ok": True, "reason": "", "parser": None}
check("canned robots:404 视为全允许(api.github.com 形态)",
      http4.robots_verdict("https://b.com/api?x=1")[0])
http5 = httpget.Fetcher({"per_host_min_interval_sec": 0}, ["b.com"])
http5.offline = False            # 白名单拒绝先于出网,此分支本就不触网
_r_evil = http5.get("https://evil.com/x")
check("get():白名单外 URL 拒绝且不出网",
      not _r_evil["ok"] and "白名单" in _r_evil["reason"], str(_r_evil))
check("merge_limits:缺项用默认值补齐",
      httpget.merge_limits({}) == httpget.DEFAULT_LIMITS
      and httpget.merge_limits({"fetch_timeout_sec": "9"})["fetch_timeout_sec"] == 9)
check("looks_like_captcha 识别 EdgeOne 验证页",
      httpget.looks_like_captcha("<html><title>Security Verification</title></html>")
      and not httpget.looks_like_captcha("<html><title>职位列表</title></html>"))

print("=== 6. 渠道解析器(fixture) ===")

# --- tencent(实测键名) ---
TENCENT_JSON = json.dumps({"Code": 200, "Data": {"Count": 2, "Posts": [
    {"PostId": "1", "RecruitPostName": "AI游戏创新产品-大模型产品", "LocationName": "深圳",
     "BGName": "PCG", "ProductName": "C项目中心公共", "CategoryName": "产品",
     "Responsibility": "负责LLM大语言模型在游戏场景的训练目标制定,协同算法团队推动落地,"
                       "设计AI bot人设并持续优化交互体验。",
     "PostURL": "http://careers.tencent.com/jobdesc.html?postId=1", "RequireWorkYearsName": "3年以上"},
    {"PostId": "2", "RecruitPostName": "后端开发", "LocationName": "徐州", "BGName": "",
     "Responsibility": "x" * 40, "PostURL": "https://careers.tencent.com/jobdesc.html?postId=2"}]}},
    ensure_ascii=False)
posts = tencent.parse_posts(TENCENT_JSON)
check("tencent:解出 2 条", len(posts) == 2, len(posts))
tj = tencent._to_job(posts[0])
check("tencent:字段齐(岗位/公司带BG/城市/JD链接升https)",
      tj["岗位"] == "AI游戏创新产品-大模型产品" and tj["公司"] == "腾讯-PCG"
      and tj["城市"] == "深圳" and tj["JD链接"].startswith("https://")
      and len(tj["职位描述"]) >= 30, str(tj))
check("tencent:无 BG 时公司=腾讯", tencent._to_job(posts[1])["公司"] == "腾讯")
check("tencent:非 JSON/空结构容错",
      tencent.parse_posts("not json") == [] and tencent.parse_posts("{}") == [])

# --- zhaopin(__INITIAL_STATE__,2026-09-15 实测:positionList 直接数组) ---
ZHAOPIN_STATE_HTML = (
    '<html><body><script>\nwindow.__INITIAL_STATE__ = {"positionList":['
    '{"number":"CC1","name":"AI产品经理","salary60":"7-9千","workCity":"徐州",'
    '"cityDistrict":"云龙区","companyName":"某科技公司",'
    '"positionURL":"http://www.zhaopin.com/jobdetail/CC1.htm"}]};\n</script></body></html>')
zj = zhaopin.parse(ZHAOPIN_STATE_HTML)
check("zhaopin:state(positionList 直接数组,实测形态)解出 1 条", len(zj) == 1, len(zj))
check("zhaopin:字段齐(薪资60/城市·区/公司/URL升https)",
      zj and zj[0]["岗位"] == "AI产品经理" and zj[0]["公司"] == "某科技公司"
      and zj[0]["薪资"] == "7-9千" and zj[0]["城市"] == "徐州·云龙区"
      and zj[0]["JD链接"].startswith("https://"), str(zj))
ZHAOPIN_STATE_WRAPPED = (
    '<script>window.__INITIAL_STATE__ = {"positionList":{"ok":true,"list":['
    '{"name":"产品运营","workCity":"苏州","companyName":"B公司",'
    '"positionURL":"https://www.zhaopin.com/jobdetail/CC9.htm"}]}};</script>')
check("zhaopin:旧 {ok,count,list} 包装形态兼容",
      len(zhaopin.parse(ZHAOPIN_STATE_WRAPPED)) == 1)
ZHAOPIN_DOM_HTML = (
    '<div><div class="job-card">'
    '<a href="/jobdetail/CC2.htm"></a>'
    '<div class="job-card__title-row">产品运营</div>'
    '<div class="job-card__company">某网络公司</div>'
    '<span class="job-card__salary">6-8千</span>'
    '<span class="job-card__city">苏州·工业园区</span>'
    '</div></div>')
zd = zhaopin.parse_cards(ZHAOPIN_DOM_HTML)
check("zhaopin:DOM 兜底解出卡片(相对链接补全域名)",
      len(zd) == 1 and zd[0]["岗位"] == "产品运营" and zd[0]["公司"] == "某网络公司"
      and zd[0]["城市"] == "苏州·工业园区"
      and zd[0]["JD链接"] == "https://www.zhaopin.com/jobdetail/CC2.htm", str(zd))
check("zhaopin:无 state 无卡片 → 空",
      zhaopin.parse("<html><body>empty</body></html>") == [])
check("zhaopin:路径式搜索 URL 绝无查询参数",
      all("?" not in zhaopin.sou_url(w, p) for w in ("产品", "AI") for p in (1, 2, 3)))

# --- liepin(2026-09-15 实测卡片结构) ---
LIEPIN_HTML = """
<div class="left-list-box"><ul><li>
<div class="job-list-item" >
 <div data-info="" class="job-card-pc-container"><div class="job-card-left-box">
  <div class="job-detail-box">
   <a data-nick="job-detail-job-info" target="_blank"
      href="https://www.liepin.com/job/1985601353.shtml" data-jobId="85601353">
    <div class="job-detail-header-box">
     <div class="job-title-box">
      <div title="建筑资料员(双休)" class="ellipsis-1">建筑资料员(双休)</div>
      <div class="job-dq-box"><span class="dq-bracket">【</span><span class="ellipsis-1">九原区</span><span class="dq-bracket">】</span></div>
     </div>
     <span class="job-salary">4-5k</span>
    </div>
    <div class="job-labels-box"><span class="labels-tag">3-5年</span><span class="labels-tag" >大专</span></div>
   </a>
   <a href="https://www.liepin.com/company/21291979/" target="_blank">
    <div data-nick="job-detail-company-info" class="job-detail-company-box">
     <div class="job-company-info-box">
      <span class="company-name ellipsis-1">包头市品富房地产开发有限公司</span>
      <div class="company-tags-box ellipsis-1"><span>房地产开发经营</span><span>1-49人</span></div>
     </div></div></a>
  </div></div></div>
</li></ul></div>
"""
lc = liepin.parse_cards(LIEPIN_HTML)
check("liepin:解出 1 张卡", len(lc) == 1, len(lc))
check("liepin:字段齐(title属性/区名剥括号/薪资/公司/JD链接)",
      lc and lc[0]["岗位"] == "建筑资料员(双休)" and lc[0]["城市"] == "九原区"
      and lc[0]["薪资"] == "4-5k" and lc[0]["公司"] == "包头市品富房地产开发有限公司"
      and lc[0]["JD链接"] == "https://www.liepin.com/job/1985601353.shtml", str(lc))
anchors = liepin.career_anchors(
    '<a href="https://www.liepin.com/career/170203/">建筑资料员招聘</a>'
    '<a href="https://www.liepin.com/career/280169/">中医科医生招聘</a>')
check("liepin:壳页锚点提取(去重/保序)", len(anchors) == 2
      and anchors[0] == ("https://www.liepin.com/career/170203/", "建筑资料员招聘"), str(anchors))
check("liepin:词面互含匹配(词↔锚文本)",
      liepin.word_match("产品经理招聘", ["AI产品经理"])
      and liepin.word_match("AI产品经理招聘", ["产品经理"])
      and not liepin.word_match("中医科医生招聘", ["产品经理"]))

# --- weekly(评论 JSON) ---
WEEKLY_COMMENTS = [
    {"html_url": "https://github.com/ruanyf/weekly/issues/11434#issuecomment-111",
     "body": "# 【鹰角网络】【上海】 多个社招岗位开放中\n产品/前端/后端热招,"
             "内推链接:https://app.mokahr.com/apply\n联系 career@upay.com"},
    {"html_url": "https://github.com/ruanyf/weekly/issues/11434#issuecomment-222",
     "body": "UPay 招聘产品经理 15-25k\n工作地点:迪拜\n联系 career@upay.com"},
    {"html_url": "https://github.com/ruanyf/weekly/issues/11434#issuecomment-333",
     "body": "【某餐饮公司】【杭州】 招服务员"},
]
wj = weekly.parse_comments(WEEKLY_COMMENTS, ["产品经理"], ["上海"], 10)
check("weekly:词/城市过滤后 2 条(服务员丢弃)", len(wj) == 2, len(wj))
check("weekly:公司取【】首组、城市取【】城市组、邮箱提取",
      wj and wj[0]["公司"] == "鹰角网络" and wj[0]["城市"] == "上海"
      and "career@upay.com" in wj[0]["联系方式"], str(wj))
check("weekly:无【】时公司退评论锚点(查重稳定键)",
      wj[1]["公司"] == "weekly评论#222", str(wj[1]))
check("weekly:limit 截断", len(weekly.parse_comments(WEEKLY_COMMENTS, [], ["上海", "杭州", "迪拜"], 1)) == 1)


class _StubHttp:
    """离线桩:按序返回 canned 响应(测 weekly 定位逻辑,不出网)。"""

    def __init__(self, responses):
        self._rs, self.calls = list(responses), []

    def get(self, url):
        self.calls.append(url)
        return self._rs.pop(0)


_issue = {"number": 11434, "title": "谁在招人?(2026年9月)", "html_url":
          "https://github.com/ruanyf/weekly/issues/11434"}
# search 命中路径(search 结果里混有 PR,须按 in:title + /issues/ 过滤)
_h1 = _StubHttp([
    {"ok": True, "text": json.dumps({"items": [
        {"number": 999, "title": "谁在招人?(2026年8月)", "html_url": "https://github.com/ruanyf/weekly/pull/999"},
        _issue]})},
])
check("weekly:search 定位月度 issue(过滤 PR,取 issue 形态)",
      weekly._locate_issue(_h1) == _issue and "search/issues" in _h1.calls[0])
# search 失败 → 列表翻页兜底(第 2 页命中)
_h2 = _StubHttp([
    {"ok": False, "reason": "HTTP 403", "text": ""},
    {"ok": True, "text": json.dumps([{"number": 1, "title": "【开源自荐】x"}])},
    {"ok": True, "text": json.dumps([_issue])},
])
check("weekly:search 限流 → issues 列表翻页兜底命中",
      weekly._locate_issue(_h2) == _issue and len(_h2.calls) == 3)

# --- v2ex(Atom feed) ---
V2EX_XML = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>酷工作</title>
<entry><title>[北京] 某AI公司招产品经理</title>
<link rel="alternate" type="text/html" href="https://www.v2ex.com/t/123456#reply0"/>
<content type="html">岗位职责:负责AI产品规划与落地。薪资15-30k。邮箱 hr@demo.com</content></entry>
<entry><title>游戏项目远程岗位</title>
<link rel="alternate" type="text/html" href="https://www.v2ex.com/t/123457"/>
<content type="html">远程 Unity 工程师,联系 zygs2151@gmail.com</content></entry>
<entry><title>[上海] 机械工程师</title>
<link rel="alternate" type="text/html" href="https://www.v2ex.com/t/123458"/>
<content type="html">传统机械设计岗位</content></entry>
</feed>"""
vj = v2ex.parse_feed(V2EX_XML, ["产品经理"], ["北京", "徐州"], 10)
check("v2ex:词/城市/远程过滤后 2 条(上海机械丢弃)", len(vj) == 2, len(vj))
check("v2ex:字段齐(城市剥[]前缀/公司=话题锚点/薪资速猜/邮箱)",
      vj and vj[0]["城市"] == "北京" and vj[0]["岗位"] == "某AI公司招产品经理"
      and vj[0]["公司"] == "v2ex#123456" and "15-30k" in vj[0]["薪资"]
      and vj[0]["联系方式"] == ["hr@demo.com"], str(vj))
check("v2ex:远程帖城市=远程", vj[1]["城市"] == "远程")
check("v2ex:坏 XML 容错", v2ex.parse_feed("not xml", ["x"], [], 5) == [])

# --- careers_mail(邮箱补全) ---
cm_job = {"JD链接": "https://github.com/ruanyf/weekly/issues/11434#issuecomment-111",
          "职位描述": "官网 https://www.upay.com/careers 与 https://app.mokahr.com/apply"}
check("careers_mail:来源域名提取(平台/ATS 域名排除,仅留公司域名)",
      careers_mail.domains_from_source(cm_job) == ["upay.com"],
      str(careers_mail.domains_from_source(cm_job)))
check("careers_mail:招聘词形邮箱+mailto 提取、普通邮箱不收",
      sorted(careers_mail.extract_career_mails(
          "<a href='mailto:jobs@demo.com'>x</a> hr@demo.com.cn zhang@demo.com", 3))
      == sorted(["jobs@demo.com", "hr@demo.com.cn"]),
      str(careers_mail.extract_career_mails(
          "<a href='mailto:jobs@demo.com'>x</a> hr@demo.com.cn zhang@demo.com", 3)))
check("careers_mail:fetch 契约兼容(非采集渠道,返回空)",
      careers_mail.fetch({}, http, [], [], 5) == [])

print("=== 7. collect 辅助函数 ===")

_ded = collect.dedupe_jobs([
    {"公司": "腾讯", "岗位": "AI产品经理", "渠道名": "tencent"},
    {"公司": " 腾讯 ", "岗位": "ai产品经理", "渠道名": "tencent"},
    {"公司": "", "岗位": "x", "渠道名": "v2ex"},
    {"公司": "A", "岗位": "", "渠道名": "v2ex"},
    {"公司": "B", "岗位": "产品经理", "渠道名": "liepin"}])
check("dedupe_jobs:公司+岗位去重(大小写/空白不敏感,空公司/空岗位丢弃)",
      len(_ded) == 2 and _ded[0] == {"公司": "腾讯", "岗位": "AI产品经理", "渠道名": "tencent"}
      and _ded[1]["公司"] == "B", str(_ded))
f_short = collect.board_fields({"岗位": "产品经理", "公司": "A", "职位描述": "太短的JD",
                                "联系方式": []}, "词A", "r")
f_long = collect.board_fields({"岗位": "产品经理", "公司": "A",
                               "职位描述": "这是一段超过三十个字符的职位描述文本,"
                                           "用于验证长JD会被带上。" * 2,
                               "联系方式": ["hr@a.com"]}, "词A", "r")
check("board_fields:短 JD(<30)不带职位描述键(board 硬规则)", "职位描述" not in f_short)
check("board_fields:长 JD 带职位描述键", len(f_long.get("职位描述", "")) >= 30)
check("board_fields:发送状态只落「未发送(干跑)」",
      f_short["发送状态"] == "未发送(干跑)" and f_long["发送状态"] == "未发送(干跑)")
check("board_fields:联系方式只在创建时写备注一次",
      f_long.get("备注") == "联系方式: hr@a.com" and "备注" not in f_short)
check("board_fields:白名单外键一个不产生",
      set(f_long) <= set(store.JOB_FIELDS) | {"备注"})

print("=== 8. persona CLI 可达性(只读) ===")

summ = persona_bridge.summary()
check("persona summary 可达且 JSON 可解析(含 expect 键)", isinstance(summ, dict)
      and "expect" in summ, str(type(summ)))
check("persona keywords 可达(返回列表)", isinstance(persona_bridge.keywords(), list))
v, r = persona_bridge.match_eval("AI产品经理", "7-9千", "负责大模型产品规划" * 5, "某公司")
check("match-eval 返回合法三元判定", v in ("pass", "edge", "exclude"), f"{v}/{r}")
cp = persona_bridge.contact_policy()
check("contact-policy 可达(含 granted/require_match/confirmed)",
      isinstance(cp, dict) and {"granted", "require_match", "confirmed"} <= set(cp))

print("=== 9. board CLI(隔离总账,写后回读) ===")

check("list_jobs 隔离目录初始为空", store.list_jobs() == [])
rid, created = store.add_job({"岗位": "AI产品经理", "公司": "某科技公司", "薪资": "1-1.3万",
                              "城市": "徐州", "发送状态": "未发送(干跑)",
                              "职位描述": "这是一段超过三十个字符的职位描述,验证回读。" * 2})
check("add_job 入账(platform=web)", created and rid.startswith("jb_"), rid)
rec = [j for j in store.list_jobs() if j["_rid"] == rid]
check("写后回读:platform=web/stage=discovered/发送状态=未发送(干跑)",
      rec and rec[0]["platform"] == "web" and rec[0]["stage"] == "discovered"
      and rec[0]["发送状态"] == "未发送(干跑)", str(rec[:1]))
rid2, created2 = store.add_job({"岗位": "AI产品经理", "公司": "某科技公司"})
check("重复岗位不重复入账(查重键=platform+公司+岗位)", not created2 and rid2 == rid, rid2)
try:
    store.add_job({"岗位": "短JD岗", "公司": "B", "职位描述": "太短"})
    check("短 JD(<30)经白名单直接被拒", False)
except SystemExit:
    check("短 JD(<30)经白名单直接被拒(board 硬规则前置)", True)
try:
    store.add_job({"岗位": "x", "公司": "D", "发送状态": "随便"})
    check("非法发送状态被拒", False)
except SystemExit:
    check("非法发送状态被拒(只能用 JOBS_STATUSES)", True)
rid_m, _ = store.add_job({"岗位": "备注岗", "公司": "E公司", "备注": "联系方式: hr@e.com"})
check("备注=人工列:创建时写一次", [j for j in store.list_jobs() if j["_rid"] == rid_m][0]["备注"]
      == "联系方式: hr@e.com")
store.add_job({"岗位": "备注岗", "公司": "E公司", "备注": "later"})
check("备注永不覆盖(重复入账时原值保留)",
      [j for j in store.list_jobs() if j["_rid"] == rid_m][0]["备注"] == "联系方式: hr@e.com")
check("find_job 按公司+岗位定位", store.find_job("某科技公司", "AI产品经理") == rid)

print()
print(f"通过 {len(PASS)} / {len(PASS) + len(FAIL)}")
if FAIL:
    print("失败项:")
    for n in FAIL:
        print(f"  ✗ {n}")
    sys.exit(1)
print("全绿 ✓")
