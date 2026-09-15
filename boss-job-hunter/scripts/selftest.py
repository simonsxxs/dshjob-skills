#!/usr/bin/env python3
"""selftest.py —— guard / hunter_state 的断言测试(无框架)

跑法:python3 scripts/selftest.py
重点覆盖两类容易出错的地方:
  1. 误报 —— 正常页面不能被判成风控页(历史血泪点)
  2. 闸门 —— 限额、时段、长尾分布真的生效
"""

import json
import os
import random
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boss_parse as bp  # noqa: E402
import filter as flt  # noqa: E402
import guard  # noqa: E402
import hunter_state as hs  # noqa: E402

SKILL = Path(__file__).resolve().parent.parent

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"{'✓' if cond else '✗'} {name}" + (f"  → {detail}" if detail and not cond else ""))


print("=== 1. 页面判定:不能误报 ===")

# ⭐ 最关键的一条:正常列表页 URL 自带 _security_check,绝不能判成风控
url_ok = "https://www.zhipin.com/web/geek/jobs?_security_check=1_1789134080066"
r = guard.check_page(url_ok, "首页 职位 公司 徐州 立即沟通 职位描述")
check("正常页(_security_check)判为 ok", r["verdict"] == "ok", r)
check("正常页只记录不阻断", any("_security_check" in n for n in r.get("notes", [])), r)

# 已登录的正常页
r = guard.check_page(url_ok, "我要招聘 我要找工作 张先生 简历 消息 立即沟通")
check("已登录正常页判为 ok", r["verdict"] == "ok", r)

print("=== 2. 页面判定:该拦的要拦 ===")

r = guard.check_page("https://www.zhipin.com/web/passport/zp/verify.html", "请完成安全验证")
check("真实验证页 URL 判为 security", r["verdict"] == "security", r)

r = guard.check_page("https://www.zhipin.com/web/geek/jobs", "请拖动滑块完成验证")
check("文本「拖动滑块」判为 security", r["verdict"] == "security", r)

r = guard.check_page("https://www.zhipin.com/web/geek/jobs", "您的账户存在异常行为,已暂时被限制访问")
check("真实限制页原文判为 ban", r["verdict"] == "ban", r)

r = guard.check_page("https://www.zhipin.com/web/geek/jobs", "该账号已被冻结,永久封禁")
check("封禁强特征判为 ban", r["verdict"] == "ban", r)

print("=== 3. 弱特征:防误报(第二关键) ===")

# 未登录 + 岗位详情里正常出现"银行卡冻结" → 只能算掉线,不能算封号
r = guard.check_page(url_ok, "登录/注册  岗位职责:负责银行渠道pos机推广,处理银行卡冻结问题")
check("未登录+「冻结」不判 ban,只判 offline", r["verdict"] == "offline", r)

# 同样含"冻结",但已登录 → 完全正常
r = guard.check_page(url_ok, "我要找工作 张先生 岗位职责:处理银行卡冻结问题")
check("已登录+「冻结」判为 ok", r["verdict"] == "ok", r)

# 真掉线且带异常行为字样 → 才升级为 ban
r = guard.check_page(url_ok, "登录/注册 检测到异常行为,请重新登录")
check("掉线+「异常行为」升级为 ban", r["verdict"] == "ban", r)

print("=== 4. 限额 ===")

# 断言绑「机制」而不是绑「数字」:硬顶的数值本身可配置(2026-09-11 用户要求提到 2000),
# 但"超过硬顶一定被压回硬顶"这个机制必须永远成立。
_hard = guard.LIMITS["cards_hard"]
check(f"超硬顶的配置被压回硬顶({_hard})", guard.effective_limit("cards", _hard + 1000) == _hard,
      guard.effective_limit("cards", _hard + 1000))
check("浏览默认值 = LIMITS 里的 cards", guard.effective_limit("cards") == guard.LIMITS["cards"],
      f"生效 {guard.effective_limit('cards')} / LIMITS {guard.LIMITS['cards']}")
check("打招呼上限 = LIMITS 里的 greets", guard.effective_limit("greets") == guard.LIMITS["greets"])
check("浏览与打招呼不共用额度", guard.effective_limit("cards") != guard.effective_limit("greets"))

# 2026-09-11 修的坑:gate 曾经不读 config.json,改 config 无效。这里钉死"config 就是真源"。
_cfg = json.loads((SKILL / "config.json").read_text(encoding="utf-8"))
check("gate 限额真的读 config.json(改 config 必须生效)",
      guard.LIMITS["cards"] == _cfg["limits"]["daily_browse"]
      and guard.LIMITS["cards_hard"] == _cfg["limits"]["daily_browse_hard_cap"]
      and guard.LIMITS["greets"] == _cfg["limits"]["daily_greeting"],
      f"LIMITS={guard.LIMITS['cards']}/{guard.LIMITS['cards_hard']}/{guard.LIMITS['greets']} "
      f"config={_cfg['limits']['daily_browse']}/{_cfg['limits']['daily_browse_hard_cap']}/{_cfg['limits']['daily_greeting']}")

print("=== 5. 时段闸门 ===")

ok3, why3 = guard.check_hours(datetime(2026, 9, 11, 3, 0))
check("凌晨 3 点拒绝启动", not ok3, why3)
ok23, _ = guard.check_hours(datetime(2026, 9, 11, 23, 0))
check("晚上 23 点允许启动", ok23)
ok13, _ = guard.check_hours(datetime(2026, 9, 11, 13, 0))
check("下午 13 点允许启动", ok13)
ok7, _ = guard.check_hours(datetime(2026, 9, 11, 7, 0))
check("7:00 整允许启动", ok7)

print("=== 6. 长尾间隔分布 ===")

random.seed(42)
samples = [guard.human_delay("card") for _ in range(3000)]
lo, hi = guard.DELAYS["card"]
check(f"全部 >= 下限 {lo}", min(samples) >= lo, min(samples))
check(f"存在超长尾(> 上限 {hi})", max(samples) > hi, max(samples))
check("中位数贴近下限(偏态)", sorted(samples)[1500] < (lo + hi) / 2, sorted(samples)[1500])
check("不是常量(有抖动)", len(set(samples)) > 100, len(set(samples)))
slow = [guard.human_delay("card", slow=True) for _ in range(3000)]
check("低速模式整体放大", min(slow) >= lo, min(slow))
check("打招呼间隔明显长于浏览",
      guard.DELAYS["greet"][0] > guard.DELAYS["card"][1],
      f"{guard.DELAYS['greet']} vs {guard.DELAYS['card']}")

print("=== 7. 队列与城市编码 ===")

os.environ["BOSS_STATE_DIR"] = "/tmp/boss-selftest-state"
hs.STATE_DIR = "/tmp/boss-selftest-state"
hs.STATE_PATH = os.path.join(hs.STATE_DIR, "state.json")

q, skipped = hs.build_queue(["前端开发"], ["北京", "上海", "不存在的城市"])
check("两城生成两条任务", len(q) == 2, q)
check("不存在的城市被报出且不静默", skipped == ["不存在的城市"], skipped)
check("北京编码正确", q[0]["code"] == "101010100", q[0])
check("上海编码正确", q[1]["code"] == "101020100", q[1])

print("=== 8. 配置指纹与断点 ===")

fp1 = hs.fingerprint(q, ["Vue", "React"])
fp2 = hs.fingerprint(list(reversed(q)), ["React", "Vue"])
check("指纹与顺序无关", fp1 == fp2, f"{fp1} vs {fp2}")
check("命中词变了指纹就变", hs.fingerprint(q, ["Vue"]) != fp1)

hs.save(dict(hs.EMPTY, status="idle", fp=fp1, queue=q, index=1, taskProcessed=7,
             matchWords=["Vue", "React"], daily={"date": hs.today(), "cards": 0, "greets": 0}))
check("配置一致时能找到断点", hs.find_checkpoint(fp1) is not None)
check("配置变了不续跑", hs.find_checkpoint("其它指纹") is None)
hs.save(dict(hs.EMPTY, status="done", fp=fp1, queue=q, index=1, taskProcessed=7))
check("已跑完的不续跑", hs.find_checkpoint(fp1) is None)
hs.save(dict(hs.EMPTY, status="idle", fp=fp1, queue=q, index=0, taskProcessed=0))
check("没进度等于重跑,不续", hs.find_checkpoint(fp1) is None)

print("=== 9. 去重 ===")

hs.save(dict(hs.EMPTY, daily={"date": hs.today(), "cards": 0, "greets": 0}))
hs.mark_seen("某公司", "前端开发")
check("标记后可查到", hs.is_seen("某公司", "前端开发"))
check("未标记的查不到", not hs.is_seen("另一家", "后端"))

print("=== 10. 登录闸门判据(wait_login) ===")

import wait_login as wl  # noqa: E402

check("已登录页判为已登录", wl.is_logged_in({"loggedIn": True}))
check("未登录页判为未登录", not wl.is_logged_in({"loggedIn": False}))

# ⭐ 最关键的一条:登录页本身没有 .user-nav。若只看「导航栏不含登录/注册」,
#    登录页会被误判成"已登录"直接放行 —— 那等于让 skill 在未登录状态往下跑。
login_page = {"loggedIn": False, "onLoginPage": True, "navHasLogin": False}
check("登录页不能被判成已登录", not wl.is_logged_in(login_page))
check("登录页说明文字点明在登录页", "登录页" in wl.describe(login_page), wl.describe(login_page))

check("读不到页面时保守判为未登录", not wl.is_logged_in(None))
check("读不到页面时说明文字不为空", bool(wl.describe(None)))

jobs_logged_out = {"loggedIn": False, "onLoginPage": False, "navHasLogin": True}
check("职位页未登录的说明含「登录/注册」",
      "登录/注册" in wl.describe(jobs_logged_out), wl.describe(jobs_logged_out))

# 静态检查判据源码:防止以后有人"优化"掉组合条件,把误判的逻辑又放回去
probe_src = wl.PROBE_JS
check("判据含登录页排除条件", "onLoginPage" in probe_src)
check("判据含导航栏登录标记检查", "登录/注册" in probe_src)
check("判据是「非登录页 AND 无登录标记」的合取",
      "!onLoginPage && !navHasLogin" in probe_src)

print("=== 11. 薪资字体反爬解码(boss_parse) ===")

import boss_parse as bp  # noqa: E402

# ⭐ 最关键的一条:薪资是 PUA 私有区字符,不解码就会把乱码写进飞书表
s_812 = chr(0xE039) + "-" + chr(0xE032) + chr(0xE033) + "K"
check("实测样本(57401.45.57394.57395.75)解出 8-12K",
      bp.decode_salary(s_812) == "8-12K", bp.decode_salary(s_812))

s_1015 = chr(0xE032) + chr(0xE031) + "-" + chr(0xE032) + chr(0xE036) + "K"
check("实测样本(57394.57393.45...)解出 10-15K",
      bp.decode_salary(s_1015) == "10-15K", bp.decode_salary(s_1015))

# 非 PUA 字符必须原样保留(·、K、薪 都是正常字符,别顺手改坏)
# 注意:实测输出里的码位是**十进制** —— 183='·'(0xB7)、34218='薪'(0x85AA)
s_mix = chr(0xE031) + "-" + chr(0xE031) + "K" + chr(183) + chr(0xE031) + chr(34218)
check("非 PUA 字符(·、薪)原样保留",
      "·" in bp.decode_salary(s_mix) and "薪" in bp.decode_salary(s_mix),
      bp.decode_salary(s_mix))

check("普通文本薪资不受影响", bp.decode_salary("面议") == "面议")
check("空值安全", bp.decode_salary("") == "" and bp.decode_salary(None) == "")

# 未知 PUA 必须显式暴露,不能静默产出一个"看着像工资"的错数字
check("未知私有区字符标成问号", "?" in bp.decode_salary(chr(0xE901)))
check("未知私有区字符能被检出", bp.unknown_pua(chr(0xE901)) == [0xE901])
check("已知私有区字符不算异常", bp.unknown_pua(s_812) == [])

check("从 href 取岗位 ID",
      bp.job_id_from_href("/job_detail/73be6e373ae90f4a0nJ43N--E1tV.html")
      == "73be6e373ae90f4a0nJ43N--E1tV")
check("href 带查询串也能取到 ID", bp.job_id_from_href("/job_detail/abc.html?x=1") == "abc")
check("从 ka 取岗位 ID", bp.job_id_from_ka("cpc_job_list_chat_abc123") == "abc123")

bad_rows = bp.normalize_cards([{"title": "T", "salary_raw": chr(0xE901),
                                "company": "C", "href": "/job_detail/x.html", "tags": []}])
check("normalize 标出薪资异常", bad_rows[0]["salary_bad"] is True
      and bad_rows[0]["job_id"] == "x", bad_rows[0])
ok_rows = bp.normalize_cards([{"title": "T", "salary_raw": s_812,
                               "company": "C", "href": "/job_detail/y.html", "tags": []}])
check("normalize 正常薪资不报警", ok_rows[0]["salary_bad"] is False
      and ok_rows[0]["salary"] == "8-12K", ok_rows[0])

u = bp.search_url("前端", "101190801")
check("搜索 URL 含 query 与 city", "query=" in u and "city=101190801" in u, u)
check("中文关键词被 URL 编码", "%E5%89%8D%E7%AB%AF" in u, u)
check("去重键是「公司|岗位」", bp.dedup_key("A", "B") == "A|B")

check("从标签取经验要求", bp.parse_experience(["5-10年", "大专"]) == "5-10年")
check("从标签取学历要求", bp.parse_education(["5-10年", "本科"]) == "本科")

print()
print("--- 打招呼链路(2026-09-11 实测结构) ---")

# bridge.py 里打招呼/聊天相关的实现约定
bd_src = (SKILL / "scripts" / "bridge.py").read_text(encoding="utf-8")
check("bridge 防串页闸门(2026-09-15 用户指令:绝不动用户自己的标签;读写/点击前确保自家平台标签,拉不回整轮停)",
      "def ensure_own_tab" in bd_src
      and "zhipin.com" in (SKILL / "config.json").read_text(encoding="utf-8"))
check("chat_last 按 i.message-status 过滤(防 PK 卡片误判)",
      "querySelector('i.message-status')" in bd_src and "systemCards" in bd_src)
check("chat_last 区分我方/对方消息",
      "item-myself" in bd_src and "item-friend" in bd_src)
check("type_text 用 CDP Input.insertText(contenteditable 不能用 fill)",
      "Input.insertText" in bd_src and "contenteditable" in bd_src)
check("type_text 先真实点击聚焦再写入",
      "Input.dispatchMouseEvent" in bd_src and "time.sleep(random.uniform(0.04" in bd_src)
check("写入分段(防内容风控)", "for i in range(0, len(text), step)" in bd_src)
check("clear_input 用 execCommand 触发原生 input 事件",
      "execCommand('selectAll')" in bd_src and "execCommand('delete')" in bd_src)

# 配置项必须存在
cfg = json.loads((SKILL / "config.json").read_text(encoding="utf-8"))
check("config 有 greet_mode", cfg.get("greet_mode") in ("button_only", "full"),
      cfg.get("greet_mode"))
check("config 默认仍是 dry_run", cfg.get("mode") == "dry_run", cfg.get("mode"))
check("config 记录了预设招呼语原文",
      isinstance(cfg.get("greeting_preset_text"), str)
      and len(cfg["greeting_preset_text"]) > 10)

# 文档必须写清"招呼语不可定制"这个硬事实,否则以后会被误汇报
sk_src = (SKILL / "SKILL.md").read_text(encoding="utf-8")
check("SKILL.md 写明「立即沟通」= 直接发送预设招呼语",
      "已向BOSS发送消息" in sk_src)
check("SKILL.md 写明招呼语内容不可逐条定制",
      "不能逐条定制" in sk_src or "内容不归我们管" in sk_src)
check("SKILL.md 有 greet-boss-dialog 判据",
      "greet-boss-dialog" in sk_src)
check("SKILL.md 要求按 i.message-status 过滤",
      "i.message-status" in sk_src)
check("SKILL.md 明确「点了按钮」≠「发了定制话术」",
      "不要把「点了按钮」汇报成「发了定制话术」" in sk_src
      or "绝不能汇报成" in sk_src)

geek_src = (SKILL / "references" / "boss-geek.md").read_text(encoding="utf-8")
check("知识文件含 greet-boss-dialog 结构", "greet-boss-dialog" in geek_src)
check("知识文件记录了 PK 卡片伪装成对方消息的坑",
      "伪装" in geek_src and "message-status" in geek_src)
check("知识文件记了输入框是 contenteditable",
      "chat-input" in geek_src and "contenteditable" in geek_src)

print()
print("--- CDP 真实事件(2026-09-11 对照实验坐实) ---")

cdp_src = (SKILL / "references" / "real-click-cdp.md").read_text(encoding="utf-8")
check("CDP 文档记录了 true/false 对照实验",
      "true" in cdp_src and "false" in cdp_src and "对照" in cdp_src)
check("CDP 文档写明 read-trusted 返回 null 先怀疑导航",
      "先怀疑目标元素触发了导航" in cdp_src or "先怀疑导航" in cdp_src)
check("SKILL.md 有「点击一律用 real-click」技术底座",
      "点击一律用 `real-click`" in sk_src)
check("SKILL.md 提醒不要把 real-click 换回 click",
      "不要把 `real-click` 换回 `click`" in sk_src)

print()
print("--- 补发 replay(错误 13,2026-09-12 早上实录) ---")

rp = (SKILL / "scripts" / "replay.py")
rp_src = rp.read_text(encoding="utf-8") if rp.exists() else ""
check("replay.py 存在且按城市导航(错误 13-1:必须在目标城市列表里找卡)",
      "search_url(query, code)" in rp_src and 'must=code' in rp_src.replace(' ', ''))
check("replay.py 先 try select、失败再导航(错误 13-2:顺序不能反)",
      "except SystemExit" in rp_src and "new_tab=False" in rp_src)
check("replay.py 发送判据与 greet 一致(弹窗 OK 才算成功,只点留在此页)",
      "DIALOG_OK_TEXT" in rp_src and "close_dialog" in rp_src)
check("replay.py 发送前查额度与风控",
      "check_page" in rp_src and "effective_limit" in rp_src)
check("SKILL.md 写明遮挡时真实输入全灭须用户切 Chrome 到最前(错误 13-3)",
      "请用户手动把 Chrome 切到最前" in sk_src)
check("SKILL.md 写明 mark_sent 旧值不许重发(错误 13 补账规矩)",
      "不要重发" in sk_src)
check("SKILL.md 有 6.2 补发用法段",
      "6.2 补发 `replay.py`" in sk_src)

print()
print("--- 无限滚动(无分页) ---")

check("scroll_load 用分步滚动,步长有界",
      "window.scrollBy(0,%d)" in bd_src and "random.randint(*step)" in bd_src)
check("scroll_load 间隔随机(不做成定时器指纹)",
      "random.uniform(0.7, 1.6)" in bd_src)
check("scroll_load 读滚动位置(不能只看卡片数判到底)",
      "window.scrollY" in bd_src and "documentElement.scrollHeight" in bd_src)
check("scroll_load 以「滚不动 + 不涨卡」为判据",
      "if moved or grew:" in bd_src)
# 2026-09-11 实测 bug #2:旧判据(滚不动+不涨卡,连续 2 轮,等 1.5~2.5s)
# 在「AI产品经理@徐州」上仍在 150 张处误报 at_bottom —— 实测总量 300 张,漏采一半。
# 修法三条:必须贴到真实底部 / 等待时间加长 / 连续 3 轮才判死。
check("scroll_load 判到底前先补一次贴底(懒加载靠 IntersectionObserver)",
      "scrollTo(0,document.documentElement.scrollHeight)" in bd_src)
check("scroll_load 等待 ≥2.5s(旧版 1.5~2.5s 实测不够)",
      "random.uniform(2.5, 4.0)" in bd_src)
check("scroll_load 要求连续多轮稳定才判到底",
      "stable >= stable_rounds" in bd_src and "stable_rounds=3" in bd_src)
check("scroll_load 默认轮数够覆盖长列表(≥100 轮)",
      "max_rounds=120" in bd_src)
# 反例:旧接口 max_rounds=8 —— 在 4.7 万像素高的列表上只够滚 5%,是漏采的直接原因
check("scroll_load 轮数默认值没有被改回 8", "max_rounds=8)" not in bd_src)
check("scroll_load 暴露 at_bottom 供调用方判断是否采完",
      '"at_bottom": at_bottom' in bd_src)
check("有 scroll-probe 诊断命令(报列表真实总量)",
      "scroll_to_bottom_probe" in bd_src and "scroll-probe" in bd_src)
# 2026-09-11 真踩到:改完留下两份 scroll_load 定义,后定义的旧版悄悄生效,
# 自测全绿但实际跑的还是坏逻辑。这条断言就是防这个的。
check("scroll_load 只有一个定义(重复定义会让旧版悄悄生效)",
      bd_src.count("def scroll_load") == 1, bd_src.count("def scroll_load"))
check("_scroll_state 只有一个定义", bd_src.count("def _scroll_state") == 1,
      bd_src.count("def _scroll_state"))
check("知识文件记录了无限滚动与加载指示器",
      "无限滚动" in geek_src and "loading-wait" in geek_src)
check("知识文件写明没有分页控件",
      "没有任何分页控件" in geek_src)
check("知识文件提醒滚动消耗浏览额度",
      "滚动加载会消耗浏览额度" in geek_src)

print()
print("=== 14. 详情采集:JD 正文 + 工作地址 ===")

# ⭐ 2026-09-11 实测:卡片上只有「区域」(徐州·贾汪区),完整地址和 JD 都在右侧详情面板
bp_src = (SKILL / "scripts" / "boss_parse.py").read_text(encoding="utf-8")
check("详情提取器存在且读详情面板",
      "DETAIL_EXTRACT_JS" in bp_src and "job-detail-box" in bp_src)
check("JD 取 p.desc", "job-detail-body p.desc" in bp_src)
check("地址取 .job-address-desc", "job-address-desc" in bp_src)
check("详情同时带标题/薪资用于核对切没切过去",
      "job-detail-header .job-name" in bp_src and "salary_raw" in bp_src)
check("bridge.py 有 detail 命令暴露详情读取",
      "def fetch_detail" in bd_src and '"detail"' in bd_src)

# 详情归一:兼容字形必须被折掉
d_raw = {"ok": True, "title": "ai\u4ea7\u54c1\u7ecf\u7406",
         "salary_raw": chr(0xE032) + chr(0xE031) + "K",
         "jd": "\u5c97\u4f4d\u804c\u8d23:\u719f\u6089\u4eba\u2f2f\u667a\u80fd",
         "address": "\u5f90\u5dde\u8d3e\u6c6a\u533a\u5f90\u5dde\u6dee\u6d77\u73af\u7403\u6e2f\u91d1\u5ea7A"}
d = bp.normalize_detail(d_raw)
check("详情归一:JD 里的康熙部首被折回正字", "\u4eba\u5de5" in d["jd"] and "\u2f2f" not in d["jd"],
      d["jd"])
check("详情归一:地址保留", d["address"].startswith("\u5f90\u5dde"), d["address"])
check("详情归一:薪资过 PUA 解码", d["salary"] == "10K", d["salary"])
check("详情读取失败时明确报错而不是返回空 JD",
      bp.normalize_detail({"ok": False, "reason": "no-detail-box"})["ok"] is False)
check("详情读取返回 None 时不炸",
      bp.normalize_detail(None)["ok"] is False)

# ⭐ 详情面板读的是"当前选中"那条 —— 不核对就会把 JD 张冠李戴,比取不到更糟
check("有 same_job 用于核对面板是否真的切过去了", bp.same_job("AI\u4ea7\u54c1\u7ecf\u7406",
                                                      " ai \u4ea7\u54c1\u7ecf\u7406 ") is True)
check("same_job 不会把不同岗位判成同一个",
      bp.same_job("\u4ea7\u54c1\u7ecf\u7406", "\u4ea7\u54c1\u8fd0\u8425") is False)
check("same_job 对空值保守返回 False", bp.same_job("", "") is False)

# 点卡片的安全取点:中心会踩到标题链接
check("card-click 存在(点卡片专用)", "def card_click" in bd_src or "card-click" in bd_src)
check("card-click 默认取 footer 空白中段,避开标题链接",
      "default=0.55" in bd_src and "default=0.85" in bd_src)
check("element_pos 支持按比例取点", "fx=0.5, fy=0.5" in bd_src and "r.width*%s" in bd_src)
check("SKILL.md 警告 card-click 不能换成 real-click 点卡片",
      "card-click" in sk_src and "整页跳到职位详情" in sk_src)

print()
print("=== 15. 兼容字形反爬(落库文本必须先折) ===")

# ⭐ 2026-09-11 实测:JD 里「人工」「应用」实际存的是康熙部首 U+2F2F / U+2F64。
# 字形一样、码位不同 —— 落库后看着对,搜索和复制都搜不到。
check("fold_compat 折康熙部首回正字",
      bp.fold_compat("\u4eba\u2f2f\u5e94\u2f64") == "\u4eba\u5de5\u5e94\u7528",
      bp.fold_compat("\u4eba\u2f2f\u5e94\u2f64"))
check("fold_compat 对正常中文无副作用",
      bp.fold_compat("\u6b63\u5e38\u4e2d\u6587") == "\u6b63\u5e38\u4e2d\u6587")
# 反例:整段 NFKC 会把全角标点压成半角,排版全乱 —— 所以只折兼容区
check("fold_compat 不动全角标点(没被误做成整段 NFKC)",
      bp.fold_compat("\u6d4b\u8bd5\uff1a\uff08\u62ec\u53f7\uff09") == "\u6d4b\u8bd5\uff1a\uff08\u62ec\u53f7\uff09")
check("compat_chars 能报出被折的字符(可核查)",
      bp.compat_chars("\u4eba\u2f2f\u5de5") == ["\u2f2f"])
check("列表卡片文本也过 fold_compat",
      bp.normalize_cards([{"title": "\u4eba\u2f2f", "company": "\u5e94\u2f64",
                           "href": "/job_detail/z.html", "tags": []}])[0]["title"] == "\u4eba\u5de5")
check("SKILL.md 说明不要整段上 NFKC", "NFKC" in sk_src and "\u5168\u89d2\u6807\u70b9" in sk_src)

print()
print("=== 16. 标签页选择(别把命令打到飞书页/聊天页上) ===")

# 2026-09-11 踩到两次,同一个病根:写飞书时另开了飞书标签页 → evaluate 全打到飞书页,
# 采岗位读到 0 张卡却不报错;后来同时开着列表页 + 聊天页 → `tab zhipin.com`
# 在两者之间交替(实测 chat→jobs→chat→jobs→chat),一半概率选错页。
# 所以:① 选页用完整路由片段 + 回读校验 ② 脚本自己选页,不依赖调用方。
check("bridge.py 有 tab 命令", "def select_tab" in bd_src and "find_tab" in bd_src)
check("bridge.py 有 tab-jobs / tab-chat 自愈选页命令",
      "def select_known_tab" in bd_src and '"tab-jobs"' in bd_src and '"tab-chat"' in bd_src)
check("选页后回读 location.href 校验(不信 find_tab 的返回值)",
      "cur = page_url()" in bd_src and "if fragment in now" in bd_src
      and "for i in range(1, tries + 1)" in bd_src)
check("选页用域名、校验用路径(路径当 url 入参会 no tab matching)",
      'call("find_tab", {"url": host})' in bd_src
      and 'JOBS_TAB = "/web/geek/jobs"' in bd_src
      and 'CHAT_TAB = "/web/geek/chat"' in bd_src)
# greet.py / enrich.py 的源码变量在本文件更后面才加载,这里就地读一次
_gt_early = (SKILL / "scripts" / "greet.py").read_text(encoding="utf-8")
_en_early = (SKILL / "scripts" / "enrich.py").read_text(encoding="utf-8")
check("greet.py 自己选列表页,不依赖调用方",
      "bridge.select_known_tab(bridge.JOBS_TAB" in _gt_early)
check("enrich.py 自己选列表页,不依赖调用方",
      "bridge.select_known_tab(bridge.JOBS_TAB" in _en_early)
check("SKILL.md 要求每段开头先 tab-jobs 选页",
      "bridge.py tab-jobs" in sk_src)
check("SKILL.md 不再教人用有歧义的 tab zhipin.com",
      "bridge.py tab zhipin.com` 切回去" not in sk_src
      and "bridge.py tab zhipin.com            先显式" not in sk_src)
check("SKILL.md 记录了「0 张卡先怀疑选错页」",
      "先怀疑**选错了标签页**" in sk_src)
check("SKILL.md 记录了 find_tab 在多个同域标签页间交替",
      "chat → jobs → chat" in sk_src or "来回交替" in sk_src)
check("SKILL.md 记录了「读到 0 张卡却不报错」这个坑",
      "0 张卡却不报错" in sk_src)

print()
print("=== 18. 飞书读写命令的正确姿势 ===")

# 2026-09-11 两次踩到:record-list 不认 --page-size(报 unknown_flag);
# 且 --format json 的返回是 data.data + data.fields + data.record_id_list,
# 照原生 API 写 data.items 会解析到 0 条,还以为表是空的。
check("SKILL.md 写明 record-list 用 --limit 而非 --page-size",
      "--limit 100 --format json" in sk_src and "--page-size" in sk_src)
check("SKILL.md 写明 json 返回结构是 data.data/fields/record_id_list",
      "data.record_id_list" in sk_src and "没有 `data.items`" in sk_src)
check("SKILL.md 要求换口径重写前先删干净旧记录",
      "先清场" in sk_src and "record-batch-create" in sk_src)
check("SKILL.md 提醒公司名可能被 BOSS 截断成省略号",
      "省略号" in sk_src and "boss-info" in sk_src)

print()
print("=== 19. 列的显示顺序 & skill 装在哪 ===")

# 2026-09-11 用户明确提过:新字段默认被追加到最后一列,位置不符合阅读逻辑。
# 视图的 visible_fields 同时控制显示与顺序;漏掉的字段会被隐藏,必须写全。
check("SKILL.md 写明 12 列的显示顺序",
      "岗位 → 公司 → 薪资 → 城市 → 地址 → 匹配理由" in sk_src)
check("SKILL.md 给出 view-set-visible-fields 改列序的命令",
      "view-set-visible-fields" in sk_src and "vewyizvXJK" in sk_src)
check("SKILL.md 提醒 visible_fields 会隐藏未列出的字段,必须写全",
      "会被隐藏" in sk_src and "全部 12 个都列上" in sk_src)
check("SKILL.md 标明本 skill 是项目级、命令用相对路径",
      "项目级" in sk_src and "python3 scripts/" in sk_src and "不要把绝对路径散落到命令里" in sk_src)
check("SKILL.md 不再写死用户级路径(已迁项目级)",
      "cd ~/.workbuddy/skills/boss-job-hunter" not in sk_src)

print()
print("=== 20. 用户点过名的四类错,必须固化在 SKILL.md 里 ===")

# 这四条是用户在真实使用中点出来的,不是理论风险。每条都要能在 SKILL.md 里找到明文规矩。
check("SKILL.md 有「已犯过的错」自查章节",
      "已犯过的错" in sk_src and "不许重犯" in sk_src)
check("① 新字段必须排到该在的位置,不能留最后一列",
      "新建字段默认追加到最后一列" in sk_src
      and "`+field-create` 之后" in sk_src and "必须紧跟一次列序调整" in sk_src)
check("② 采到的字段要真的落表,不能只留本地文件",
      "为什么没有更新到飞书" in sk_src and "不是交付物" in sk_src)
check("③ 本 skill 是项目级的,不往用户级装、也不许两份并存",
      "不往用户级装" in sk_src and "两份并存比装错更糟" in sk_src)
check("④ 只有标题级结果时要说明,不能说成结论",
      "这只是标题预筛" in sk_src)
check("第 4 步有收工自查表(含列顺序回读)",
      "第 4 步收工自查" in sk_src and "列顺序**对" in sk_src)
check("SKILL.md 提醒 ok:true 不等于数据对了",
      "不说明**数据对了**" in sk_src)
check("⑤「看一眼」不要用 real-click", "它就是真实点击" in sk_src)
check("⑥ 提醒发完招呼按钮变「继续沟通」、点它会走",
      "继续沟通" in sk_src and "离开列表页" in sk_src)
check("⑦ 列表页丢了要按顺序恢复,且目标序号会变",
      "列表页丢了要按固定顺序恢复" in sk_src
      and "目标序号会变" in sk_src
      and "首屏那 15 张也要记账" in sk_src)

print()
print("=== 13. 筛选规则(filter) ===")

# 2026-09-11 实测:这四条规则各踩过一次,不守住会静默漏岗/混入噪声
g = flt.parse_match("AI|人工智能,产品经理|产品助理")
check("match 解析:逗号为且、竖线为或",
      g == [["AI", "人工智能"], ["产品经理", "产品助理"]], str(g))

# ⭐ BOSS 标题里 AI 的大小写三种写法同时存在,只按大写匹配会漏掉约三成
check("小写 ai 也命中(大小写归一)",
      flt.match_title("ai产品经理", g, [])[0] is True)
check("大小写混合 Ai 也命中",
      flt.match_title("Ai产品运营", flt.parse_match("AI,产品运营"), [])[0] is True)

check("只满足一组不算命中(且语义)",
      flt.match_title("AI训练师", g, [])[0] is False)
check("排除词在标题层面生效",
      flt.match_title("AI产品经理实习", g, ["实习"])[0] is False)

# 时薪/日薪岗标题里常不写"兼职",靠计薪方式识别
check("时薪岗无条件剔除",
      flt.match_title("AI产品运营", flt.parse_match("AI,产品运营"), [], "20-30元/时")[0] is False)
check("日薪岗无条件剔除",
      flt.match_title("AI产品运营", flt.parse_match("AI,产品运营"), [], "120-240元/天")[0] is False)
check("正常月薪岗不被时薪规则误伤",
      flt.match_title("AI产品运营", flt.parse_match("AI,产品运营"), [], "15-30K·13薪")[0] is True)

check("命中的证据词被记录下来(便于人工复核筛选准不准)",
      flt.match_title("AI产品经理", g, [])[1] == ["AI", "产品经理"],
      str(flt.match_title("AI产品经理", g, [])))

print()
print("=== 17. 详情补采步骤(enrich.py) ===")

en_src = (SKILL / "scripts" / "enrich.py").read_text(encoding="utf-8")
check("enrich.py 存在且被 SKILL.md 引用",
      "enrich.py" in en_src and "scripts/enrich.py" in sk_src)
check("enrich 点卡片用 card_click 的安全取点(fx/fy),不用正中心",
      "fx=0.55, fy=0.85" in en_src)
check("enrich 读详情后核对标题(same_job)", "same_job" in en_src)
check("enrich 核对不过会重试", "VERIFY_RETRY" in en_src and "for attempt in range" in en_src)
# ⭐ 最关键的:核不过必须显式报出来,不能静默收下 —— 那种记录的 JD 是别人的
check("enrich 明确报出 verified:false 不算采集成功",
      '"verified": verified' in en_src and "张冠李戴" in en_src)
check("enrich 每条都记浏览额度", 'guard.count("cards")' in en_src)
check("enrich 额度超了停下来而不是硬冲", 'raise SystemExit' in en_src and "exceeded" in en_src)
check("enrich 套用长尾间隔", 'guard.human_delay("card")' in en_src)
check("enrich 按 DOM 序号升序点击(像真人从上往下看)", 'todo.sort(key=lambda x: x["_idx"])' in en_src)
check("enrich 复用 filter 的规则,不另发明一套", "flt.match_title" in en_src)
# ⭐ 2026-09-11 补的缺口:旧版不读也不写 hunter_state.seen,跨轮重跑会把同一批
# 岗位**重复点开一遍** —— 点卡片 = 一次浏览额度,重复点就是白烧额度。
check("enrich 点开前先查 seen,已处理过的不重复点",
      "import hunter_state" in en_src and "hs.is_seen(" in en_src)
check("enrich 只有核对通过才记账(存疑的不记,免挡住重采)",
      "if verified:" in en_src and "hs.mark_seen(" in en_src)
check("enrich 留 --force 出口可强制重采", '"--force"' in en_src and "force=args.force" in en_src)
check("enrich 报出跳过了几条(不静默少采)",
      "skipped_seen" in en_src and "不消耗浏览额度" in en_src)
check("SKILL.md 写明了 seen 去重与 --force", "seen" in sk_src and "--force" in sk_src)
print()
print("=== 18. 打招呼步骤(greet.py,路径 A) ===")

gt_src = (SKILL / "scripts" / "greet.py").read_text(encoding="utf-8")
check("greet.py 存在且被 SKILL.md 引用",
      "greet.py" in gt_src and "scripts/greet.py" in sk_src)
# ⭐ 默认必须"只看不点":真发要显式 --send,而且还得状态里 greetMode=auto
check("greet 默认是侦察模式(不加 --send 不发)",
      '"--send", action="store_true"' in gt_src and "if not send:" in gt_src)
check("greet 真发前要求 greetMode=auto(不自行切模式)",
      'mode != "auto"' in gt_src and "拒绝真发" in gt_src)
# ⭐ 路径 A 的物理边界:点「立即沟通」→ 点「留在此页」→ 下一个目标
#    弹窗底部实测就两个按钮:['留在此页'(a.cancel-btn), '继续沟通'(a.sure-btn)]
check("greet 常量写死了弹窗两个按钮的文案",
      'FOOTER_STAY = "留在此页"' in gt_src and 'FOOTER_CONTINUE = "继续沟通"' in gt_src)
check("greet 按**文案**点「留在此页」(不按 class,class 会随改版变)",
      "_footer_js" in gt_src and "FOOTER_STAY" in gt_src
      and ".greet-boss-footer a" in gt_src)
check("greet 找不到「留在此页」时不退化成随便点",
      "FOOTER_STAY" in gt_src and "_footer_js" in gt_src
      and not any("real_click" in ln and "sure-btn" in ln
                  for ln in gt_src.splitlines()))
check("greet 绝不点「继续沟通」(点它 = 路径 B + 跳走列表页)",
      not any("real_click" in ln and "sure-btn" in ln for ln in gt_src.splitlines()))
check("greet 关不掉时有 Esc 兜底", "Input.dispatchKeyEvent" in gt_src and "Escape" in gt_src)
# ⭐ 2026-09-11 实测 bug:发完招呼 BOSS 把该岗位从列表刷掉、列表重取首屏(75→15 张),
#    开跑时算好的序号全体失效,沿用就崩在 [56] 上。所以每条点击前必须重新定位。
check("greet 每条点击前重新读列表(序号不能复用)",
      "jobs = bridge.fetch_jobs()" in gt_src
      and gt_src.count("bridge.fetch_jobs()") >= 2
      and "序号**不能复用**" in gt_src)
check("greet 列表被读空时不乱点,跳过该条",
      "list_empty" in gt_src)
check("SKILL.md 记录了「打完招呼列表会被刷掉」这个坑",
      "打完招呼,列表会被刷掉" in sk_src and "序号不能复用" in sk_src)
check("SKILL.md 写明弹窗两个按钮的文案与闭环",
      "['留在此页', '继续沟通']" in sk_src and "点「立即沟通」→ 点「留在此页」" in sk_src)
check("greet 点沟通前核对详情面板标题(不给别人的岗位打招呼)",
      "same_job" in gt_src and "detail_mismatch" in gt_src)
check("greet 遇到「继续沟通」跳过(已沟通过,不重复打扰)",
      "继续沟通" in gt_src and "skip_contacted" in gt_src)
check("greet 按钮文案异常时不动它", "unexpected_button" in gt_src)
check("greet 以弹窗文案为发送成功的唯一判据",
      "已向BOSS发送消息" in gt_src and "NO_DIALOG" not in gt_src.split("DIALOG_OK_TEXT")[0]
      and "no_dialog" in gt_src)
check("greet 每条发送前复检风控,命中就整轮停",
      "preflight" in gt_src and "stopped_risk" in gt_src and "break" in gt_src)
check("greet 走独立打招呼额度并超额即停",
      'guard.count("greets")' in gt_src and "stopped_limit" in gt_src)
check("greet 用 45~120 秒长尾间隔,不是逐条连发",
      'guard.human_delay("greet")' in gt_src)
check("greet 按「公司|岗位」去重,不重复招呼同一家",
      "skip_greeted" in gt_src and 'st.get("greeted")' in gt_src)
check("greet 发送成功才记 greeted", 'rec.update(result="sent"' in gt_src)
check("SKILL.md 写明 real-click 就是真实点击、读状态只能用 eval",
      "real-click` 就是真实点击" in sk_src or "它就是真实点击" in sk_src)
check("SKILL.md 写明发完招呼按钮会变「继续沟通」且点它会离开列表页",
      "继续沟通" in sk_src and "离开列表页" in sk_src)

# ⭐ 2026-09-11 真踩到:改完留下两份同名定义,后定义的旧版悄悄生效、自测全绿但跑的是坏逻辑
for f in ("bridge.py", "boss_parse.py", "guard.py", "filter.py", "enrich.py",
          "hunter_state.py", "greet.py"):
    src = (SKILL / "scripts" / f).read_text(encoding="utf-8")
    dups = [ln for ln in ("def scroll_load", "def fetch_detail", "def fold_compat",
                          "def enrich", "def _index_of", "def run", "def close_dialog",
                          "def select_card", "def read_button", "def read_dialog",
                          "def select_known_tab", "def select_tab")
            if src.count(ln) > 1]
    check(f"{f} 没有重复函数定义", not dups, str(dups))

# ---- chat.py 沟通回复(2026-09-12) ----

if (SKILL / "scripts" / "chat.py").exists():
    import chat as chat_mod

    # 回复规则:未关联岗位清单 → 只采不回
    st, dr = chat_mod.draft_reply(["您好,方便聊聊吗"], linked=False)
    check("draft_reply:未关联不回复", st == "未回复" and dr == "")
    # 高风险话题 → 待人工
    for w in ("期望薪资 20K", "offer 发您邮箱", "有违约金吗", "底薪多少"):
        st, dr = chat_mod.draft_reply([w], linked=True)
        check(f"draft_reply:高风险「{w[:8]}」待人工", st == "待人工" and dr == "")
    # 索要简历/联系方式 → 待人工(按钮交换前不自动回)
    for w in ("方便发份简历吗", "加个微信吧", "留个手机号"):
        st, dr = chat_mod.draft_reply([w], linked=True)
        check(f"draft_reply:索要「{w}」待人工", st == "待人工" and dr == "")
    # 约时间 → 草拟
    st, dr = chat_mod.draft_reply(["明天下午方便电话沟通吗"], linked=True)
    check("draft_reply:约时间草拟", st == "草拟" and "沟通" in dr)
    # 一般回复 → 草拟
    st, dr = chat_mod.draft_reply(["好的,收到"], linked=True)
    check("draft_reply:一般草拟", st == "草拟" and dr != "")

    # 消息渲染:方向+时间+正文,空时间不留 []
    m = chat_mod.merge_messages("", [{"dir": "HR", "time": "09:13", "text": "你好"},
                                     {"dir": "我", "time": "", "text": "您好"}])
    check("merge_messages:格式", m == "[09:13] [HR] 你好\n[我] 您好", m)

    # JS 判据含红角标与系统卡片过滤(防选择器被误改)
    src = (SKILL / "scripts" / "chat.py").read_text(encoding="utf-8")
    check("chat.py:scan 用 .notice-badge 判据", ".notice-badge" in src)
    check("chat.py:消息正文用 .message-content .text", ".message-content .text" in src)
    check("chat.py:系统卡片按 .message-card-wrap 过滤", ".message-card-wrap" in src)
    check("chat.py:reply 默认干跑(--send 才发)", 'add_argument("--send", action="store_true")' in src)
    check("chat.py:发送按钮复核 disabled", 'btn-send' in src and 'disabled' in src)
    # 词表/主函数唯一性(两份定义会让 Python 静默取最后一份)
    for sym in ("RISK_WORDS = ", "CONTACT_WORDS = ", "TIME_WORDS = ", "def main(", "def classify("):
        check(f"chat.py:{sym.strip(' =(')} 仅定义一次", src.count(sym) == 1, src.count(sym))
    check("chat.py:batch 默认巡检不回复", "巡检模式" in src)
    # 个性化回复引擎
    r1 = chat_mod.draft_personal_reply("请问在考虑新的工作机会吗？", {"jobTitle": "AI产品经理"})
    check("draft_personal:回应找工作问句+岗位名", "正在看新的工作机会" in r1 and "AI产品经理" in r1, r1)
    r2 = chat_mod.draft_personal_reply("我们做小程序和AI外呼,方便聊聊吗", {"jobTitle": None})
    check("draft_personal:复述业务词", "外呼" in r2, r2)
    r3 = chat_mod.draft_personal_reply("你好", {})
    check("draft_personal:无信息兜底", "感谢" in r3 and "该职位" in r3, r3)
    # 考察式追问 → 待人工
    for w in ("您之前有没有独立完成过短视频内容？", "是否有大模型落地经验？"):
        check(f"classify:考察式追问「{w[:10]}」待人工", chat_mod.classify(w) == "待人工")
    check("classify:普通问句不受影响", chat_mod.classify("方便聊聊吗") != "待人工")
    # 红角标驱动与虚拟滚动意识
    src2 = src if isinstance(src, str) else ""
    cs = (SKILL / "scripts" / "chat.py").read_text(encoding="utf-8")
    check("chat.py:batch 红角标驱动(focus_unread)", "scan(focus_unread=True)" in cs)
    check("chat.py:_rescroll_top 虚拟滚动对策", "_rescroll_top" in cs and "scrollTop=0" in cs)
    check("chat.py:JS_MSGS 过滤 item-system 系统回执", "item-system" in cs)
    # 消息落表方向标记(2026-09-12 用户纠错:我方回复也必须有 [我] 标记)
    check("chat.py:JS_MSGS 剥离我方状态词(已读/送达)",
          re.search(r"已读\|送达\|未读\|发送中\|失败", cs) is not None)
    check("chat.py:JS_MSGS 系统回执归为 [系统] 方向", "sys" in cs and "'系统'" in cs)
    check("chat.py:JS_MSGS 多行消息压成单行", "replace(/\\s+/g,' ')" in cs)
    check("chat.py:merge_messages 行行带方向标记",
          "f\"{head}[{m.get('dir', '?')}] {text}\"" in cs)
    check("chat.py:reply 发送后把我方回复落进消息单元格",
          "merge_messages" in cs.split("def _send_targets(")[-1].split("def JS_SCAN_ALL_BY_NAME")[0])


print("=== 12. v2:store 双后端 / 启动向导 / 人设回复 / next_action ===")

import subprocess  # noqa: E402
import tempfile  # noqa: E402

SCRIPTS = str(SKILL / "scripts")
_env = dict(os.environ)
_tmpd = tempfile.mkdtemp()
_env["BOSS_STORE_MODE"] = "excel"
_env["BOSS_EXCEL_PATH"] = os.path.join(_tmpd, "t.xlsx")

_r = subprocess.run([sys.executable, "store.py", "mode"],
                    capture_output=True, text=True, env=_env, cwd=SCRIPTS)
check("store.py:BOSS_STORE_MODE=excel 生效", '"mode": "excel"' in _r.stdout,
      _r.stdout + _r.stderr)

_EXCEL_FUNC = r"""
import store
rid = store.create_row(store.row_cells("AI产品经理","测试公司","20-40K","苏州","地址",["AI"],"http://u","x"*50,"待发送"))
assert store.find_by_key("测试公司","ai产品经理") == rid
store.mark_sent(rid, "2026-09-13 10:00:00")
assert store.get_row(rid)["发送状态"] == "已发送"
crid = store.chat_create("测试公司","AI产品经理","苏州","张三","[10:00] [HR] 你好","2026-09-13 10:00:00")
store.chat_append_draft(crid, "您好", "10:05")
store.chat_mark(crid, "草拟")
rec = store.get_row(crid, chat=True)
assert "[草拟 10:05]" in rec["消息内容"] and rec["回复状态"] == "草拟"
assert store.chat_link_from_jobs("测试公司","AI产品经理") == (rid, "苏州")
try:
    store.chat_mark(crid, "不存在的状态"); raise RuntimeError("no-guard")
except SystemExit:
    pass
try:
    store.create_row(store.row_cells("t","c2","","苏州","a",[],"","短JD","待发送")); raise RuntimeError("no-guard")
except SystemExit:
    pass
print("EXCEL_FUNC_OK")
"""
_r = subprocess.run([sys.executable, "-c", _EXCEL_FUNC],
                    capture_output=True, text=True, env=_env, cwd=SCRIPTS)
check("excel 后端:建行/查重/回写/会话行/值域拦截", "EXCEL_FUNC_OK" in _r.stdout,
      _r.stdout[-400:] + _r.stderr[-400:])

_env2 = dict(_env)
_env2["BOSS_EXCEL_PATH"] = os.path.join(_tmpd, "t2.xlsx")  # 独立文件,不受上一例数据影响

_PREP_FUNC = r"""
import json, store, chat
store.create_row(store.row_cells("AI产品经理","测试公司","20-40K","苏州","地址",["AI"],"http://u","JD内容"*30,"待发送"))
store.chat_create("测试公司","AI产品经理","苏州","张三","[10:00] [HR] 方便聊聊吗","2026-09-13 10:00:00")
store.chat_create("陌生公司","运营","杭州","李四","[09:00] [HR] 你好","2026-09-13 09:00:00")
store.chat_create("测试公司","AI产品经理","苏州","王五","[11:00] [HR] 期望薪资多少","2026-09-13 11:00:00")
out = chat.prepare()
c = out["conversations"]
assert len(c) == 1 and c[0]["hr"] == "张三", json.dumps(c, ensure_ascii=False)
assert c[0]["jd"].startswith("JD内容") and c[0]["salary"] == "20-40K"
assert {"persona", "resume_text", "conversations"} <= set(out)
print("PREPARE_FUNC_OK")
"""
_r = subprocess.run([sys.executable, "-c", _PREP_FUNC],
                    capture_output=True, text=True, env=_env2, cwd=SCRIPTS)
check("prepare:上下文包结构+未关联/高风险排除", "PREPARE_FUNC_OK" in _r.stdout,
      _r.stdout[-400:] + _r.stderr[-400:])

_r = subprocess.run([sys.executable, "setup.py", "check"],
                    capture_output=True, text=True, cwd=SCRIPTS)
check("setup.py check:当前配置可跑(exit 0)", _r.returncode == 0,
      _r.stdout + _r.stderr)

import profile as _prof  # noqa: E402
_ok, _missing = _prof.completeness(_prof.DEFAULT)
check("profile:空档案判为不全(模板兜底)", not _ok and len(_missing) == 3)
_full = dict(_prof.DEFAULT, background="b", tone="t", voice_samples=["x"])
check("profile:关键三项齐判为可用", _prof.completeness(_full)[0])
check("profile:persona_summary 不含 resume_text",
      "resume_text" not in _prof.persona_summary(_full))

# shim 全链路(job-persona-skill,2026-09-13):经 persona.py CLI 真实往返,
# 用 JOB_PERSONA_DIR 隔离到临时目录,不碰真实档案
import shutil  # noqa: E402
_tmp_pd = tempfile.mkdtemp(prefix="persona-test-")
os.environ["JOB_PERSONA_DIR"] = _tmp_pd
try:
    _p2 = dict(_prof.DEFAULT, background="链路测试", tone="直接",
               voice_samples=["您好"])
    _prof.save(_p2)
    _prof.set_resume_text("链路测试简历全文")
    _got = _prof.load()
    check("shim:save→load 经 CLI 往返一致",
          _got.get("background") == "链路测试" and
          _got.get("resume_text") == "链路测试简历全文" and
          _prof.completeness(_got)[0])
    check("shim:数据落在 JOB_PERSONA_DIR 隔离目录",
          os.path.exists(os.path.join(_tmp_pd, "profile.json")))
finally:
    os.environ.pop("JOB_PERSONA_DIR", None)
    shutil.rmtree(_tmp_pd, ignore_errors=True)

import pipeline as _pl  # noqa: E402
check("next_action:默认 ask", _pl._next_action("done") == "ask")
check("next_action:风控停 hold", _pl._next_action("stopped_risk") == "hold_risk_stop")
check("next_action:ban 也 hold", _pl._next_action("stopped_ban") == "hold_risk_stop")

_cs = (SKILL / "scripts" / "chat.py").read_text(encoding="utf-8")
check("chat.py:reply 支持 --drafts", 'r.add_argument("--drafts"' in _cs)
check("chat.py:prepare 子命令注册", 'sub.add_parser("prepare")' in _cs)
check("chat.py:人设缺失明示模板兜底", "模板" in _cs.split("def prepare(")[-1][:2000])

_es = (SKILL / "scripts" / "enrich.py").read_text(encoding="utf-8")
check("enrich.py:--with-resume 输出 {resume_text, jobs}",
      '"--with-resume"' in _es and '"resume_text": rt' in _es)
_ps = (SKILL / "scripts" / "pipeline.py").read_text(encoding="utf-8")
check("pipeline.py:--with-resume 进 summary", 'summary["resume_text"]' in _ps)

print("=== 13. v3:job-board 统一总账 / 阶段机 / 浏览器锁 / 只读看板 ===")

BOARD_SCRIPTS = str(SKILL.parent / "job-board" / "scripts")
_env3 = dict(os.environ)
_tmpd3 = tempfile.mkdtemp()
_env3["BOSS_STORE_MODE"] = "board"
_env3["JOB_BOARD_DIR"] = _tmpd3
_env3["JOB_BOARD_OUT"] = os.path.join(_tmpd3, "board.html")

_BOARD_FUNC = r"""
import store
rid = store.create_row(store.row_cells("AI产品经理","看板测试公司","20-40K","徐州","地址",["AI"],"http://u","x"*50,"待发送"))
assert rid.startswith("jb_") and store.find_by_key("看板测试公司","ai产品经理") == rid
store.mark_sent(rid, "2026-09-13 20:00:00")
assert store.get_row(rid)["stage"] == "greeted"
crid = store.chat_create("看板测试公司","AI产品经理","徐州","张三","[10:00] [HR] 你好","2026-09-13 10:00:00")
store.chat_update_messages(crid, "[10:00] [HR] 你好\n[10:01] [HR] 聊聊?", "2026-09-13 10:01:00")
assert store.get_row(rid)["stage"] == "replied", "会话未联动岗位阶段"
store.chat_append_draft(crid, "您好", "10:05")
store.chat_mark(crid, "草拟")
assert "[草拟 10:05]" in store.get_row(crid, chat=True)["消息内容"]
assert store.chat_link_from_jobs("看板测试公司","AI产品经理") == (rid, "徐州")
store.set_meta("boss", {"daily": {"cards": 1}})
store.browser_lock_acquire(); store.browser_lock_release()
try:
    store.chat_mark(crid, "不存在的状态"); raise RuntimeError("no-guard")
except SystemExit:
    pass
print("BOARD_FUNC_OK")
"""
_r = subprocess.run([sys.executable, "-c", _BOARD_FUNC],
                    capture_output=True, text=True, env=_env3, cwd=SCRIPTS)
check("board 后端:建行/查重/阶段联动/仪表/锁/值域拦截", "BOARD_FUNC_OK" in _r.stdout,
      _r.stdout[-400:] + _r.stderr[-400:])

_BOARD_STAGE = r"""
import board
rid, _ = board.add_job("boss", {"岗位":"t","公司":"c","职位描述":"x"*50})
try:
    board.update_stage(rid, "intent"); raise RuntimeError("no-guard")
except SystemExit:
    pass
board.update_stage(rid, "intent", by_user=True)
board.update_stage(rid, "interview_set", interview_time="周五14:00", by_user=True)
assert board.get_job(rid)["interview_time"] == "周五14:00"
try:
    board.update_stage(rid, "不存在阶段", by_user=True); raise RuntimeError("no-guard")
except SystemExit:
    pass
print("STAGE_OK")
"""
_r = subprocess.run([sys.executable, "-c", _BOARD_STAGE],
                    capture_output=True, text=True, env=_env3, cwd=BOARD_SCRIPTS)
check("阶段机:intent+ 只许用户推进/值域校验/面试时间", "STAGE_OK" in _r.stdout,
      _r.stdout[-300:] + _r.stderr[-300:])

import glob as _glob  # noqa: E402
_html_path = os.path.join(_tmpd3, "board.html")
check("看板:写入后自动重渲染产物存在", os.path.isfile(_html_path))
if os.path.isfile(_html_path):
    _h = open(_html_path, encoding="utf-8").read()
    check("看板:无 form(只读)", "<form" not in _h)
    check("看板:无 button(只读)", "<button" not in _h)
    check("看板:四页齐全", all(p in _h for p in
                               ("求职首页", "全部岗位", "沟通记录", "自动求职")))
    check("看板:测试数据已入页", "看板测试公司" in _h)

_cfg_live = json.load(open(SKILL / "config.json", encoding="utf-8"))
check("config:storage.mode 默认 board", _cfg_live["storage"]["mode"] == "board")
check("config:board.path 登记且脚本存在",
      os.path.isfile(os.path.normpath(os.path.join(
          str(SKILL), _cfg_live["board"]["path"], "scripts", "board.py"))))
check("pipeline:浏览器锁已接入", "browser_lock_acquire" in _ps)
_cs3 = (SKILL / "scripts" / "chat.py").read_text(encoding="utf-8")
check("chat.py:发送锁已接入", "browser_lock_acquire" in _cs3)
_rs3 = (SKILL / "scripts" / "replay.py").read_text(encoding="utf-8")
check("replay.py:补发锁已接入", "browser_lock_acquire" in _rs3)
check("pipeline:仪表推送已接入", 'set_meta("boss"' in _ps)

print()
print(f"通过 {len(PASS)} 项,失败 {len(FAIL)} 项")
bd = (SKILL / "scripts" / "bridge.py").read_text(encoding="utf-8")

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
      any("zhipin.com" in h for h in
          (json.loads((SKILL / "config.example.json").read_text(encoding="utf-8"))
           .get("allowed_hosts") or [])))
check("MCP 连接失败提示链路排查(扩展连接/宿主注册/端口三步)",
      "mcp-chrome-bridge register" in bd)
_fork = (SKILL / ".." / "vendor" / "mcp-chrome" / "app" / "chrome-extension"
         / "entrypoints" / "background" / "tools" / "browser" / "cdp-send.ts")
_fork_src = _fork.read_text(encoding="utf-8") if _fork.exists() else ""
cp_src = (SKILL / "scripts" / "chat.py").read_text(encoding="utf-8")
check("chat 会话定位滚动扫描 + 切回全部视图(坑14:虚拟列表窗口外/未读过滤下找不到会话)",
      "def _find_conversation_by_name" in cp_src and "scrollTop=0" in cp_src
      and "scrollBy(0,560)" in cp_src and "def _ensure_all_tab" in cp_src
      and 'data-chat-tab' in cp_src)
check("chat reply 定位走滚动扫描(不再只扫当前渲染窗口)",
      "_find_conversation_by_name(t[\"hr\"])" in cp_src)
check("chat collect 的 panel_mismatch 不再静默(打印后 continue)",
      cp_src.count("panel_mismatch") >= 1
      and 'print(json.dumps(results[-1], ensure_ascii=False))   # 静默失败无感知' in cp_src)
check("fork 工具 chrome_cdp_send 在源码树(域白名单;发行包无 vendor 时自动跳过)",
      (not _fork.exists())
      or ("cdpSessionManager.sendCommand" in _fork_src
          and all(d in _fork_src for d in
                  ["'Input.'", "'Page.'", "'Runtime.'", "'Emulation.'"])))


if FAIL:
    print("失败项:" + "、".join(FAIL))
    sys.exit(1)
print("全部通过")
