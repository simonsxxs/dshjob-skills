#!/usr/bin/env python3
"""selftest.py —— zhilian-job-hunter 断言测试(无框架)

跑法:python3 scripts/selftest.py
覆盖(spec「共性契约」):默认 dry_run / storage=board / persona 路径 /
熔断词表 / 解析器(fixture state JSON)/ 阶段机经 board api / 锁接入 /
节奏闸门。全程环境变量隔离(JOB_BOARD_DIR 等),不碰真实总账,不需要浏览器。
"""

import json
import os
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path

# --- 测试隔离:总账与看板渲染产物都指到临时目录,必须在 import store 前设好 ---
_TMP = tempfile.mkdtemp(prefix="zl-selftest-")
os.environ["JOB_BOARD_DIR"] = _TMP
os.environ["JOB_BOARD_OUT"] = os.path.join(_TMP, "board.html")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard  # noqa: E402
import store  # noqa: E402
import zl_parse as zp  # noqa: E402

SKILL = Path(__file__).resolve().parent.parent

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"{'✓' if cond else '✗'} {name}" + (f"  → {detail}" if detail and not cond else ""))


print("=== 1. config 共性契约 ===")

cfg = json.loads((SKILL / "config.json").read_text(encoding="utf-8"))
check("config 默认 dry_run", cfg.get("mode") == "dry_run", cfg.get("mode"))
check("storage.mode = board(唯一后端)", (cfg.get("storage") or {}).get("mode") == "board")
check("webbridge.session = zhilian-job-hunter",
      (cfg.get("webbridge") or {}).get("session") == "zhilian-job-hunter")
check("board.path 登记且 board.py 存在",
      (SKILL / (cfg.get("board") or {}).get("path", "") / "scripts" / "board.py").exists())
check("persona.path 登记且 persona.py 存在",
      (SKILL / (cfg.get("persona") or {}).get("path", "") / "scripts" / "persona.py").exists())
check("store 实际生效后端是 board/platform=zhilian",
      store.MODE == "board" and store.PLATFORM == "zhilian")
check("节奏闸门数值在 config(间隔≥20s,详情=8 恰好,quiet 0-7)",
      cfg["limits"]["action_interval_sec_min"] >= 20
      and cfg["limits"]["detail_samples_per_round"] == 8
      and cfg["limits"]["quiet_hours_start"] == 0
      and cfg["limits"]["quiet_hours_end"] == 7,
      str(cfg["limits"]))

print("=== 2. 熔断词表(勘测清单,一字不改) ===")

check("URL 熔断词 = safe./verify/intercept",
      guard.CIRCUIT_URL == ["safe.", "verify", "intercept"], str(guard.CIRCUIT_URL))
check("文本熔断词 = 安全验证/滑块/拖动",
      guard.CIRCUIT_TEXT == ["安全验证", "滑块", "拖动"], str(guard.CIRCUIT_TEXT))
for m in guard.CIRCUIT_URL:
    r = guard.check_page(f"https://zhaopin.com/{m}x", "")
    check(f"URL 命中「{m}」熔断", r["verdict"] == "circuit", r)
for m in guard.CIRCUIT_TEXT:
    r = guard.check_page("https://www.zhaopin.com/jobs?kw=x", f"请{m}完成")
    check(f"文本命中「{m}」熔断", r["verdict"] == "circuit", r)
check("正常搜索页不熔断", guard.check_page(
    "https://www.zhaopin.com/jobs?kw=AI", "职位 城市 薪资 先聊聊")["verdict"] == "ok")

print("=== 3. 登录判据 ===")

check("主判据选择器 = span.c-login__top__name",
      guard.LOGIN_SELECTOR == "span.c-login__top__name")
check("判据 JS 含主判据与「欢迎回来」辅助判据",
      "span.c-login__top__name" in guard.LOGIN_CHECK_JS and "欢迎回来" in guard.LOGIN_CHECK_JS)
ok, _ = guard.check_login({"loggedIn": True, "userName": "孙祥祥"})
check("有用户名判已登录", ok)
ok, _ = guard.check_login({"loggedIn": True, "userName": "", "welcome": True})
check("i.zhaopin.com 欢迎语判已登录", ok)
ok, why = guard.check_login({"loggedIn": False, "userName": "", "welcome": False})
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
check("详情取样压到 config 上限 8(jd-gate-matching)",
      guard.detail_sample_cap(99) == 8 and guard.detail_sample_cap(10) == 8,
      guard.detail_sample_cap(99))
check("详情取样请求 2 得 2", guard.detail_sample_cap(2) == 2)
check("guard 限额真的读 config.json",
      guard.LIMITS["interval_min"] == cfg["limits"]["action_interval_sec_min"]
      and guard.LIMITS["detail_samples"] == cfg["limits"]["detail_samples_per_round"],
      str(guard.LIMITS))

print("=== 5. 解析器(fixture state JSON,结构与勘测报告一致) ===")

FIXTURE_STATE = {
    "ok": True, "count": 2, "selectedJobId": "", "hasMore": True,
    "loadingMore": False, "pageSize": 20,
    "list": [
        {"positionNumber": "CC138117190J40894234105", "name": "AI产品经理",
         "salary60": "1-1.3万", "salaryReal": "1万-1.3万", "workCity": "徐州",
         "cityDistrict": "云龙区", "education": "本科", "workingExp": "3-5年",
         "publishTime": "2026-09-13", "applyType": "1", "chatWindow": "1",
         "positionURL": "http://www.zhaopin.com/jobdetail/CC138117190J40894234105.htm"},
        {"positionNumber": "CC138117190J40894234106", "name": "产品专员",
         "salary60": "5-8千", "salaryReal": "", "workCity": "徐州",
         "cityDistrict": "泉山区", "education": "大专", "workingExp": "1-3年",
         "publishTime": "2026-09-12", "applyType": "1", "chatWindow": "1",
         "positionURL": "https://www.zhaopin.com/jobdetail/CC138117190J40894234106.htm"},
    ],
}
cards = zp.parse_state(FIXTURE_STATE)
check("fixture 解出 2 条", len(cards) == 2, len(cards))
c0 = cards[0]
check("字段 positionNumber/name/salary60/workCity/education/workingExp/publishTime 齐",
      c0["position_number"] == "CC138117190J40894234105" and c0["title"] == "AI产品经理"
      and c0["salary"] == "1-1.3万" and c0["city"] == "徐州" and c0["education"] == "本科"
      and c0["experience"] == "3-5年" and c0["publish_time"] == "2026-09-13", str(c0))
check("positionURL 归一成 https", c0["url"].startswith("https://"), c0["url"])
check("salary60 空时退 salaryReal", cards[1]["salary"] == "5-8千", cards[1]["salary"])
check("state 读不到返回空(触发 DOM 兜底)", zp.parse_state(None) == []
      and zp.parse_state({"ok": False}) == [])

# ⭐ 2026-09-14 建设期实测:无 jl 全国搜索页 state 单项没有 positionNumber,
#    ID 在 number(另有 jobId);companyName 直接在 state 单项里。
FIXTURE_STATE_NONJL = {"ok": True, "list": [
    {"number": "CCL1524520940J40962598608", "jobId": "40962598608",
     "name": "AI创作", "salary60": "3000-6000元", "workCity": "杭州",
     "cityDistrict": "余杭", "education": "本科", "workingExp": "1-3年",
     "publishTime": "2026-09-14", "companyName": "杭州锦献科技有限公司",
     "positionURL": "http://www.zhaopin.com/jobdetail/CCL1524520940J40962598608.htm"}]}
nc = zp.parse_state(FIXTURE_STATE_NONJL)
check("无 positionNumber 时退 number 字段", nc[0]["position_number"] == "CCL1524520940J40962598608",
      nc[0]["position_number"])
check("companyName 直接从 state 取", nc[0]["company"] == "杭州锦献科技有限公司", nc[0]["company"])
check("ID 提取 JS 带 number/jobId 备选",
      '"number"' in zp.STATE_EXTRACT_JS and '"jobId"' in zp.STATE_EXTRACT_JS)

check("STATE_EXTRACT_JS 读 __INITIAL_STATE__.positionList",
      "__INITIAL_STATE__" in zp.STATE_EXTRACT_JS and "positionList" in zp.STATE_EXTRACT_JS)
check("STATE_EXTRACT_JS 带 selectedJobId(详情核对用)",
      "selectedJobId" in zp.STATE_EXTRACT_JS)
# 🔴 勘测坑:卡片标题 .vue-clamp__text 的 innerText 读空,DOM 兜底必须 textContent
check("DOM 兜底标题用 .job-card__title-row + textContent",
      ".job-card__title-row" in zp.CARD_EXTRACT_JS and "textContent" in zp.CARD_EXTRACT_JS)
check("DOM 兜底不把 innerText 用于标题",
      "innerText" not in zp.CARD_EXTRACT_JS)

FIXTURE_DOM = {"ok": True, "count": 1, "list": [
    {"title": "AI产品经理 1-1.3万", "salary": "1-1.3万", "company": "某科技公司",
     "location": "徐州·云龙区", "tags": ["本科", "3-5年"]}]}
dc = zp.normalize_cards(FIXTURE_DOM)
check("DOM 兜底剥掉标题尾部连排薪资", dc[0]["title"] == "AI产品经理", dc[0]["title"])
check("DOM 兜底取到公司", dc[0]["company"] == "某科技公司")

merged = zp.merge_state_dom(zp.parse_state(FIXTURE_STATE), dc)
check("state 缺公司时 DOM 同序补", merged[0]["company"] == "某科技公司", merged[0])
merged2 = zp.merge_state_dom(zp.parse_state(FIXTURE_STATE_NONJL), dc)
check("state 已有公司时 DOM 不覆盖", merged2[0]["company"] == "杭州锦献科技有限公司", merged2[0])

u = zp.search_url("AI产品经理", "徐州")
# 2026-09-14 实测:首页 state cookieCity.id=637=徐州;不带 jl 的 /jobs 是全国搜索,不是徐州站
check("徐州码 637(首页 cookieCity 实测),URL 带 jl",
      "jl=637" in u and "kw=" in u, u)
check("关键词被 URL 编码", "%E4%BA%A7%E5%93%81" in u, u)
check("已知码城市带 jl", "jl=530" in zp.search_url("AI", "北京"))
try:
    zp.search_url("AI", "不存在的城市")
    check("未知城市直接拒绝", False)
except SystemExit:
    check("未知城市直接拒绝(不许猜码)", True)
check("详情页 URL 形态 /jobdetail/<pn>.htm",
      zp.detail_url("CC1J123456") == "https://www.zhaopin.com/jobdetail/CC1J123456.htm")
check("same_job 核对", zp.same_job("AI产品经理", " ai产品经理 ") is True
      and zp.same_job("产品经理", "产品运营") is False
      and zp.same_job("", "x") is False)
check("HTML 正则应急取 positionNumber",
      zp.position_numbers_from_html("aCC138117190J40894234105b CC138117190J40894234105")
      == ["CC138117190J40894234105"])

print("=== 6. 阶段机经 board api(隔离总账) ===")

rid, created = store.add_job({"岗位": "AI产品经理", "公司": "某科技公司", "薪资": "1-1.3万",
                              "城市": "徐州", "发送状态": "未发送(干跑)"})
check("add_job 入账", created and rid.startswith("jb_"), rid)
rec = store.get_job(rid)
check("回读 platform=zhilian,stage=discovered",
      rec.get("platform") == "zhilian" and rec.get("stage") == "discovered",
      f"{rec.get('platform')}/{rec.get('stage')}")
rid2, created2 = store.add_job({"岗位": "AI产品经理", "公司": "某科技公司"})
check("重复岗位不重复入账", not created2 and rid2 == rid, rid2)
try:
    store.update_stage(rid, "intent")
    check("intent 无 by_user 被拒", False)
except SystemExit:
    check("intent 无 by_user 被拒(阶段机闸门)", True)
store.update_stage(rid, "intent", by_user=True)
check("intent by_user=True 放行", store.get_job(rid).get("stage") == "intent")
check("find_job 按公司+岗位找到", store.find_job("某科技公司", "AI产品经理") == rid)
check("list_jobs 只出本平台", len(store.list_jobs()) == 1)

print("=== 7. 浏览器锁接入 ===")

lock_path = os.path.join(_TMP, "browser.lock")
store.browser_lock_acquire(wait_sec=0)
check("acquire 后锁文件存在(写屏幕阶段持锁)", os.path.exists(lock_path), lock_path)
store.browser_lock_release()
check("release 后锁文件移除", not os.path.exists(lock_path))
check("锁路径走 JOB_BOARD_DIR(隔离生效)", "browser.lock" in lock_path and _TMP in lock_path)

print("=== 8. 脚本红线静态检查 ===")

gt = (SKILL / "scripts" / "greet.py").read_text(encoding="utf-8")
gt_pre_send = gt.split("# ---------- 真发")[0]   # probe/dry 区段(真发代码之前)
check("greet.py probe/dry 区段零点击零输入(白名单外不许碰)",
      "real_click" not in gt_pre_send and "type_text" not in gt_pre_send)
check("greet.py real_click 全部走白名单标记(点卡/立即投递/留在此页 三种)",
      all(any(m in l for m in ("SEND_MARK", "CARD_MARK", "CLOSE_MARK"))
          for l in gt.splitlines() if "real_click(" in l)
      and 'SEND_MARK = "[data-send-target]"' in gt
      and 'CARD_MARK = "[data-card-target]"' in gt
      and 'CLOSE_MARK = "[data-modal-close]"' in gt)
check("greet send 点击后有崩溃恢复护栏(回读异常不吞点击事实)",
      "readback_crashed" in gt and "回读崩溃补记" in gt)
_send_seg = re.sub(r'""".*?"""', "", gt.split("def send")[1].split("def main")[0], flags=re.S)
check("greet.py send 绝不进沟通列表(i.zhaopin.com/im)——用户口径 2026-09-15",
      "i.zhaopin.com/im" not in _send_seg and "IM_URL" not in _send_seg)
check("greet.py send 列表页锚定:一次导航搜索页,不跳独立详情页",
      gt.split("def send")[1].split("def main")[0].count("bridge.navigate") == 1
      and "zp.search_url" in gt.split("def send")[1])
check("greet.py send 弹窗标题判据=「已向对方发送」+「留在此页」关闭",
      "已向对方发送" in gt and "留在此页" in gt)
check("greet.py 真发有 mode 联锁 + 登录闸门 + 持锁",
      "require_real_mode" in gt and "browser_lock_acquire" in gt)
check("greet.py 每次标记点击后 finally 清标记(_unmark_all)",
      "_unmark_all" in gt and gt.count("finally:") >= 1)
check("greet.py 侦察选择器全是勘测实证",
      ".job-detail-summary__prechat" in gt and ".job-detail-summary__apply" in gt
      and ".deliver-greeting-modal" in gt and ".summary-planes__prechat" in gt)
ct = (SKILL / "scripts" / "chat.py").read_text(encoding="utf-8")
check("chat.py 会话选择器 = .im-session_item 家族",
      ".im-session-item" in ct and ".im-side-panel-tabs__tab" in ct)
cl = (SKILL / "scripts" / "collect.py").read_text(encoding="utf-8")
check("collect 点击白名单 = 仅 [data-card-target](浏览性质点卡,2026-09-14 晚改版)",
      all("data-card-target" in l for l in cl.splitlines() if "real_click(" in l))
check("collect 详情核对 = 内联面板标题 same_job(防张冠李戴,不跳详情页)",
      "same_job" in cl and "job-detail-summary__title" in cl
      and "detail_url(" not in cl)
check("collect 详情尝试封顶(不匹配不重试,防点遍全列表)",
      "sampled >= detail_n" in cl and "continue" in cl)
check("collect 标题宽门预筛(jd-gate-matching:未命中的卡零点击)",
      "_gate_words" in cl and "_gate_hit" in cl and "gate_todo" in cl
      and "未命中零点击" in cl)
check("collect 宽门读失败 → 零点卡且不动待采样队列(安全默认)",
      "gate_words is not None" in cl and "待采样队列不动" in cl)
check("collect 待采样队列(meta.pending_sample,下轮优先补采)",
      "pending_sample" in cl and "_pending_first" in cl)
check("collect 已采过 JD 的存量岗不重点(find_job 查总账)",
      "职位描述" in cl and "store.find_job" in cl)
check("collect 存量岗补采到 JD 显式回写(add_job 对查重行不更新,否则待采样闭不了环)",
      'if not is_new and card.get("detail_verified")' in cl
      and "set_job_fields" in cl.split('if not is_new and card.get("detail_verified")')[1][:600])
check("collect 定位改公司候选+面板核对(2026-09-15 站点改版:列表标题不渲染文本)",
      "CAND_FIND_JS" in cl and "_read_panel_jd" in cl and "job-card__company" in cl
      and 'querySelector(".job-card__title-row")' not in cl)
check("greet 定位同改公司互含+薪资优先+面板核对(_click_card 内 same_job 终审)",
      "_find_cards_by_company" in gt and "job-card__salary" in gt
      and 'zp.same_job(title, pn["panel"])' in gt)
check("collect 写屏幕阶段持锁(finally 释放)",
      "browser_lock_acquire" in cl and "finally:" in cl and "browser_lock_release" in cl)
_rlb = cl.split("if args.relabel:")[1].split("cfg = _cfg()")[0] if "if args.relabel:" in cl else ""
check("collect --relabel 有改词重开闭环(调规则后完结词出现通过待发岗即重开+重定向)",
      "改词重开" in _rlb and "重定向当前词" in _rlb and "_word_of" in _rlb)
check("collect --relabel 重建待采样队列(无 JD 的宽门命中岗)",
      "待采样" in _rlb and "pending_sample" in _rlb)
check("collect 节奏闸门:导航/点卡后 pace_sleep", cl.count("pace_sleep") >= 2)
check("bridge session 读 config 且可 ZL_WB_SESSION 覆盖",
      'os.environ.get("ZL_WB_SESSION")' in (SKILL / "scripts" / "bridge.py").read_text(encoding="utf-8"))
bd = (SKILL / "scripts" / "bridge.py").read_text(encoding="utf-8")
check("bridge 防串页闸门(2026-09-15 用户指令:绝不动用户自己的标签;读写/点击前确保自家平台标签,拉不回整轮停)",
      "def ensure_own_tab" in bd and "zhaopin.com" in str(cfg.get("allowed_hosts")))
check("bridge.activate 无操作化(2026-09-15 用户指令:不抢屏,不再 bringToFront)",
      "def activate" in bd and "不抢占" in bd
      and bd.split("def activate")[1].split('"""')[2].strip().startswith("return True"))
check("scroll_load 开头先 activate", "activate()" in bd.split("def scroll_load")[1][:400])
check("collect 导航后 activate", "bridge.activate()" in cl)

print("=== 9. 干跑红线断言(multi-platform-dryrun) ===")

import chat as chat_mod  # noqa: E402

check("reply 支持 --send(真发入口,双闸门之一)",
      "--send" in ct and "require_real_mode" in ct)
ct_code = re.sub(r'""".*?"""', "", ct, flags=re.S)  # 剥 docstring:红线说明里会点名禁用选择器
check("chat.py real_click 白名单 = 会话/页签标记(PANEL_MARK)+ 发送钮(其余不许点)",
      all(("PANEL_MARK" in l or "data-chat-target" in l or "SEND_BTN_SEL" in l)
          for l in ct_code.splitlines() if "real_click(" in l)
      and 'SEND_BTN_SEL = ".im-sender__send-btn"' in ct
      and 'PANEL_MARK = "[data-chat-target]"' in ct)
check("chat.py type_text 只写 INPUT_SEL(textarea.im-sender__input)",
      all("INPUT_SEL" in l for l in ct_code.splitlines() if "type_text(" in l)
      and 'INPUT_SEL = "textarea.im-sender__input"' in ct)
check("chat.py 真发统一序列齐:联锁/持锁/解禁复核/消息流回读",
      all(k in ct for k in ("require_real_mode", "browser_lock_acquire",
                            "btn_disabled", "startswith(draft[:8])")))
check("chat.py real-click 只点会话列表面板(data-chat-target,浏览性质)",
      ct.count("real_click") >= 1 and "data-chat-target" in ct)
check("chat.py 点会话前 activate(后台标签 CDP 点击落空,2026-09-14 probe 实测)",
      "bridge.activate()" in ct)
check("chat _goto_im 导航前锚定自家智联页签(不动用户其他页签,同 greet 护栏)",
      "select_tab" in ct.split("def _goto_im")[1].split("def _raw_of")[0]
      and "www.zhaopin.com" in ct.split("def _goto_im")[1].split("def _raw_of")[0])
check("chat collect 先「未读」页签后「全部」(2026-09-15 用户实测处理顺序)",
      'for phase in ("未读", "全部")' in ct and "_click_tab" in ct
      and "PANEL_MARK" in ct.split("def _click_tab")[1].split("def _click_session")[0])
check("chat 会话点击=按姓名+公司原子定位(未读处理即消失、全部重排,禁按序号点)",
      "def _click_session(name" in ct and "locate_failed" in ct
      and 'querySelectorAll(".im-session-item")[' not in ct)
check("chat 每次点击前重扫 + 已处理身份 done 集合去重(重排不重采、必终止)",
      "not in done" in ct and "_key(" in ct
      and "_ev(SCAN_IDX_JS)" in ct.split("def collect")[1].split("def _persona_cli")[0])
check("chat 真发定位会话也走身份原子点击(上一条发出后列表已重排)",
      'loc = _click_session(it.get("name"' in ct)

# _click_session/_click_tab 的 JS 是拼接 _js_str 构造的,必须真构造一次验配平
# (stub 掉 bridge.evaluate,selftest 不依赖浏览器)
_cap = {}
_orig_ev, _orig_be = chat_mod._ev, chat_mod.bridge.evaluate
chat_mod.bridge.evaluate = lambda code: "ok"
chat_mod._ev = lambda code: (_cap.__setitem__("js", code), {"raw": "not-found"})[1]
try:
    chat_mod._click_session("张 三", "某公司(北京)")
    _js_sess = _cap.get("js", "")
    chat_mod._click_tab("未读")
    _js_tab = _cap.get("js", "")
finally:
    chat_mod._ev, chat_mod.bridge.evaluate = _orig_ev, _orig_be
check("chat._click_session JS 括号配平 + 身份参数 json.dumps 转义注入",
      _js_sess.count("(") == _js_sess.count(")") and _js_sess.count("{") == _js_sess.count("}")
      and _js_sess.count("[") == _js_sess.count("]")
      and '"张 三"' in _js_sess and '"某公司(北京)"' in _js_sess)
check("chat._click_tab JS 括号配平 + 页签名注入(未读/全部页签点击)",
      _js_tab.count("(") == _js_tab.count(")") and _js_tab.count("{") == _js_tab.count("}")
      and _js_tab.count("[") == _js_tab.count("]")
      and '"未读"' in _js_tab and "im-side-panel-tabs__tab" in _js_tab)

# 模拟用户实测场景:未读页签处理过的会话即消失 + 「全部」每次点击后重排,
# 验证 collect 两阶段循环 未读优先/全员恰好一次/必终止(纯离线,stub 全部副作用)
_unread = [f"HR{i}" for i in range(3)]
_allq = [f"HR{i}" for i in range(6)]
_clicked, _phase, _last = [], {"cur": "未读"}, {"name": ""}
def _fake_tab(label):
    _phase["cur"] = label
    return "ok"
def _fake_sess(name, company=""):
    _clicked.append((_phase["cur"], name))
    _last["name"] = name
    if _phase["cur"] == "未读" and name in _unread:
        _unread.remove(name)      # 未读处理过 → 从未读列表消失
    _allq.reverse()               # 「全部」每次点击后重排
    return "ok"
def _fake_ev(code):
    src = _unread if _phase["cur"] == "未读" else _allq
    return {"ok": True, "count": len(src),
            "sessions": [{"idx": i, "name": n, "company": f"c{n}", "job": f"j{n}"}
                         for i, n in enumerate(src)]}
_saves = {k: getattr(chat_mod, k) for k in
          ("_goto_im", "_gates", "_click_tab", "_click_session", "_fetch_head",
           "_fetch_msgs", "_ev")}
_g_saves = {k: getattr(chat_mod.guard, k) for k in ("pace_sleep",)}
_b_saves = {k: getattr(chat_mod.bridge, k) for k in ("activate",)}
_st_saves = {k: getattr(chat_mod.store, k) for k in
             ("upsert_chat", "find_job", "get_chat", "set_messages",
              "set_reply_status", "set_meta", "browser_lock_acquire",
              "browser_lock_release")}
chat_mod._goto_im = lambda no_nav=False: None
chat_mod._gates = lambda: None
chat_mod._click_tab = _fake_tab
chat_mod._click_session = _fake_sess
chat_mod._fetch_head = lambda: {"ok": True, "name": _last["name"]}
chat_mod._ev = _fake_ev
chat_mod._fetch_msgs = lambda: [{"dir": "HR", "text": "你好", "time": ""}]
chat_mod.guard.pace_sleep = lambda: None
chat_mod.bridge.activate = lambda: None
for k, v in _st_saves.items():
    setattr(chat_mod.store, k, (lambda *a, **k: "r0") if k == "upsert_chat" else (lambda *a, **k: None))
try:
    _res = chat_mod.collect(max_n=10)
finally:
    for k, v in _saves.items():
        setattr(chat_mod, k, v)
    for k, v in _g_saves.items():
        setattr(chat_mod.guard, k, v)
    for k, v in _b_saves.items():
        setattr(chat_mod.bridge, k, v)
    for k, v in _st_saves.items():
        setattr(chat_mod.store, k, v)
_phases = [p for p, _ in _clicked]
_names = [n for _, n in _clicked]
check("collect 模拟「未读消失+全部重排」:未读优先且全员恰好一次、必终止",
      _phases == ["未读"] * 3 + ["全部"] * 3
      and sorted(_names) == sorted(f"HR{i}" for i in range(6))
      and len(_names) == len(set(_names)) == 6
      and len(_res) == 6)
check("collect 核对 .im-chat-header 姓名(panel_mismatch 保护)",
      ".im-chat-header__name" in ct and "panel_mismatch" in ct)
check("消息流只取 timeline-inner 直接子代(.im-message 嵌套重复坑)",
      ".im-main-panel__timeline-inner" in ct and ":scope > .im-message__time" in ct)
check("方向判据 = 气泡 --me 修饰符(2026-09-14 实证)",
      "im-message__bubble--me" in ct)
check("拒信词表先于草拟(2026-09-15 实操:婉拒被草拟成「很感兴趣」)",
      "REJECT_WORDS" in ct and "祝早日" in ct
      and chat_mod.draft_reply(["很遗憾岗位与你不是很匹配,祝早日找到心仪的工作"],
                               linked=True)[:2] == ("待人工", ""))
check("拟稿落消息单元格带 [草拟 HH:MM] 前缀(格式对齐 BOSS)",
      "[草拟 " in ct)
check("greet dry 只落「未发送(干跑)」/「失败」;真发成功走 board.mark_sent(不在源码硬编码已发送)",
      '"已发送"' not in gt and "mark_sent" in gt and "未发送(干跑)" in gt)
check("greet dry 按钮断言失败记「失败」并继续(不点击试探)",
      '"发送状态": "失败"' in gt and "continue" in gt)
check("greet dry 目标 = discovered 且话术为空(collect 已落未发送(干跑),不能按发送状态筛)",
      'j.get("stage") == "discovered"' in gt and "话术" in gt)

# 状态字典合法:chat.py 用到的回复状态都在 board.CHAT_STATUSES 内
sys.path.insert(0, str(SKILL / (cfg.get("board") or {}).get("path", "") / "scripts"))
import board as board_mod  # noqa: E402
for s in ("未回复", "草拟", "待人工"):
    check(f"回复状态「{s}」在 board.CHAT_STATUSES", s in board_mod.CHAT_STATUSES)
check("发送状态「未发送(干跑)」「失败」在 board.JOBS_STATUSES",
      "未发送(干跑)" in board_mod.JOBS_STATUSES and "失败" in board_mod.JOBS_STATUSES)

# 规则引擎单测(contact-policy 偏好化:高风险最优先,偏好只作用于「索要」类)
st, dr, wy = chat_mod.draft_reply(["您对薪资有什么期望吗"], linked=True)
check("薪资话题 → 待人工不草拟(偏好不覆盖)", st == "待人工" and not dr, f"{st}/{dr}")
st, dr, wy = chat_mod.draft_reply(["我想要一份你的简历,你是否同意?"], linked=True)
check("纯文字索要简历(无交换卡) → 待人工(原因=无交换卡)",
      st == "待人工" and not dr and "无交换卡" in wy, f"{st}/{wy}")
st, dr, wy = chat_mod.draft_reply(["方便留个微信吗"], linked=True)
check("索要联系方式 → 待人工不草拟", st == "待人工" and not dr, f"{st}/{dr}")
st, dr, wy = chat_mod.draft_reply(["您好,方便聊聊吗"], linked=True)
check("一般约聊 → 草拟模板", st == "草拟" and dr.startswith("您好"), f"{st}/{dr}")
st, dr, wy = chat_mod.draft_reply(["您好"], linked=False)
check("未关联岗位 → 未回复只采不回", st == "未回复" and not dr)

# ---- contact-policy 授予矩阵(勾选×匹配通过才动作草稿)----
_G = {"简历": True, "微信": True, "手机号": False}
st, dr, wy = chat_mod.draft_reply(["[索要简历卡] 我想要一份你的简历,你是否同意?"],
                                  linked=True, match_status="通过", grant=_G)
check("索要简历卡×勾选×匹配通过 → 动作草稿[同意简历-自动]",
      st == "草拟" and dr == "[同意简历-自动]", f"{st}/{dr}/{wy}")
st, dr, wy = chat_mod.draft_reply(["[索要简历卡] 我想要一份你的简历,你是否同意?"],
                                  linked=True, match_status="边缘", grant=_G)
check("索要简历卡×匹配边缘 → 待人工(原因含匹配)",
      st == "待人工" and not dr and "匹配" in wy, f"{st}/{wy}")
st, dr, wy = chat_mod.draft_reply(["[索要简历卡] 我想要一份你的简历,你是否同意?"],
                                  linked=True, match_status="通过",
                                  grant={"简历": False, "微信": False, "手机号": False})
check("索要简历卡×未勾选 → 待人工(原因=未勾选)",
      st == "待人工" and "未勾选" in wy, f"{st}/{wy}")
st, dr, wy = chat_mod.draft_reply(["方便留个手机号"], linked=True,
                                  match_status="通过", grant=_G)
check("索要手机号:未勾选 → 待人工(原因=未勾选)",
      st == "待人工" and "未勾选" in wy and "手机号" in wy, f"{st}/{wy}")
st, dr, wy = chat_mod.draft_reply(["方便留个微信"], linked=True,
                                  match_status="通过", grant=_G)
check("索要微信:勾选了也待人工(智联交换卡未勘测)",
      st == "待人工" and "未勘测" in wy, f"{st}/{wy}")
st, dr, wy = chat_mod.draft_reply(["期望薪资多少?我想要一份你的简历"],
                                  linked=True, match_status="通过", grant=_G)
check("高风险优先于授予偏好", st == "待人工" and not dr, f"{st}/{dr}")
check("同意钮选择器勘测实证(2026-09-15)且「拒绝」永不进标记/点击路径",
      'AGREE_BTN = ".im-msg-11__btn--agree"' in ct
      and "im-msg-11__btn--agree" in ct.split("AGREE_MARK_JS")[1][:900]
      and "--refuse" not in ct.split("AGREE_MARK_JS")[1][:900]
      and "--refuse" not in ct.split("AGREE_STATE_JS")[1][:700])
check("_exec_agree 发送现场复验(重读偏好+重查匹配,现场改档即时生效)",
      "复验不过" in ct
      and "_grant_policy()" in ct.split("def _exec_agree")[1].split("def _send_targets")[0])
check("_exec_agree 权威回读=新增我方177卡,回读不通过不记账",
      "cards177" in ct and "未记账" in ct.split("def _exec_agree")[1].split("def _send_targets")[0])
check("reply 取最后一条草拟行(动作稿可取代旧模板稿)",
      "findall" in ct.split("def reply")[1].split("def main")[0])
check("collect 每轮读一次人设授予偏好喂分类",
      "grant = _grant_policy()" in ct and "grant=grant" in ct)
_a1, _a2 = chat_mod.AGREE_STATE_JS, chat_mod.AGREE_MARK_JS
check("AGREE_STATE_JS/AGREE_MARK_JS 括号配平",
      _a1.count("(") == _a1.count(")") and _a1.count("{") == _a1.count("}")
      and _a2.count("(") == _a2.count(")") and _a2.count("{") == _a2.count("}"))

# merge_messages:每条一行带方向标记
cell = chat_mod.merge_messages([
    {"dir": "系统", "time": "08:27", "text": "该职位正在热招"},
    {"dir": "HR", "time": "", "text": "你好,欢迎投递简历"},
    {"dir": "我", "time": "6月29日 14:33", "text": "您好,请问还在招吗"},
])
check("merge_messages 每消息一行带 [HR]/[我]/[系统] 标记",
      "[系统] 该职位正在热招" in cell and "[HR] 你好" in cell
      and "[6月29日 14:33] [我] 您好" in cell and cell.count("\n") == 2, cell)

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

print("=== 11. 匹配规则接入(match-rules) ===")

check("collect 落账前逐岗人设 match-eval 判定",
      "match-eval" in cl and "_meval" in cl)
check("collect 落「匹配状态」+ 匹配理由追加命中原因",
      '"匹配状态"' in cl and ";匹配:" in cl)
check("collect --relabel 免浏览器重判存量", "--relabel" in cl)
check("send 目标筛选含 匹配状态==通过(边缘/空值不投)",
      gt.count('匹配状态") == "通过"') >= 1)
check("send 汇总边缘岗清单(edge_jobs 安全网)",
      "edge_jobs" in gt and "edges" in gt)
check("greet dry 同样只预演通过岗",
      gt.count('匹配状态") == "通过"') >= 2)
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
check("_gate_words 读人设宽门 v2(真档案 title_gate)",
      isinstance(_gw, list) and "产品经理" in _gw and "猎头顾问" in _gw, str(_gw)[:60])
check("_pending_sample_new 只收未读到 JD 的命中岗且去重",
      collect_mod._pending_sample_new([
          {"title": "新媒体运营", "company": "A公司", "detail_verified": True},
          {"title": "产品助理", "company": "B公司", "detail_verified": False},
          {"title": "产品助理", "company": "B公司"},
      ]) == [["产品助理", "B公司"]])
for _jn, _js in (("CAND_FIND_JS", collect_mod.CAND_FIND_JS % ('"测试公司"', '"4-6K"')),
                 ("MARK_IDX_JS", collect_mod.MARK_IDX_JS % 0),
                 ("PANEL_READ_JS", collect_mod.PANEL_READ_JS)):
    check(f"collect.{_jn} 括号配平(2026-09-15 两度 JS 截断教训)",
          all(_js.count(a) == _js.count(b) for a, b in (("(", ")"), ("{", "}"), ("[", "]"))))

print("=== 10. 真发联锁负向实测 + 多关键词轮换(multi-platform-realsend) ===")

import subprocess  # noqa: E402

_persona_tmp = os.path.join(_TMP, "persona")
os.makedirs(_persona_tmp, exist_ok=True)
with open(os.path.join(_persona_tmp, "profile.json"), "w", encoding="utf-8") as f:
    json.dump({"search_keywords": {"words": ["词A", "词B", "词C"], "source": "test",
                                   "confirmed": True, "note": ""}}, f, ensure_ascii=False)
os.environ["JOB_PERSONA_DIR"] = _persona_tmp   # persona 子进程经 env 继承,测试确定性

r1 = subprocess.run([sys.executable, str(SKILL / "scripts" / "greet.py"), "send", "--max", "1"],
                    capture_output=True, text=True, timeout=90)
check("mode=dry_run 时 greet send 被拒(联锁负向实测)",
      r1.returncode != 0 and "拒绝真发" in (r1.stderr + r1.stdout),
      (r1.stderr + r1.stdout)[:120])
r2 = subprocess.run([sys.executable, str(SKILL / "scripts" / "chat.py"), "reply", "--send"],
                    capture_output=True, text=True, timeout=90)
check("mode=dry_run 时 chat reply --send 被拒(联锁负向实测)",
      r2.returncode != 0 and "拒绝真发" in (r2.stderr + r2.stdout),
      (r2.stderr + r2.stdout)[:120])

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
st_ev = guard.rotation_mark_done("词C")
check("轮换终态落事件日志(_rot_log→meta rot_events)",
      any("词C" in (e.get("x") or "") for e in (guard._meta().get("rot_events") or [])))
check("greet dry --max 过 detail_sample_cap 压顶(config 上限)",
      "max_n = guard.detail_sample_cap(max_n)" in gt)
import greet as greet_mod  # noqa: E402  回归:send 依赖的模块级函数必须真实存在(2026-09-15 NameError 教训)
for _jsn in ("CARDS_JS", "PANEL_JS", "MODAL_JS"):
    _js = getattr(greet_mod, _jsn, "")
    check(f"greet.{_jsn} JS 括号配平(2026-09-15 两度 JS 截断教训)",
          _js and _js.count("{") == _js.count("}") and _js.count("(") == _js.count(")"))
check("greet send 依赖的辅助函数都存在(_word_of/_find_card/_click_card)",
      all(hasattr(greet_mod, n) for n in ("_word_of", "_find_card", "_click_card", "send")))
check("_word_of:来源搜索词优先,老记录回退 kw= 解析",
      greet_mod._word_of({"来源搜索词": "X"}) == "X"
      and greet_mod._word_of({"匹配理由": "kw=AI产品经理;本科"}) == "AI产品经理"
      and greet_mod._word_of({}) == "")
_left, _cap = guard.send_budget()
_cfg_cap = int(((guard._load_cfg_limits() or {}).get("daily_greeting")) or 10)
check("send_budget:上限默认10(config daily_greeting 可经用户授权调大)、计数不越界",
      _cap == _cfg_cap and _cap >= 10 and 0 <= _left <= _cap, f"{_left}/{_cap}(config={_cfg_cap})")
_n = guard.send_count(1)
check("send_count:计数累加且可回退", guard.send_count(-1) == _n - 1)

print()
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
      any("zhaopin.com" in h for h in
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
