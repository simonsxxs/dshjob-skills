#!/usr/bin/env python3
"""selftest.py —— liepin-job-hunter 断言测试(无框架,不依赖浏览器)

跑法:python3 scripts/selftest.py
覆盖(spec「共性契约」+ 猎聘专项):默认 dry_run / storage=board / persona 路径 /
safe.liepin.com 熔断(最高优先级)/ 冷却期(构造 state 文件)/ 节奏闸门(≥60s、
导航≤8、详情≤2)/ 解析器(fixture 叶子段,data-tlg-ext 解码,kind=1/2 URL)/
阶段机经 board api / 锁接入 / 红线白名单静态检查(probe/dry 零点击,send 只点
SEND_MARK,circuit_or_die 前后包夹 ≥4,无 chat.py)/ 真发联锁负向实测 +
多关键词轮换单测(multi-platform-realsend)。
全程环境变量隔离(JOB_BOARD_DIR / LP_STATE_FILE / JOB_PERSONA_DIR),
不碰真实总账,不需要浏览器。
"""

import json
import os
import sys
import tempfile
import time
import urllib.parse
from datetime import datetime
from pathlib import Path

# --- 测试隔离:总账、看板渲染产物、风控 state 都指到临时目录,import 前设好 ---
_TMP = tempfile.mkdtemp(prefix="lp-selftest-")
os.environ["JOB_BOARD_DIR"] = _TMP
os.environ["JOB_BOARD_OUT"] = os.path.join(_TMP, "board.html")
os.environ["LP_STATE_FILE"] = os.path.join(_TMP, "risk-state.json")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard  # noqa: E402
import store  # noqa: E402
import lp_parse as lp  # noqa: E402

SKILL = Path(__file__).resolve().parent.parent

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"{'✓' if cond else '✗'} {name}" + (f"  → {detail}" if detail and not cond else ""))


print("=== 1. config 共性契约 ===")

cfg = json.loads((SKILL / "config.json").read_text(encoding="utf-8"))
check("config 默认 dry_run", cfg.get("mode") == "dry_run", cfg.get("mode"))
check("storage.mode = board(唯一后端)", (cfg.get("storage") or {}).get("mode") == "board")
check("webbridge.session = liepin-job-hunter",
      (cfg.get("webbridge") or {}).get("session") == "liepin-job-hunter")
check("board.path 登记且 board.py 存在",
      (SKILL / (cfg.get("board") or {}).get("path", "") / "scripts" / "board.py").exists())
check("persona.path 登记且 persona.py 存在",
      (SKILL / (cfg.get("persona") or {}).get("path", "") / "scripts" / "persona.py").exists())
check("store 实际生效后端是 board/platform=liepin",
      store.MODE == "board" and store.PLATFORM == "liepin")
check("节奏闸门四平台最严(间隔≥60s,导航≤8,详情≤2,冷却24h,quiet 0-7)",
      cfg["limits"]["action_interval_sec_min"] >= 60
      and cfg["limits"]["navs_per_round"] <= 8
      and cfg["limits"]["detail_samples_per_round"] <= 2
      and cfg["limits"]["cooldown_hours"] >= 24
      and cfg["limits"]["quiet_hours_start"] == 0
      and cfg["limits"]["quiet_hours_end"] == 7,
      str(cfg["limits"]))

print("=== 2. safe.liepin.com 熔断(最高优先级)===")

check("safe 主机名常量 = safe.liepin.com", guard.SAFE_HOST == "safe.liepin.com")
r = guard.check_safe("safe.liepin.com")
check("hostname = safe.liepin.com → circuit", r["verdict"] == "circuit", r)
r = guard.check_safe("https://safe.liepin.com/v/intercept/verifysms?euuid=x")
check("完整 URL 形式也判 circuit(取 hostname 段判等)", r["verdict"] == "circuit", r)
check("www.liepin.com 不误报", guard.check_safe("www.liepin.com")["verdict"] == "ok")
check("www.liepin.com/zhaopin/ 不误报",
      guard.check_safe("https://www.liepin.com/zhaopin/?key=AI&dq=020")["verdict"] == "ok")
check("check_page 先走 safe 主机名(safe URL 即 circuit)",
      guard.check_page("https://safe.liepin.com/v/intercept/verifysms", "")["verdict"] == "circuit")
check("safe 熔断文案要求停止+人工验证+绝不重试",
      "停止" in r["action"] and "绝不重试" in guard.check_safe("safe.liepin.com")["action"],
      r["action"])
check("URL 熔断词 = safe./verify/intercept(与兄弟平台同清单)",
      guard.CIRCUIT_URL == ["safe.", "verify", "intercept"], str(guard.CIRCUIT_URL))
check("文本熔断词 = 安全验证/滑块/拖动",
      guard.CIRCUIT_TEXT == ["安全验证", "滑块", "拖动"], str(guard.CIRCUIT_TEXT))
r = guard.check_page("https://www.liepin.com/zhaopin/?key=AI&dq=020", "职位 城市 薪资 聊一聊")
check("正常搜索页不熔断", r["verdict"] == "ok", r)

print("=== 3. 登录判据 ===")

check("主判据选择器 = span.header-quick-menu-username",
      guard.LOGIN_SELECTOR == "span.header-quick-menu-username")
check("判据 JS 含主判据且带回 hostname(喂 safe 检查)",
      "span.header-quick-menu-username" in guard.LOGIN_CHECK_JS
      and "hostname" in guard.LOGIN_CHECK_JS)
ok, _ = guard.check_login({"loggedIn": True, "userName": "孙先生"})
check("有用户名判已登录", ok)
ok, why = guard.check_login({"loggedIn": False, "userName": ""})
check("无标记判未登录", not ok)
check("未登录提示等人工、不自动登录", "人工登录" in why and "不自动登录" in why, why)
ok, _ = guard.check_login(None)
check("读不到页面保守判未登录", not ok)

print("=== 4. 冷却期(构造 state 文件)===")

check("state 文件走 LP_STATE_FILE 隔离", guard.STATE_FILE.startswith(_TMP), guard.STATE_FILE)
ok, why = guard.check_cooldown()
check("无 state 文件 = 无风控记录,放行", ok, why)
rec = guard.record_circuit()
check("record_circuit 写 state 文件", os.path.exists(guard.STATE_FILE))
ok, why = guard.check_cooldown()
check("刚风控过 → 冷却期拒跑", not ok, why)
check("拒跑原因含剩余时长与冷却小时数", "24" in why and "冷却" in why, why)
ok, why = guard.check_cooldown(now=rec["last_circuit_at"] + 25 * 3600)
check("25h 后放行(>24h 冷却期)", ok, why)
ok, why = guard.check_cooldown(now=rec["last_circuit_at"] + 23 * 3600)
check("23h 仍拒跑(<24h)", not ok, why)
with open(guard.STATE_FILE, "w", encoding="utf-8") as f:
    f.write("not-json{{{")
ok, _ = guard.check_cooldown()
check("state 文件损坏保守按无记录放行(熔断时 record 必重写)", ok)
os.remove(guard.STATE_FILE)

print("=== 5. 节奏闸门 ===")

ok3, why3 = guard.check_hours(datetime(2026, 9, 14, 3, 0))
check("凌晨 3 点拒绝启动", not ok3, why3)
check("下午 13 点允许启动", guard.check_hours(datetime(2026, 9, 14, 13, 0))[0])
check("7:00 整允许启动", guard.check_hours(datetime(2026, 9, 14, 7, 0))[0])
import random as _rng  # noqa: E402
samples = [guard.pace_interval(_rng.Random(i)) for i in range(200)]
check("动作间隔全部 ≥60s(事故实录从严水位)", min(samples) >= 60, min(samples))
check("动作间隔有抖动(非定时器)", len(set(samples)) > 10, len(set(samples)))
check("详情取样压到 ≤2", guard.detail_sample_cap(10) <= 2)
check("详情取样请求 2 得 2", guard.detail_sample_cap(2) == 2)
check("导航预算压到 ≤8", guard.nav_cap(20) <= 8)
check("guard 限额真的读 config.json",
      guard.LIMITS["interval_min"] == cfg["limits"]["action_interval_sec_min"]
      and guard.LIMITS["detail_samples"] == cfg["limits"]["detail_samples_per_round"]
      and guard.LIMITS["navs_per_round"] == cfg["limits"]["navs_per_round"]
      and guard.LIMITS["cooldown_hours"] == cfg["limits"]["cooldown_hours"],
      str(guard.LIMITS))

print("=== 6. 广告弹窗(补测实证)===")

check("广告探测 JS 用实测选择器(存在才点的关闭钮也在)",
      "div.adslot-sdk-dialog-modal" in guard.AD_PROBE_JS
      and "i.adslot-sdk-dialog-close-bottom" in guard.AD_PROBE_JS)
check("广告关闭 JS 存在才点(先查无关闭钮不点)",
      "i.adslot-sdk-dialog-close-bottom" in guard.AD_CLOSE_JS
      and "if(!b)" in guard.AD_CLOSE_JS)

print("=== 7. 解析器(fixture 叶子段,结构与勘测报告一致)===")


def _tlg(job_id, kind):
    return urllib.parse.quote(json.dumps(
        {"jobId": job_id, "jobKind": kind, "ckId": "ck1", "skId": "sk1"}))


FIXTURE = {"ok": True, "count": 2, "list": [
    {"tlg": _tlg("84471501", "2"),
     "href": "https://www.liepin.com/job/1984471501.shtml?pgRef=xxx",
     "segs": ["AI产品经理", "【上海-杨浦区】", "18-25k", "3年以上", "学历不限",
              "某上海互联网公司", "互联网", "50-99人"],
     "recSegs": ["白女士·猎头顾问", "9分钟前在线"]},
    {"tlg": _tlg("79677323", "1"),
     "href": "https://www.liepin.com/a/79677323.shtml?pgRef=yyy",
     "segs": ["技术总监", "【上海-浦东新区】", "30-60k·16薪", "5年以上", "统招本科",
              "NIO蔚来", "已上市"],
     "recSegs": ["李女士·招聘HR", "当前在线"]},
]}
cards = lp.parse_cards(FIXTURE)
check("fixture 解出 2 条", len(cards) == 2, len(cards))
c0, c1 = cards
check("data-tlg-ext 解码取 jobId/jobKind",
      c0["job_id"] == "84471501" and c0["job_kind"] == "2"
      and c1["job_id"] == "79677323" and c1["job_kind"] == "1")
check("kind=2 详情 URL 拼 19 前缀(实测 84471501→1984471501)",
      c0["url"] == "https://www.liepin.com/job/1984471501.shtml", c0["url"])
check("kind=1 详情 URL 走 /a/<id>.shtml",
      c1["url"] == "https://www.liepin.com/a/79677323.shtml", c1["url"])
check("字段 标题/薪资/城市/区/经验/学历 齐",
      c0["title"] == "AI产品经理" and c0["salary"] == "18-25k"
      and c0["city"] == "上海" and c0["district"] == "杨浦区"
      and c0["experience"] == "3年以上" and c0["education"] == "学历不限", str(c0))
check("「30-60k·16薪」薪资形态解析", c1["salary"] == "30-60k·16薪", c1["salary"])
check("公司名划界(行业/规模段不进公司名)",
      c0["company"] == "某上海互联网公司" and "互联网" in c0["tags"], str(c0["company"]))
check("实名公司解析(NIO蔚来)", c1["company"] == "NIO蔚来", c1["company"])
check("招聘者区剥在线时间",
      c0["recruiter"] == "白女士·猎头顾问" and c0["online"] == "9分钟前在线",
      f"{c0['recruiter']}|{c0['online']}")
check("kind 表外退 href 不猜码",
      lp.resolve_detail_url({"job_id": "1", "job_kind": "9", "href": "https://x"})
      == "https://x")
try:
    lp.detail_url("123", "9")
    check("kind=9 直拼 detail_url 拒绝(不许猜)", False)
except SystemExit:
    check("kind=9 直拼 detail_url 拒绝(不许猜)", True)
check("坏 tlg 保守返回空(job_id 空)", lp.decode_tlg("%E4%B8%AD%E6%96%87") == {}
      and lp.parse_cards({"ok": True, "list": [{"tlg": "%%", "segs": []}]})[0]["job_id"] == "")

check("CARD_EXTRACT_JS 只用语义锚点(三锚点齐)",
      "job-card-pc-container" in lp.CARD_EXTRACT_JS
      and "job-detail-box" in lp.CARD_EXTRACT_JS
      and "recruiter-info-box" in lp.CARD_EXTRACT_JS)
check("CARD_EXTRACT_JS 零哈希 class 依赖(_40108 不出现,无构建哈希字面量)",
      "_40108" not in lp.CARD_EXTRACT_JS and "--XzI" not in lp.CARD_EXTRACT_JS)
check("CARD_EXTRACT_JS 取叶子段(防 textContent 粘连)",
      "children.length" in lp.CARD_EXTRACT_JS)
check("GREET_PROBE_JS 用勘测实证选择器且只取 data-params 键名",
      "div.job-apply-operate a.btn-main" in lp.GREET_PROBE_JS
      and "section.recruiter-container a.btn-chat" in lp.GREET_PROBE_JS
      and "Object.keys" in lp.GREET_PROBE_JS)

u = lp.search_url("AI产品经理", "上海")
check("上海码 020(勘测实测),URL 带 dq", "dq=020" in u and "key=" in u, u)
check("关键词被 URL 编码", "%E4%BA%A7%E5%93%81" in u, u)
try:
    lp.search_url("AI", "徐州")
    check("未实测城市直接拒绝(徐州码待补)", False)
except SystemExit:
    check("未实测城市直接拒绝(徐州码待补,不许猜)", True)
pu = lp.page_url(u, 2)
check("翻页 URL 参数 currentPage(从 0 起),不点分页器",
      "currentPage=2" in pu and "dq=020" in pu, pu)
check("currentPage 覆盖旧值不叠加",
      lp.page_url(pu, 3).count("currentPage") == 1 and "currentPage=3" in lp.page_url(pu, 3))
check("same_job 核对", lp.same_job("AI产品经理", " ai产品经理 ") is True
      and lp.same_job("产品经理", "产品运营") is False
      and lp.same_job("", "x") is False)

print("=== 8. 阶段机经 board api(隔离总账)===")

rid, created = store.add_job({"岗位": "AI产品经理", "公司": "某上海互联网公司",
                              "薪资": "18-25k", "城市": "上海", "发送状态": "未发送(干跑)"})
check("add_job 入账", created and rid.startswith("jb_"), rid)
rec = store.get_job(rid)
check("回读 platform=liepin,stage=discovered",
      rec.get("platform") == "liepin" and rec.get("stage") == "discovered",
      f"{rec.get('platform')}/{rec.get('stage')}")
rid2, created2 = store.add_job({"岗位": "AI产品经理", "公司": "某上海互联网公司"})
check("重复岗位不重复入账", not created2 and rid2 == rid, rid2)
try:
    store.update_stage(rid, "intent")
    check("intent 无 by_user 被拒", False)
except SystemExit:
    check("intent 无 by_user 被拒(阶段机闸门)", True)
store.update_stage(rid, "intent", by_user=True)
check("intent by_user=True 放行", store.get_job(rid).get("stage") == "intent")
check("find_job 按公司+岗位找到", store.find_job("某上海互联网公司", "AI产品经理") == rid)
check("list_jobs 只出本平台", len(store.list_jobs()) == 1)

print("=== 9. 浏览器锁接入 ===")

lock_path = os.path.join(_TMP, "browser.lock")
store.browser_lock_acquire(wait_sec=0)
check("acquire 后锁文件存在(写屏幕阶段持锁)", os.path.exists(lock_path), lock_path)
store.browser_lock_release()
check("release 后锁文件移除", not os.path.exists(lock_path))
check("锁路径走 JOB_BOARD_DIR(隔离生效)", "browser.lock" in lock_path and _TMP in lock_path)

print("=== 10. 脚本红线静态检查 ===")

gt = (SKILL / "scripts" / "greet.py").read_text(encoding="utf-8")
gt_pre_send = gt.split("# ---------- 真发")[0]   # probe/dry 区段(真发代码之前)
gt_send = gt.split("# ---------- 真发")[1] if "# ---------- 真发" in gt else ""
check("greet.py probe/dry 区段零点击零输入(白名单外不许碰)",
      "probe" in gt and "dry" in gt
      and "real_click" not in gt_pre_send and "type_text" not in gt_pre_send)
check("greet.py 真发点击唯一入口 = SEND_MARK 标记(real_click 白名单)",
      all("SEND_MARK" in l for l in gt.splitlines() if "real_click(" in l)
      and 'SEND_MARK = "[data-send-target]"' in gt)
check("greet.py 真发有 mode 联锁 + 冷却期前置 + 持锁",
      "require_real_mode" in gt and "check_cooldown" in gt
      and "browser_lock_acquire" in gt)
check("greet.py 真发点击前标记、finally 清标记",
      "MARK_BTN_JS" in gt and "UNMARK_JS" in gt and gt.count("finally:") >= 1)
check("greet.py send 路径 circuit_or_die 前后包夹计数 ≥4"
      "(导航后/断言后/点击前/点击后,风控最严平台铁律)",
      gt_send.count("circuit_or_die(") >= 4, gt_send.count("circuit_or_die("))
check("greet.py 真发弹层判据 = im-ui-chat-modal-container 且 childElementCount>0",
      "im-ui-chat-modal-container" in gt and "im_modal_children" in gt
      and "弹层未挂载" in gt)
check("greet.py 每个动作前后查 safe 熔断 + 冷却期闸门",
      "check_safe" in gt and "record_circuit" in gt and "check_cooldown" in gt)
cl = (SKILL / "scripts" / "collect.py").read_text(encoding="utf-8")
check("collect 全程零点击(不点分页器/卡片/聊一聊/广告钮)",
      "real_click" not in cl and "click" not in cl.replace("click-css", ""))
check("collect 轮换接入:--kw 优先,否则 rotation_word;来源搜索词落账",
      "rotation_word" in cl and "来源搜索词" in cl and "rotation_note_collect" in cl)
check("collect 翻页走 URL 参数 currentPage",
      "lp.page_url" in cl and "currentPage" in cl)
check("collect 详情核对 = URL 含 jobId + same_job 标题(防张冠李戴)",
      "jid in cur" in cl and "same_job" in cl and "resolve_detail_url" in cl)
check("collect 详情尝试封顶(不匹配不重试,防点遍全列表)",
      "sampled >= detail_n" in cl and "continue" in cl)
check("collect 导航预算记账(单轮 ≤8)",
      "nav_budget" in cl and "nav_count" in cl)
check("collect 冷却期闸门 + 熔断即 record_circuit",
      "check_cooldown" in cl and "record_circuit" in cl)
check("collect 写屏幕阶段持锁(finally 释放)",
      "browser_lock_acquire" in cl and "finally:" in cl and "browser_lock_release" in cl)
check("collect 节奏闸门:导航后 pace_sleep", cl.count("pace_sleep") >= 1)
check("collect 每动作查 safe 熔断(SAFE_CHECK_JS)",
      "SAFE_CHECK_JS" in cl and "check_safe" in cl)
check("无 chat.py(spec:回复链不在本期,IM 弹层未攻克)",
      not (SKILL / "scripts" / "chat.py").exists())
bd = (SKILL / "scripts" / "bridge.py").read_text(encoding="utf-8")
check("bridge 防串页闸门(2026-09-15 用户指令:绝不动用户自己的标签;读写/点击前确保自家平台标签,拉不回整轮停)",
      "def ensure_own_tab" in bd and "liepin.com" in str(cfg.get("allowed_hosts")))
check("bridge session 读 config 且可 LP_WB_SESSION 覆盖",
      'os.environ.get("LP_WB_SESSION")' in bd)
check("bridge 无 scroll-load(猎聘是 antd 分页,无限滚动逻辑不留)",
      "def scroll_load" not in bd and '"scroll-load"' not in bd)
check("bridge.activate 无操作化(2026-09-15 用户指令:不抢屏,不再 bringToFront)",
      "def activate" in bd and "不抢占" in bd
      and bd.split("def activate")[1].split('"""')[2].strip().startswith("return True"))

print("=== 11. 干跑红线断言(multi-platform-dryrun) ===")

import re as _re  # noqa: E402
gt_code = _re.sub(r'""".*?"""', "", gt, flags=_re.S)  # 剥 docstring:红线说明会点名禁用控件
check("dry 子命令存在(greet.py dry --max N)",
      'sub.add_parser("dry"' in gt and '"--max"' in gt)
check("send 子命令存在且默认单岗试水(greet.py send --max 1,双闸门之一)",
      'sub.add_parser("send"' in gt and '"--max", type=int, default=1' in gt)
check("greet.py 代码体 real_click 只调 SEND_MARK(send 路径;probe/dry 零点击)",
      all("SEND_MARK" in l for l in gt_code.splitlines() if "real_click(" in l)
      and "click-css" not in gt_code and ".click(" not in gt_code)
check("dry 只落「未发送(干跑)」/「失败」;真发成功走 board.mark_sent(不在源码硬编码已发送)",
      '"已发送"' not in gt and "mark_sent" in gt and "未发送(干跑)" in gt)
check("dry 断言失败记「失败」并继续;熔断走 circuit_or_die 整轮停",
      '"发送状态": "失败"' in gt and "continue" in gt and "circuit_or_die" in gt)
check("dry 目标 = discovered 且话术为空(collect 已落未发送(干跑),不能按发送状态筛)",
      'j.get("stage") == "discovered"' in gt and "话术" in gt)
check("dry 断言锚点 = div.job-apply-operate a.btn-main(勘测实证)",
      "div.job-apply-operate a.btn-main" in gt)
check("dry 单轮受详情取样上限压顶(detail_sample_cap,猎聘默认 ≤2)",
      "detail_sample_cap" in gt)
check("dry 节奏 ≥60s 走 guard.pace_sleep + 冷却期闸门",
      "guard.pace_sleep" in gt and "guard.check_cooldown" in gt)
check("dry 写账走 store 封装(set_job_fields/add_event),不直连 board",
      "store.set_job_fields" in gt and "store.add_event" in gt)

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
check("store.JOB_FIELDS 含「来源搜索词」且与 board 白名单同步",
      "来源搜索词" in store.JOB_FIELDS and "来源搜索词" in board_mod.JOB_TEXT_FIELDS)
check("store 有 mark_sent/get_meta 包装(board 契约,multi-platform-realsend)",
      hasattr(store, "mark_sent") and hasattr(store, "get_meta"))

print("=== 12. 真发联锁负向实测 + 多关键词轮换(multi-platform-realsend) ===")

import subprocess  # noqa: E402

_persona_tmp = os.path.join(_TMP, "persona")
os.makedirs(_persona_tmp, exist_ok=True)
with open(os.path.join(_persona_tmp, "profile.json"), "w", encoding="utf-8") as f:
    json.dump({"search_keywords": {"words": ["词A", "词B", "词C"], "source": "test",
                                   "confirmed": True, "note": ""}}, f, ensure_ascii=False)
os.environ["JOB_PERSONA_DIR"] = _persona_tmp   # persona 子进程经 env 继承,测试确定性

# 联锁负向实测:require_real_mode 是 send 序列第一道闸,最先拦截,不碰浏览器/冷却
r1 = subprocess.run([sys.executable, str(SKILL / "scripts" / "greet.py"), "send", "--max", "1"],
                    capture_output=True, text=True, timeout=90,
                    env=dict(os.environ))
check("mode=dry_run 时 greet send 被拒(联锁负向实测,非零退出)",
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
try:
    guard.require_real_mode()
    check("require_real_mode:mode=dry_run 拒绝真发(进程级联锁)", False)
except SystemExit as ex:
    check("require_real_mode:mode=dry_run 拒绝真发(进程级联锁)",
          "拒绝真发" in str(ex) and "猎聘" in str(ex))

print()
lg_src = (SKILL / "scripts" / "greet.py").read_text(encoding="utf-8")
check("send 单轮导航压到 ≤2(spec 真发口径,严于 collect ≤8)",
      "min(max_n, 2)" in lg_src)

print("=== 13. 真发列表页锚定:卡内直达(2026-09-14 用户口径 + 深夜实证)===")

import greet as greet_mod  # noqa: E402  只读导入:模块级零浏览器调用、零 daemon 连接

send_body = gt.split("def send")[1].split("\ndef main")[0]
check("send 首导航 = 搜索列表页,函数体内只此一次直接 navigate(其后导航全走预算 helper)",
      send_body.count("bridge.navigate(") == 1
      and "bridge.navigate(list_url, new_tab=False)" in send_body
      and "lp.search_url" in send_body and "_nav(" in send_body)
check("卡片定位锚 = data-tlg-ext 解码 jobId(总账 JD链接正则取;标题 same_job 兜底)",
      "_find_card(" in send_body and "_job_id_of(" in send_body
      and "data-tlg-ext" in gt and "lp.parse_cards" in gt
      and "lp.CARD_EXTRACT_JS" in gt)
check("_job_id_of:/a/<id>.shtml(猎头族)直取 id",
      greet_mod._job_id_of({"JD链接": "https://www.liepin.com/a/79677323.shtml?pgRef=x"})
      == "79677323")
check("_job_id_of:/job/19<id>.shtml(企业族)剥 19 前缀(勘测实证 84471501→1984471501)",
      greet_mod._job_id_of({"JD链接": "https://www.liepin.com/job/1984471501.shtml"})
      == "84471501")
check("_job_id_of:空/异形保守返回空串(不猜)",
      greet_mod._job_id_of({}) == ""
      and greet_mod._job_id_of({"JD链接": "https://x.example/y"}) == "")
_cjs = greet_mod.CARD_ACTION_MARK_JS % 3
check("悬停后卡内按文本恰等找「聊一聊」叶子元素(容器 job-card-pc-container,叶子=无子元素)",
      "job-card-pc-container" in _cjs and "聊一聊" in _cjs
      and "children.length" in _cjs and "data-send-target" in _cjs)
hover_body = gt.split("def hover_card")[1].split("\ndef _job_id_of")[0]
check("悬停 = CDP Input.dispatchMouseEvent mouseMoved(button:none);绝不 press、不走 real_click",
      "Input.dispatchMouseEvent" in hover_body and "mouseMoved" in hover_body
      and "mousePressed" not in hover_body and "real_click" not in hover_body
      and '"none"' in hover_body)
check("路径A/B 分支齐备:卡内聊一聊(路径A,零导航)+ 详情 a.btn-main 兜底(路径B)",
      "路径A" in send_body and "路径B" in send_body
      and "no-chat-in-card" in send_body and "MARK_BTN_JS" in send_body)
check("路径B 前置预算预检(去+回 2 次)+ 预算尽 skip(nav_budget),预算池 ≤2",
      'nav["used"] + 2 > nav["budget"]' in send_body and "nav_budget" in send_body
      and "guard.nav_cap(2)" in send_body)
check("circuit 包夹:列表导航后/悬停前/点击前/点击后/断言后 全在 send 路径",
      all(k in send_body or k in gt_send for k in
          ("列表导航后", "悬停前", "点击前", "点击后"))
      and "列表导航后" in send_body and "断言后" in send_body)
check("路径A 卡内文案已沟通/继续沟通 → 跳过不重复打扰",
      "already" in send_body and "已沟通" in send_body)
check("找不到卡 skip(not_in_list),不翻页不烧导航预算",
      "not_in_list" in send_body)
check("广告遮罩探测:有遮罩即停(宁停勿冲,不点白名单外广告钮)",
      "AD_PROBE_JS" in send_body and "宁停勿冲" in send_body)

# _find_card 单测:monkeypatch bridge.evaluate 返回 CARD_EXTRACT_JS 同构 fixture
_orig_eval = greet_mod.bridge.evaluate


def _fake_eval(_code):
    return {"ok": True, "count": 2, "list": [
        {"tlg": _tlg("84471501", "2"),
         "href": "https://www.liepin.com/job/1984471501.shtml?pgRef=xxx",
         "segs": ["AI产品经理", "【上海-杨浦区】", "18-25k", "3年以上", "学历不限",
                  "某上海互联网公司", "互联网", "50-99人"],
         "recSegs": []},
        {"tlg": _tlg("79677323", "1"),
         "href": "https://www.liepin.com/a/79677323.shtml?pgRef=yyy",
         "segs": ["技术总监", "【上海-浦东新区】", "30-60k·16薪", "5年以上", "统招本科",
                  "NIO蔚来", "已上市"],
         "recSegs": []}]}


greet_mod.bridge.evaluate = _fake_eval
try:
    check("_find_card:data-tlg-ext jobId 精确定位(84471501 → 第 0 张)",
          greet_mod._find_card("84471501", "") == 0)
    check("_find_card:jobId 对不上时标题 same_job 兜底(技术总监 → 第 1 张)",
          greet_mod._find_card("", "技术总监") == 1)
    check("_find_card:jobId 与标题都对不上返回 None(not_in_list)",
          greet_mod._find_card("99999", "完全不存在的岗") is None)
finally:
    greet_mod.bridge.evaluate = _orig_eval

print("=== 14. 匹配规则接入(match-rules) ===")

check("collect 落账前逐岗人设 match-eval 判定",
      "match-eval" in cl and "_meval" in cl)
check("collect 落「匹配状态」+ 匹配理由追加命中原因",
      '"匹配状态"' in cl and ";匹配:" in cl)
check("collect --relabel 免浏览器重判存量(不动 Chrome、不进冷却期)",
      "--relabel" in cl and "冷却期" in cl)
check("send 目标筛选含 匹配状态==通过(边缘/空值不投)",
      gt.count('匹配状态") == "通过"') >= 1)
check("send 汇总边缘岗清单(edge_jobs 安全网)",
      "edge_jobs" in gt and "edges" in gt)
check("greet dry 同样只预演通过岗",
      gt.count('匹配状态") == "通过"') >= 2)
import subprocess as _sp_rlb  # noqa: E402
_rlbl = _sp_rlb.run([sys.executable, str(SKILL / "scripts" / "collect.py"), "--relabel"],
                    capture_output=True, text=True, timeout=90, env=dict(os.environ))
check("--relabel 实跑(隔离总账)输出 通过/边缘/排除 计数",
      '"relabel"' in _rlbl.stdout and "通过" in _rlbl.stdout, _rlbl.stdout[:80])

print(f"通过 {len(PASS)} / {len(PASS) + len(FAIL)}")
if FAIL:
    print("失败项:")
    for n in FAIL:
        print(f"  ✗ {n}")
    sys.exit(1)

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
      any("liepin.com" in h for h in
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


print("全绿 ✓")
