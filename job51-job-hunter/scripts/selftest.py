#!/usr/bin/env python3
"""selftest.py —— job51-job-hunter 断言测试(无框架)

跑法:python3 scripts/selftest.py
覆盖(spec「共性契约」):默认 dry_run / storage=board / persona 路径 /
熔断词表 / 解析器(fixture sensorsdata)/ 阶段机经 board api / 锁接入 /
节奏闸门 / apply 真发白名单断言 + 列表页锚定断言 + mode 联锁负向实测 + 多关键词轮换。
全程环境变量隔离(JOB_BOARD_DIR 等),不碰真实总账,不需要浏览器。
"""

import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

# --- 测试隔离:总账与看板渲染产物都指到临时目录,必须在 import store 前设好 ---
_TMP = tempfile.mkdtemp(prefix="job51-selftest-")
os.environ["JOB_BOARD_DIR"] = _TMP
os.environ["JOB_BOARD_OUT"] = os.path.join(_TMP, "board.html")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard  # noqa: E402
import store  # noqa: E402
import wj_parse as wp  # noqa: E402

SKILL = Path(__file__).resolve().parent.parent

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"{'✓' if cond else '✗'} {name}" + (f"  → {detail}" if detail and not cond else ""))


print("=== 1. config 共性契约 ===")

cfg = json.loads((SKILL / "config.json").read_text(encoding="utf-8"))
check("config 默认 dry_run", cfg.get("mode") == "dry_run", cfg.get("mode"))
check("storage.mode = board(唯一后端)", (cfg.get("storage") or {}).get("mode") == "board")
check("webbridge.session = job51-job-hunter",
      (cfg.get("webbridge") or {}).get("session") == "job51-job-hunter")
check("board.path 登记且 board.py 存在",
      (SKILL / (cfg.get("board") or {}).get("path", "") / "scripts" / "board.py").exists())
check("persona.path 登记且 persona.py 存在",
      (SKILL / (cfg.get("persona") or {}).get("path", "") / "scripts" / "persona.py").exists())
check("store 实际生效后端是 board/platform=job51",
      store.MODE == "board" and store.PLATFORM == "job51")
check("节奏闸门数值在 config(间隔≥20s,详情=6,翻页≤5,quiet 0-7)",
      cfg["limits"]["action_interval_sec_min"] >= 20
      and cfg["limits"]["detail_samples_per_round"] == 6
      and cfg["limits"]["pages_per_round"] <= 5
      and cfg["limits"]["quiet_hours_start"] == 0
      and cfg["limits"]["quiet_hours_end"] == 7,
      str(cfg["limits"]))

print("=== 2. 熔断词表(勘测清单,一字不改) ===")

check("URL 熔断词 = safe./verify/intercept",
      guard.CIRCUIT_URL == ["safe.", "verify", "intercept"], str(guard.CIRCUIT_URL))
check("文本熔断词 = 安全验证/滑块/拖动",
      guard.CIRCUIT_TEXT == ["安全验证", "滑块", "拖动"], str(guard.CIRCUIT_TEXT))
for m in guard.CIRCUIT_URL:
    r = guard.check_page(f"https://we.51job.com/{m}x", "")
    check(f"URL 命中「{m}」熔断", r["verdict"] == "circuit", r)
for m in guard.CIRCUIT_TEXT:
    r = guard.check_page("https://we.51job.com/pc/search?keyword=x", f"请{m}完成")
    check(f"文本命中「{m}」熔断", r["verdict"] == "circuit", r)
check("正常搜索页不熔断", guard.check_page(
    "https://we.51job.com/pc/search?keyword=AI&searchType=2",
    "AI产品经理 徐州 15-30万/年 立即申请")["verdict"] == "ok")
check("详情页只按 URL 判:text 传空 JD 业务词不熔断,URL 词仍熔断",
      guard.check_page("https://jobs.51job.com/xuzhou/172680253.html",
                       "")["verdict"] == "ok"
      and guard.check_page("https://jobs.51job.com/verify/x", "")["verdict"] == "circuit")
check("JD 正文含「拖动/滑块」业务词 —— check_page 按文本仍会熔断,"
      "所以详情页调用方必须 text 传空(collect/apply 已钉死)",
      guard.check_page("https://jobs.51job.com/xuzhou/172680253.html",
                       "负责拖动滑块机构的机械设计")["verdict"] == "circuit")

print("=== 3. 登录判据 ===")

check("主判据选择器 = span.name-span", guard.LOGIN_SELECTOR == "span.name-span")
check("判据 JS 含主判据与「登录/注册」反证",
      "span.name-span" in guard.LOGIN_CHECK_JS and "登录/注册" in guard.LOGIN_CHECK_JS)
ok, _ = guard.check_login({"loggedIn": True, "userName": "孙先生"})
check("有用户名判已登录", ok)
ok, why = guard.check_login({"loggedIn": False, "userName": "", "hasLoginEntry": True})
check("无标记判未登录", not ok)
check("未登录提示等人工、不自动登录", "人工登录" in why and "不自动登录" in why, why)
ok, _ = guard.check_login(None)
check("读不到页面保守判未登录", not ok)

print("=== 4. 节奏闸门 ===")

ok3, why3 = guard.check_hours(datetime(2026, 9, 14, 3, 0))
check("凌晨 3 点拒绝启动", not ok3, why3)
check("下午 13 点允许启动", guard.check_hours(datetime(2026, 9, 14, 13, 0))[0])
check("7:00 整允许启动", guard.check_hours(datetime(2026, 9, 14, 7, 0))[0])
import random as _rng  # noqa: E402
samples = [guard.pace_interval(_rng.Random(i)) for i in range(200)]
check("动作间隔全部 ≥20s", min(samples) >= 20, min(samples))
check("动作间隔有抖动(非定时器)", len(set(samples)) > 10, len(set(samples)))
check("详情采样压到 config 上限 6(jd-gate-matching)",
      guard.detail_sample_cap(99) == 6 and guard.detail_sample_cap(10) == 6,
      guard.detail_sample_cap(99))
check("详情取样请求 2 得 2", guard.detail_sample_cap(2) == 2)
check("guard 限额真的读 config.json",
      guard.LIMITS["interval_min"] == cfg["limits"]["action_interval_sec_min"]
      and guard.LIMITS["detail_samples"] == cfg["limits"]["detail_samples_per_round"],
      str(guard.LIMITS))

print("=== 5. 解析器(fixture,结构与勘测报告一致) ===")

# sensorsdata 实测样本(勘测报告第 3 节:jobId/jobTitle/jobSalary/jobArea/
# jobYear/jobDegree/companyId/jobTime 全有)
FIXTURE_SD = json.dumps({
    "jobId": 172680253, "jobTitle": "AI产品经理", "jobSalary": "15-30万/年",
    "jobArea": "徐州", "jobYear": "3-5年", "jobDegree": "本科",
    "companyId": 12345678, "jobTime": "2026-09-13", "jobRank": 1, "pageNum": 1,
}, ensure_ascii=False)
FIXTURE_RAW = {"ok": True, "count": 2, "list": [
    {"sensorsdata": FIXTURE_SD, "jname": "AI产品经理", "sal": "15-30万/年",
     "cname": "江苏徐工工程机械租赁有限公司", "tags": ["本科", "3-5年"]},
    {"sensorsdata": "", "jname": "产品专员", "sal": "5-8千",
     "cname": "某公司", "tags": ["大专"]},
]}
cards = wp.parse_cards(FIXTURE_RAW)
check("fixture 解出 2 条", len(cards) == 2, len(cards))
c0 = cards[0]
check("sensorsdata 字段全取到(jobId/jobTitle/jobSalary/jobArea/jobYear/jobDegree/jobTime)",
      c0["job_id"] == "172680253" and c0["title"] == "AI产品经理"
      and c0["salary"] == "15-30万/年" and c0["area"] == "徐州"
      and c0["experience"] == "3-5年" and c0["education"] == "本科"
      and c0["publish_time"] == "2026-09-13", str(c0))
check("公司名走 DOM(sensorsdata 只有 companyId)",
      c0["company"] == "江苏徐工工程机械租赁有限公司", c0["company"])
check("sensorsdata 命中标 source=sensorsdata", c0["source"] == "sensorsdata")
c1 = cards[1]
check("sensorsdata 缺失时 DOM 兜底(jname/sal/cname)",
      c1["job_id"] == "" and c1["title"] == "产品专员" and c1["salary"] == "5-8千"
      and c1["company"] == "某公司" and c1["source"] == "dom", str(c1))
check("空 raw 返回空列表", wp.parse_cards(None) == [] and wp.parse_cards({"ok": False}) == [])

# sensorsdata JSON 损坏时正则兜底单字段
broken = '{"jobId":"172001931","jobTitle":"机械工程师",BADJSON'
sd = wp.parse_sensors(broken)
check("sensorsdata JSON 损坏时正则兜底", sd.get("jobId") == "172001931"
      and sd.get("jobTitle") == "机械工程师", str(sd))
check("空 sensorsdata 返回空 dict", wp.parse_sensors("") == {} and wp.parse_sensors(None) == {})

check("卡片提取 JS 选择器 = sensorsname=JobShortExposure + .jname/.sal/.cname/.tags",
      "JobShortExposure" in wp.CARD_EXTRACT_JS and ".jname" in wp.CARD_EXTRACT_JS
      and ".sal" in wp.CARD_EXTRACT_JS and ".cname" in wp.CARD_EXTRACT_JS
      and ".tags" in wp.CARD_EXTRACT_JS)
check("卡片容器 = .joblist-item", ".joblist-item" in wp.CARD_EXTRACT_JS)

u = wp.search_url("AI产品经理")
check("搜索 URL 形态 we.51job.com/pc/search?keyword=..&searchType=2",
      u.startswith("https://we.51job.com/pc/search?keyword=")
      and "searchType=2" in u, u)
check("关键词被 URL 编码", "%E4%BA%A7%E5%93%81" in u, u)
check("搜索 URL 无城市参数(勘测实证,城市走账号意向地)", "city" not in u.lower(), u)

d = wp.detail_url("172680253", "徐州")
check("详情 URL 直拼 jobs.51job.com/xuzhou/172680253.html",
      d == "https://jobs.51job.com/xuzhou/172680253.html", d)
try:
    wp.detail_url("172680253", "不存在的城市")
    check("未知城市直接拒绝", False)
except SystemExit:
    check("未知城市直接拒绝(不许猜拼音)", True)
try:
    wp.detail_url("abc", "徐州")
    check("非数字 jobId 直接拒绝", False)
except SystemExit:
    check("非数字 jobId 直接拒绝", True)
check("城市拼音表只有实测值(先徐州)", wp.CITY_PINYIN == {"徐州": "xuzhou"},
      str(wp.CITY_PINYIN))

check("same_job 核对", wp.same_job("AI产品经理", " ai产品经理 ") is True
      and wp.same_job("产品经理", "产品运营") is False
      and wp.same_job("", "x") is False)

print("=== 6. 阶段机经 board api(隔离总账) ===")

rid, created = store.add_job({"岗位": "AI产品经理", "公司": "江苏徐工", "薪资": "15-30万/年",
                              "城市": "徐州", "发送状态": "未发送(干跑)"})
check("add_job 入账", created and rid.startswith("jb_"), rid)
rec = store.get_job(rid)
check("回读 platform=job51,stage=discovered",
      rec.get("platform") == "job51" and rec.get("stage") == "discovered",
      f"{rec.get('platform')}/{rec.get('stage')}")
rid2, created2 = store.add_job({"岗位": "AI产品经理", "公司": "江苏徐工"})
check("重复岗位不重复入账", not created2 and rid2 == rid, rid2)
try:
    store.update_stage(rid, "intent")
    check("intent 无 by_user 被拒", False)
except SystemExit:
    check("intent 无 by_user 被拒(阶段机闸门)", True)
store.update_stage(rid, "intent", by_user=True)
check("intent by_user=True 放行", store.get_job(rid).get("stage") == "intent")
check("find_job 按公司+岗位找到", store.find_job("江苏徐工", "AI产品经理") == rid)
check("list_jobs 只出本平台", len(store.list_jobs()) == 1)

print("=== 7. 浏览器锁接入 ===")

lock_path = os.path.join(_TMP, "browser.lock")
store.browser_lock_acquire(wait_sec=0)
check("acquire 后锁文件存在(写屏幕阶段持锁)", os.path.exists(lock_path), lock_path)
store.browser_lock_release()
check("release 后锁文件移除", not os.path.exists(lock_path))
check("锁路径走 JOB_BOARD_DIR(隔离生效)", "browser.lock" in lock_path and _TMP in lock_path)

print("=== 8. 脚本红线静态检查(白名单式,multi-platform-realsend) ===")

ap = (SKILL / "scripts" / "apply.py").read_text(encoding="utf-8")
ap_pre_send = ap.split("# ---------- 真发")[0]   # probe/dry 区段(真发代码之前)
check("apply.py probe/dry 区段零点击零输入(白名单外不许碰)",
      "probe" in ap and "dry" in ap
      and "real_click" not in ap_pre_send and "type_text" not in ap_pre_send)
check("apply.py 真发点击唯一入口 = SEND_MARK 标记(real_click 白名单)",
      all("SEND_MARK" in l for l in ap.splitlines() if "real_click(" in l)
      and 'SEND_MARK = "[data-send-target]"' in ap)
check("apply.py 真发有 mode 联锁 + 持锁 + 登录闸门",
      "require_real_mode" in ap and "browser_lock_acquire" in ap
      and "check_login" in ap)
check("apply.py 真发点击前标记、finally 清标记",
      "MARK_BTN_JS" in ap and "UNMARK_JS" in ap and ap.count("finally:") >= 1)
check("apply.py 侦察选择器全是勘测实证",
      "a.btn" in ap and ".apply-component-resume-dialog" in ap
      and ".apply-component-resume-dialog-footer" in ap and "span.but" in ap)
check("apply.py 明示「立即沟通」永不纳入自动化", "永不纳入自动化" in ap)
check("apply.py 真发回读 dump 弹窗内部结构(试水取证,弹窗内部选择器未勘测)",
      "DIALOG_READBACK_JS" in ap and "dialog_dump" in ap
      and "outline" in ap)
check("apply.py 真发熔断只按 URL 判(坑 8:JD 业务词防误报)",
      ap.count('guard.check_page(bridge.page_url() or "", "")') >= 1
      and 'guard.check_page(rb.get("url") or "", "")' in ap)
# 列表页锚定断言(2026-09-14 用户口径,对齐智联改版):搜索出列表→看卡片→
# 匹配进详情→申请→回列表;不盲跳详情页。
send_body = ap.split("def send")[1].split("def main")[0]
check("send 复用已在同 URL 的列表页(推荐流换页教训,collect 后接 send 不换批)",
      '!= list_url:' in send_body and "不重新导航换一批" in send_body)
check("send 目标按当前页可见优先排序(not_in_list 空转教训)",
      "可见优先" in send_body and "targets.sort" in send_body)
check("send 进详情先查平台已投递态(误点事件固化:apply-btn-new 已投递 disabled)",
      "APPLY_STATE_JS" in send_body and "已投递" in send_body
      and "mark_sent" in send_body.split("APPLY_STATE_JS")[1][:900])
check("send 详情=新标签模型(投完关标签切回列表,列表零重载)",
      "new_tab=True" in send_body and "close_tab" in send_body
      and "select_tab(list_url)" in send_body and "_close_detail_back" in send_body)
check("真发入口按钮=可见 .apply-btn-new(隐藏 a.btn 是弹窗骨架,点了没反应)",
      "apply-btn-new" in ap.split("MARK_BTN_JS")[1][:600])
_tsa = ap.split("def _two_step_apply")[1]
check("一步直投判定(applysuccess.php 落地=成功,无默认简历弹窗的新形态)",
      "applysuccess" in _tsa and "one_step" in _tsa
      and "张冠李戴保护" in _tsa and "jobid=" in _tsa)
check("新标签打开后 activate 为无操作调用(兼容保留;后台点击本就落点,坑15 系捆绑误判)",
      "bridge.activate()" in send_body.split("new_tab=True")[1][:300])
check("日额度只在终态达成时计数(一步直投/两步终态两处,失败路径不耗)",
      _tsa.count("guard.send_count(1)") == 2
      and all("mark_sent" in seg[:200]
              for seg in _tsa.split("guard.send_count(1)")[1:]))
check("send 目标筛选含 匹配状态==通过(边缘/空值不投)",
      "wp.search_url(word)" in send_body
      and send_body.index("wp.search_url(word)") < send_body.index("bridge.navigate("))
check("send 每岗新标签往返:开详情新标签 1 次 + 关标签切回(2026-09-15 用户新口径)",
      send_body.count("bridge.navigate(url, new_tab=True)") == 1
      and "_close_detail_back" in send_body
      and "_back_to_list" not in send_body)
check("send 卡片定位用 sensorsdata jobId 精确匹配(CARD_EXTRACT_JS+parse_cards 复用)",
      "def _job_id_of" in ap and "def _find_card" in ap
      and "wp.CARD_EXTRACT_JS" in ap and 'c.get("job_id") == jid' in ap)
check("send 目标必须先在列表定位到卡才进详情(找不到滚一屏再找,仍无 skip)",
      send_body.index("_find_card(") < send_body.index("bridge.navigate(url, new_tab=True)")
      and "not_in_list" in send_body)
cl = (SKILL / "scripts" / "collect.py").read_text(encoding="utf-8")
check("collect 不给 --kw 走多关键词轮换(config 覆盖 > 人设 keywords)",
      "guard.rotation_word()" in cl and '"arg"' in cl)
check("collect 落账带「来源搜索词」(队列与词绑定,防串词)",
      '"来源搜索词": kw' in cl)
check("collect 采集回执喂轮换 + 仪表带 kw_source/rotation_done",
      "rotation_note_collect" in cl and "kw_source" in cl
      and "rotation_done" in cl)
check("collect 零业务点击(不点卡片/申请/沟通;唯一浏览性点击=翻页器 btn-next)",
      cl.count("real_click(") == 1 and '"[data-page-target]"' in cl
      and "btn-next" in cl)
check("collect 详情核对 = URL 含 jobId + same_job 标题(防张冠李戴)",
      "jid in cur" in cl and "same_job" in cl and "detail_url" in cl)
check("collect 详情尝试封顶(不匹配不重试)",
      "sampled >= detail_n" in cl and "continue" in cl)
check("collect 详情页熔断只按 URL 判(JD 业务词防误报)",
      "with_text=False" in cl)
check("collect 写屏幕阶段持锁(finally 释放)",
      "browser_lock_acquire" in cl and "finally:" in cl and "browser_lock_release" in cl)
check("collect 节奏闸门:导航后 pace_sleep", cl.count("pace_sleep") >= 2)
check("collect 翻页只点 .btn-next(不点数字页码/其他元素)",
      "el-pagination .btn-next" in cl
      and "querySelector('.el-pagination li.number')" not in cl)
check("collect 翻页采集(--pages,btn-next 末页 disabled 停,页间共享采样上限)",
      "--pages" in cl and "NEXT_PAGE_STATE_JS" in cl and "pages_per_round" in cl
      and "停止翻页" in cl)
check("翻页点击回验页码(未生效重试1次仍不动按末页停,防同页读两遍)",
      "ACTIVE_PAGE_JS" in cl and "翻页点击未生效" in cl and "按末页处理" in cl)
check("collect 标题宽门预筛(jd-gate-matching:未命中的卡不导航详情)",
      "_gate_words" in cl and "_gate_hit" in cl and "gate_todo" in cl
      and "未命中零导航" in cl)
check("collect 宽门读失败 → 零详情导航且不动待采样队列(安全默认)",
      "gate_words is not None" in cl and "待采样队列不动" in cl)
check("collect 待采样队列(meta.pending_sample,下轮优先补采)",
      "pending_sample" in cl and "_pending_first" in cl)
check("collect 已采过 JD 的存量岗不重点(find_job 查总账)",
      "职位描述" in cl and "store.find_job" in cl)
check("collect 存量岗补采到 JD 显式回写(add_job 对查重行不更新,否则待采样闭不了环)",
      'if not is_new and card.get("detail_verified")' in cl
      and "set_job_fields" in cl.split('if not is_new and card.get("detail_verified")')[1][:600])
_rlb51 = cl.split("if args.relabel:")[1].split("cfg = _cfg()")[0] if "if args.relabel:" in cl else ""
check("collect --relabel 有改词重开闭环(智联 2026-09-15 实战移植)",
      "改词重开" in _rlb51 and "重定向当前词" in _rlb51 and "_word_of" in _rlb51)
check("collect --relabel 重建待采样队列(无 JD 的宽门命中岗)",
      "待采样" in _rlb51 and "pending_sample" in _rlb51)
check("collect 详情=新标签模型(列表页不动:开新标签读完关掉切回,零重载)",
      "new_tab=True" in cl and "close_tab" in cl and "select_tab(list_url)" in cl
      and 'navigate(list_url, new_tab=False)' not in cl)
bd = (SKILL / "scripts" / "bridge.py").read_text(encoding="utf-8")
check("bridge 防串页闸门(2026-09-15 用户指令:绝不动用户自己的标签;读写/点击前确保自家平台标签,拉不回整轮停)",
      "def ensure_own_tab" in bd and "51job.com" in str(cfg.get("allowed_hosts")))
check("bridge session 读 config 且可 WJ_WB_SESSION 覆盖",
      'os.environ.get("WJ_WB_SESSION")' in bd)
check("bridge 卡片选择器 = .joblist-item", 'CARD_SEL = ".joblist-item"' in bd)
check("bridge.activate 无操作化(2026-09-15 用户指令:不抢屏,不再 bringToFront)",
      "def activate" in bd and "不抢占" in bd
      and bd.split("def activate")[1].split('"""')[2].strip().startswith("return True"))
check("bridge 通用子集齐(status/tabs/nav/url/text/eval/snap/find/real-click/"
      "click-css/shot/type-text/clear-input/scroll-load)",
      all(f'"{c}"' in bd for c in
          ["status", "tabs", "nav", "url", "text", "eval", "snap", "find",
           "real-click", "click-css", "shot", "type-text", "clear-input", "scroll-load"]))

# ---- 双后端(mcp-chrome-backend,2026-09-15) ----

print("=== 双后端(mcp-chrome-backend,2026-09-15) ===")

check("config webbridge.backend 默认 kimi + mcp_url 键(不动 config 行为零变化)",
      (cfg.get("webbridge") or {}).get("backend") == "kimi"
      and str((cfg.get("webbridge") or {}).get("mcp_url", "")).startswith(
          "http://127.0.0.1:12306"))
check("MCP 客户端握手三件套(initialize → Mcp-Session-Id → notifications/initialized)",
      '"method": "initialize"' in bd and "Mcp-Session-Id" in bd
      and "notifications/initialized" in bd)
check("MCP 动作映射齐且读写全带 tabId(navigate/cdp_send/close/tabs/find/switch)",
      all(s in bd for s in ['_mcp_tool("chrome_navigate"',
                            '_mcp_tool("chrome_cdp_send"',
                            '_mcp_tool("chrome_close_tabs"',
                            '_mcp_tool("get_windows_and_tabs"',
                            '_mcp_tool("chrome_switch_tab"',
                            '"tabId": _MCP_OWN_TAB_ID']))
check("MCP evaluate/探针直发 Runtime.evaluate(绕开扩展输出截断/脱敏,毛病A)",
      '"method": "Runtime.evaluate"' in bd and "returnByValue" in bd
      and "exceptionDetails" in bd)
check("MCP 建标签 background:true + same-tab 带 tabId(不抢屏/不动用户标签)",
      '"newTab": True, "background": True' in bd
      and '"tabId": _MCP_OWN_TAB_ID, "background": True' in bd)
check("专用后台窗口:窗口内未激活标签整段丢 CDP 输入(PoC 实证)→ 自有页在专用窗口内激活(switch 不带 windowId 不聚焦)",
      "_MCP_AGENT_WINDOW_ID" in bd and "_mcp_activate_own_tab" in bd
      and '"newWindow": True, "background": True' in bd)
check("长寿命共享会话(服务端单例 DELETE 不解绑,实测):~/.dshjob-mcp-session 跨进程复用;失效作废;卡死自动复位宿主",
      "_MCP_SESSION_FILE" in bd and "_mcp_forget_session" in bd
      and "_mcp_reset_host" in bd)
check("MCP find_tab 优先非 active 页;合成点击/快照明确拒绝",
      'not t.get("active")' in bd and 'action in ("snapshot", "click")' in bd)
check("收养页绝不关闭(chrome_navigate 同 URL 收养 → close 只解除引用,毛病B)",
      "adopted-tab-kept" in bd and "_MCP_OWN_CREATED" in bd)
check("MCP 截图 base64 自己落盘到调用方 path(毛病D)",
      "_b64.b64decode" in bd)
check("兜底只在 kimi 连接被拒时切(读超时不切防双写,毛病F)",
      "_mcp_fallback_ok() and _is_conn_down(e) and _mcp_probe()" in bd
      and "_is_conn_down" in bd)
check("MCP 探针连 SystemExit 一起捕(业务失败≠服务端死,毛病E)",
      "except (Exception, SystemExit)" in bd)
check("example 配置也带 allowed_hosts(分发版 MCP 下防串页闸门不失守,毛病C)",
      any("51job.com" in h for h in
          (json.loads((SKILL / "config.example.json").read_text(encoding="utf-8"))
           .get("allowed_hosts") or [])))
check("MCP 连接失败提示链路排查(扩展连接/宿主注册/端口三步)",
      "mcp-chrome-bridge register" in bd)
_fork = (SKILL / ".." / "vendor" / "mcp-chrome" / "app" / "chrome-extension"
         / "entrypoints" / "background" / "tools" / "browser" / "cdp-send.ts")
_fork_src = _fork.read_text(encoding="utf-8") if _fork.exists() else ""
check("fork 工具 chrome_cdp_send 在源码树(域白名单;发行包无 vendor 时自动跳过)",
      (not _fork.exists())
      or ("cdpSessionManager.sendCommand" in _fork_src
          and all(d in _fork_src for d in
                  ["'Input.'", "'Page.'", "'Runtime.'", "'Emulation.'"])))



st_ = (SKILL / "scripts" / "store.py").read_text(encoding="utf-8")
check("store 无会话类函数(51JOB Web 端无聊天)",
      "upsert_chat" not in st_ and "list_chats" not in st_)
check("store 有 mark_sent/get_meta 包装(真发落账 + 轮换/额度 meta)",
      "def mark_sent" in st_ and "def get_meta" in st_)
check("store JOB_FIELDS 含「来源搜索词」(轮换投递记录)",
      "来源搜索词" in store.JOB_FIELDS
      and store.JOB_FIELDS.index("来源搜索词") == store.JOB_FIELDS.index("匹配理由") + 1)

print("=== 9. 干跑红线断言(multi-platform-dryrun;dry 行为回归不变) ===")

import re as _re  # noqa: E402
ap_code = _re.sub(r'""".*?"""', "", ap, flags=_re.S)  # 剥 docstring:红线说明会点名禁用控件
check("send 子命令存在(apply.py send --max N,双闸门真发入口)",
      'sub.add_parser("send"' in ap and '"--max"' in ap)
check("apply.py 代码体不出现合成点击/JS 直点(真发也只走 real-click 白名单)",
      "click-css" not in ap_code and ".click(" not in ap_code)
check("真发 send_count 只在点击发出后计数(对齐智联,标记失败不计数)",
      "guard.send_count(1)" in ap)
check("dry 只落「未发送(干跑)」/「失败」;真发成功走 board.mark_sent(不在源码硬编码已发送)",
      '"已发送"' not in ap and "mark_sent" in ap and "未发送(干跑)" in ap)
check("dry 断言失败记「失败」并继续(不点击试探)",
      '"发送状态": "失败"' in ap and "continue" in ap)
check("dry 目标 = discovered 且话术为空(collect 已落未发送(干跑),不能按发送状态筛)",
      'j.get("stage") == "discovered"' in ap and "话术" in ap)
check("send 目标 = discovered + 待发送态 + 来源搜索词=当前词(队列与词绑定)",
      '_word_of(j) == word' in ap and "来源搜索词" in ap)
check("dry 详情页熔断只按 URL 判(JD 业务词防误报)",
      'guard.check_page(purl, "")' in ap)
check("dry 单轮受详情取样上限压顶(detail_sample_cap)",
      "detail_sample_cap" in ap)
check("dry 写账走 store 封装(set_job_fields/add_event),不直连 board",
      "store.set_job_fields" in ap and "store.add_event" in ap)

# 状态字典合法
sys.path.insert(0, str(SKILL / (cfg.get("board") or {}).get("path", "") / "scripts"))
import board as board_mod  # noqa: E402
check("发送状态「未发送(干跑)」「失败」在 board.JOBS_STATUSES",
      "未发送(干跑)" in board_mod.JOBS_STATUSES and "失败" in board_mod.JOBS_STATUSES)

# board set_job_fields 契约(隔离总账):干跑预演落账 + 白名单 + 回读
rid9, _ = store.add_job({"岗位": "干跑断言岗", "公司": "断言公司"})
store.set_job_fields(rid9, {"发送状态": "未发送(干跑)", "话术": "拟稿A"})
got9 = store.get_job(rid9)
check("set_job_fields 落「未发送(干跑)」+话术并回读一致",
      got9.get("发送状态") == "未发送(干跑)" and got9.get("话术") == "拟稿A", str(got9))
try:
    store.set_job_fields(rid9, {"备注": "不该写"})
    check("set_job_fields 拒绝写备注列(人工列)", False)
except SystemExit:
    check("set_job_fields 拒绝写备注列(人工列)", True)
try:
    store.set_job_fields(rid9, {"发送状态": "随便"})
    check("set_job_fields 拒绝非法发送状态", False)
except SystemExit:
    check("set_job_fields 拒绝非法发送状态", True)
check("add_event 走 board 契约(返回 True)", store.add_event(rid9, "干跑断言事件") is True)

print("=== 10. 真发联锁负向实测 + 多关键词轮换(multi-platform-realsend) ===")

import subprocess  # noqa: E402

_persona_tmp = os.path.join(_TMP, "persona")
os.makedirs(_persona_tmp, exist_ok=True)
with open(os.path.join(_persona_tmp, "profile.json"), "w", encoding="utf-8") as f:
    json.dump({"search_keywords": {"words": ["词A", "词B", "词C"], "source": "test",
                                   "confirmed": True, "note": ""},
               "match_rules": {"title_gate": ["产品经理", "猎头顾问"],
                               "jd_include": ["候选人", "寻访"],
                               "jd_min_hits": 2, "salary_floor": "4000",
                               "confirmed": True}}, f, ensure_ascii=False)
os.environ["JOB_PERSONA_DIR"] = _persona_tmp   # persona 子进程经 env 继承,测试确定性

r1 = subprocess.run([sys.executable, str(SKILL / "scripts" / "apply.py"), "send", "--max", "1"],
                    capture_output=True, text=True, timeout=90)
check("mode=dry_run 时 apply send 被拒(联锁负向实测,不碰浏览器)",
      r1.returncode != 0 and "拒绝真发" in (r1.stderr + r1.stdout),
      (r1.stderr + r1.stdout)[:120])

w1, st1 = guard.rotation_word()
check("轮换:无 config 词时默认用人设词表,首词=词A",
      w1 == "词A" and st1["queue"] == ["词A", "词B", "词C"], f"{w1}/{st1.get('queue')}")
guard.rotation_mark_done("词A")
w2, _ = guard.rotation_word()
check("轮换:词A终态后自动切词B", w2 == "词B", w2)
stn = guard.rotation_note_collect("词B", 0)
stn = guard.rotation_note_collect("词B", 0)
check("轮换:连续2轮0新卡 → 词B终态", "词B" in (stn.get("done") or []), str(stn))
w3, _ = guard.rotation_word()
check("轮换:下一词=词C", w3 == "词C", w3)
_wlist, _wsrc = guard.resolve_words(cfg_words="x, y ,x")
check("resolve_words:config 覆盖 + 去重保序",
      _wlist == ["x", "y"] and _wsrc == "config", f"{_wlist}/{_wsrc}")
_rot_words, _rot_src = guard.resolve_words(cfg_words="")
check("resolve_words:config 为空回落人设关键词",
      _rot_words == ["词A", "词B", "词C"] and _rot_src == "persona",
      f"{_rot_words}/{_rot_src}")
_left, _cap = guard.send_budget()
check("send_budget:上限默认10、计数跨天清零", _cap == 10 and _left >= 0, f"{_left}/{_cap}")
_n = guard.send_count(1)
check("send_count:计数累加且可回退", guard.send_count(-1) == _n - 1)

print("=== 11. 匹配规则接入(match-rules) ===")

check("collect 落账前逐岗人设 match-eval 判定",
      "match-eval" in cl and "_meval" in cl)
check("collect 落「匹配状态」+ 匹配理由追加命中原因",
      '"匹配状态"' in cl and ";匹配:" in cl)
check("collect --relabel 免浏览器重判存量", "--relabel" in cl)
check("send 目标筛选含 匹配状态==通过(边缘/空值不投)",
      ap.count('匹配状态") == "通过"') >= 1)
check("send 汇总边缘岗清单(edge_jobs 安全网)",
      "edge_jobs" in ap and "edges" in ap)
check("apply dry 同样只预演通过岗",
      ap.count('匹配状态") == "通过"') >= 2)
import subprocess as _sp_rlb  # noqa: E402
_rlbl = _sp_rlb.run([sys.executable, str(SKILL / "scripts" / "collect.py"), "--relabel"],
                    capture_output=True, text=True, timeout=90)
check("--relabel 实跑(隔离总账)输出 通过/边缘/排除/待采样 计数",
      '"relabel"' in _rlbl.stdout and "通过" in _rlbl.stdout
      and "待采样" in _rlbl.stdout, _rlbl.stdout[:120])

import collect as collect_mod  # noqa: E402
check("_gate_hit 子串匹配且大小写不敏感",
      collect_mod._gate_hit("资深AI产品经理(大模型方向)", ["ai产品经理"])
      and not collect_mod._gate_hit("机械工程师", ["产品经理", "运营专员"]))
_gw = collect_mod._gate_words()
check("_gate_words 读人设宽门 v2(隔离档案 fixture 的 title_gate)",
      _gw == ["产品经理", "猎头顾问"], str(_gw)[:60])
check("_pending_sample_new 只收未读到 JD 的命中岗且去重",
      collect_mod._pending_sample_new([
          {"title": "新媒体运营", "company": "A公司", "detail_verified": True},
          {"title": "产品助理", "company": "B公司", "detail_verified": False},
          {"title": "产品助理", "company": "B公司"},
      ]) == [["产品助理", "B公司"]])

print()
print(f"通过 {len(PASS)} / {len(PASS) + len(FAIL)}")
if FAIL:
    print("失败项:")
    for n in FAIL:
        print(f"  ✗ {n}")
    sys.exit(1)
print("全绿 ✓")
