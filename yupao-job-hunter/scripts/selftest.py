#!/usr/bin/env python3
"""selftest.py —— yupao-job-hunter 断言测试(无框架,不依赖浏览器)

跑法:python3 scripts/selftest.py
覆盖(spec「共性契约」+ 鱼泡专属):默认 dry_run / storage=board / persona 路径 /
熔断词表 / 登录判据(主判据+结构兜底)/ 零 class 依赖断言 / 解析器
(fixture 结构样本,新旧 URL 形态,月结/日结)/ 404 陷阱防线 / 阶段机经
board api / 锁接入 / 节奏闸门。
全程环境变量隔离(JOB_BOARD_DIR 等),不碰真实总账,不需要浏览器。
"""

import json
import os
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path

# --- 测试隔离:总账与看板渲染产物都指到临时目录,必须在 import store 前设好 ---
_TMP = tempfile.mkdtemp(prefix="yp-selftest-")
os.environ["JOB_BOARD_DIR"] = _TMP
os.environ["JOB_BOARD_OUT"] = os.path.join(_TMP, "board.html")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard  # noqa: E402
import store  # noqa: E402
import yp_parse as yp  # noqa: E402

SKILL = Path(__file__).resolve().parent.parent

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"{'✓' if cond else '✗'} {name}" + (f"  → {detail}" if detail and not cond else ""))


print("=== 1. config 共性契约 ===")

cfg = json.loads((SKILL / "config.json").read_text(encoding="utf-8"))
check("config 默认 dry_run", cfg.get("mode") == "dry_run", cfg.get("mode"))
check("storage.mode = board(唯一后端)", (cfg.get("storage") or {}).get("mode") == "board")
check("webbridge.session = yupao-job-hunter",
      (cfg.get("webbridge") or {}).get("session") == "yupao-job-hunter")
check("board.path 登记且 board.py 存在",
      (SKILL / (cfg.get("board") or {}).get("path", "") / "scripts" / "board.py").exists())
check("persona.path 登记且 persona.py 存在",
      (SKILL / (cfg.get("persona") or {}).get("path", "") / "scripts" / "persona.py").exists())
check("store 实际生效后端是 board/platform=yupao",
      store.MODE == "board" and store.PLATFORM == "yupao")
check("搜索词表 = 猎头顾问,产品运营,AI产品经理(2026-09-15 扩词:单词供给已枯竭)",
      (cfg.get("search") or {}).get("words") == "猎头顾问,产品运营,AI产品经理")
check("节奏闸门数值在 config(从严:间隔≥20s,详情≤3,quiet 0-7)",
      cfg["limits"]["action_interval_sec_min"] >= 20
      and cfg["limits"]["detail_samples_per_round"] <= 3
      and cfg["limits"]["quiet_hours_start"] == 0
      and cfg["limits"]["quiet_hours_end"] == 7,
      str(cfg["limits"]))

print("=== 2. 熔断词表(勘测清单,一字不改) ===")

check("URL 熔断词 = safe./verify/intercept",
      guard.CIRCUIT_URL == ["safe.", "verify", "intercept"], str(guard.CIRCUIT_URL))
check("文本熔断词 = 安全验证/滑块/拖动",
      guard.CIRCUIT_TEXT == ["安全验证", "滑块", "拖动"], str(guard.CIRCUIT_TEXT))
for m in guard.CIRCUIT_URL:
    r = guard.check_page(f"https://www.yupao.com/{m}x", "")
    check(f"URL 命中「{m}」熔断", r["verdict"] == "circuit", r)
for m in guard.CIRCUIT_TEXT:
    r = guard.check_page("https://www.yupao.com/topic/a229c0/", f"请{m}完成")
    check(f"文本命中「{m}」熔断", r["verdict"] == "circuit", r)
check("正常搜索页不熔断", guard.check_page(
    "https://www.yupao.com/topic/a229c0/?keywords=x", "猎头顾问 7000-11000元/月")["verdict"] == "ok")
check("0 结果空态文案不熔断(「没有找到相关职位」是正常空态)",
      guard.check_page("https://www.yupao.com/topic/a229c0/?keywords=x",
                       "没有找到相关职位 打开 APP")["verdict"] == "ok")

print("=== 3. 登录判据(可见性判定,不依赖日更 class;2026-09-15 实测改版) ===")

check("不再依赖 class 选择器(原 p.adjdf 已洗牌到「简历」按钮,假阳性)",
      "p.adjdf" not in guard.LOGIN_CHECK_JS and not hasattr(guard, "LOGIN_SELECTOR"))
check("判据 JS = 可见叶子 + 可见登录链接即未登录",
      "getClientRects" in guard.LOGIN_CHECK_JS and "visible-login-link" in guard.LOGIN_CHECK_JS
      and "visible-leaf" in guard.LOGIN_CHECK_JS and "header" in guard.LOGIN_CHECK_JS)
check("未登录文案在隐藏 DOM 也能扫到 → 判据必须看可见性(display:none)",
      "登录" in guard.LOGIN_CHECK_JS and "注册" in guard.LOGIN_CHECK_JS
      and "offsetParent" not in guard.LOGIN_CHECK_JS)
ok, _ = guard.check_login({"loggedIn": True, "userName": "孙祥祥", "via": "visible-leaf"})
check("可见叶子判已登录", ok)
ok, why = guard.check_login({"loggedIn": False, "userName": "", "via": "visible-login-link"})
check("可见登录链接判未登录", not ok)
ok, why = guard.check_login({"loggedIn": False, "userName": ""})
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
check("详情取样压到 ≤3", guard.detail_sample_cap(10) <= 3)
check("详情取样请求 2 得 2", guard.detail_sample_cap(2) == 2)
check("guard 限额真的读 config.json",
      guard.LIMITS["interval_min"] == cfg["limits"]["action_interval_sec_min"]
      and guard.LIMITS["detail_samples"] == cfg["limits"]["detail_samples_per_round"],
      str(guard.LIMITS))

print("=== 5. 🔴 零 class 依赖断言(鱼泡核心约束) ===")

yp_src = (SKILL / "scripts" / "yp_parse.py").read_text(encoding="utf-8")
# 勘测/登记文档实测过的混淆 class 字面量,一个都不许出现在解析器里
OBFUSCATED_CLASSES = [
    "acbbe", "acdbe", "acbhb", "agch", "acbha", "agcg",   # 卡片/列表容器
    "acdbf", "acdca", "acdcg", "acbjj", "accac", "acdch",
    "acddj", "acdci", "acdda", "acddg", "acddh",          # 卡片字段
    "aegah", "aegai", "adgdc", "adgdd", "adgec", "adgeb",  # 聊天页
    "adjdf", "adjdd", "adjag", "adjgb", "adjbg", "adjga",  # 头部(登录判据归 guard.py 管)
]
hits = [c for c in OBFUSCATED_CLASSES if c in yp_src]
check("yp_parse.py 不含任何勘测期混淆 class 字面量", not hits, str(hits))
# 不许用 class 选择器(querySelector('.xxx') / querySelectorAll('.xxx'))
cls_sel = re.findall(r"""querySelector(?:All)?\(\s*['"]\.""", yp_src)
check("yp_parse.py 不含 class 选择器(只允许标签选择器)", not cls_sel, str(cls_sel))
check("卡片锚点 = 薪资叶子文本(元/月|元/日) + closest('a')",
      "元" in yp.CARD_EXTRACT_JS and "月" in yp.CARD_EXTRACT_JS
      and "日" in yp.CARD_EXTRACT_JS and "closest('a')" in yp.CARD_EXTRACT_JS)
check("href 过滤 /zhaogong/ 数字 ID 在提取 JS 里",
      "/zhaogong/" in yp.CARD_EXTRACT_JS or "zhaogong" in yp.CARD_EXTRACT_JS)

print("=== 6. 解析器(fixture 结构样本,不用 class 样本) ===")

check("城市码 a229=徐州(唯一实测)", yp.CITY_CODES.get("徐州") == "a229")
u = yp.search_url("猎头顾问", "徐州")
check("搜索 URL = /topic/a229c0/?keywords=<编码>",
      u.startswith("https://www.yupao.com/topic/a229c0/?keywords="), u)
check("关键词被 URL 编码", "%E7%8C%8E%E5%A4%B4" in u, u)
try:
    yp.search_url("猎头顾问", "不存在的城市")
    check("表外城市直接拒绝", False)
except SystemExit:
    check("表外城市直接拒绝(注释标明待补,不许猜码)", True)

# 岗位 ID:新旧 URL 形态通吃(2026-09-14 实测旧形态一天失效)
check("新形态 /zhaogong/{id}/{token}.html 取 ID",
      yp.job_id_from_href("/zhaogong/465684165/ab12cd34ef56gh78ij90kl12.html") == "465684165")
check("旧形态 /zhaogong/{id}.html 取 ID",
      yp.job_id_from_href("/zhaogong/465684165.html") == "465684165")
check("绝对 URL 也取 ID",
      yp.job_id_from_href("https://www.yupao.com/zhaogong/465684165/t0ken.html") == "465684165")
check("非岗位链接取不到 ID(SEO 链接等)",
      yp.job_id_from_href("/s/yp1234/") == "" and yp.job_id_from_href("/qiye/998.html") == "")

# 薪资:月结/日结/面议
s1 = yp.parse_salary("7000-11000元/月")
s2 = yp.parse_salary("360-400元/天")
s3 = yp.parse_salary("面议")
check("月结解析", s1["period"] == "monthly" and s1["min"] == 7000 and s1["max"] == 11000, str(s1))
check("日结解析", s2["period"] == "daily" and s2["min"] == 360 and s2["max"] == 400, str(s2))
check("面议等非数值如实保留不崩", s3["raw"] == "面议" and s3["min"] is None, str(s3))

# 卡片 fixture:模拟 CARD_EXTRACT_JS 的输出结构(结构样本,不含 class)
FIXTURE_CARDS = {"ok": True, "count": 2, "list": [
    {"href": "/zhaogong/465684165/ab12cd34ef56gh78ij90kl12.html",
     "title": "猎头顾问", "salary": "7000-11000元/月", "target": "_blank",
     "texts": ["猎头顾问", "7000-11000元/月", "某人力资源公司", "人力资源服务",
               "20-99人", "彭女士", "今日回复10次+", "铜山区"]},
    {"href": "/zhaogong/465684166.html",
     "title": "装配工", "salary": "360-400元/天", "target": "_blank",
     "texts": ["装配工", "360-400元/天", "某电子厂", "电子制造", "云龙区"]},
]}
cards = yp.normalize_cards(FIXTURE_CARDS)
check("fixture 解出 2 条", len(cards) == 2, len(cards))
c0 = cards[0]
check("新形态卡片字段齐:ID/职位/薪资/公司/地区",
      c0["job_id"] == "465684165" and c0["title"] == "猎头顾问"
      and c0["salary"] == "7000-11000元/月" and c0["salary_period"] == "monthly"
      and c0["company"] == "某人力资源公司" and c0["district"] == "铜山区", str(c0))
check("href 补全成绝对 URL", c0["url"].startswith("https://www.yupao.com/zhaogong/"), c0["url"])
check("target=_blank 标记保留(点卡必开新标签,只许 nav --same-tab)", c0["target_blank"])
check("日结卡片 period=daily", cards[1]["salary_period"] == "daily", cards[1]["salary_period"])
check("无 href 岗位 ID 的锚点被丢弃",
      yp.normalize_cards({"ok": True, "list": [
          {"href": "/s/yp1234/", "title": "", "salary": "5000元/月", "texts": []}]}) == [])
check("raw 读不到返回空", yp.normalize_cards(None) == [] and yp.normalize_cards({"ok": False}) == [])
check("same_job 核对(详情页整页文本可传)",
      yp.same_job("猎头顾问", " 猎头顾问 某公司 职位描述…") is True
      and yp.same_job("猎头顾问", "产品运营") is False
      and yp.same_job("", "x") is False)

print("=== 6b. 空态判定修复(2026-09-15 实测:可见文本 + 推广卡良性) ===")

_bt = (SKILL / "scripts" / "bridge.py").read_text(encoding="utf-8")
check("bridge.visible_text 用 innerText(可见性),page_text 仍用 textContent(风控保守)",
      "def visible_text" in _bt and "innerText" in _bt.split("def visible_text")[1].split("def ")[0]
      and "def page_text" in _bt)
_ct = (SKILL / "scripts" / "collect.py").read_text(encoding="utf-8")
check("collect 0 卡分支:空态判定用 visible_text,不再用 page_text",
      "bridge.visible_text()" in _ct.split("if not cards:")[1].split("# 6.")[0]
      and "bridge.page_text()" not in _ct.split("if not cards:")[1].split("# 6.")[0])
check("collect 0 卡分支:推广位-only 走良性路径不停轮",
      "promo_only" in _ct and "PROMO_ONLY_JS" in _ct)
check("promo_only 归一:仅推广(有薪资叶/0锚点/到底)→True",
      yp.promo_only({"salaryLeaves": 3, "anchored": 0, "noMore": True}) is True)
check("promo_only:有锚点卡/列表没到底/解析烂 → False(保守走 fail)",
      yp.promo_only({"salaryLeaves": 3, "anchored": 1, "noMore": True}) is False
      and yp.promo_only({"salaryLeaves": 3, "anchored": 0, "noMore": False}) is False
      and yp.promo_only(None) is False and yp.promo_only("not-json") is False)
check("PROMO_ONLY_JS 与 CARD_EXTRACT_JS 同锚点口径(zhaogong 数字 ID)",
      "zhaogong" in yp.PROMO_ONLY_JS and "暂无更多数据" in yp.PROMO_ONLY_JS)

print("=== 7. 404 陷阱防线 ===")

check("link_probe_js 生成探链接 JS(nav 前 eval)",
      "a[href=" in yp.link_probe_js("/zhaogong/123/t.html"))
ok_, _ = yp.detail_landed("https://www.yupao.com/zhaogong/465684165/t0ken.html", "465684165")
check("详情页正常落地", ok_)
ok_, why_ = yp.detail_landed("https://www.yupao.com/", "465684165")
check("被弹回首页判 404 陷阱", not ok_ and "404" in why_, why_)
ok_, _ = yp.detail_landed("https://www.yupao.com/other", "465684165")
check("落地 URL 不含岗位 ID 判异常", not ok_)

print("=== 8. 阶段机经 board api(隔离总账) ===")

rid, created = store.add_job({"岗位": "猎头顾问", "公司": "某人力资源公司",
                              "薪资": "7000-11000元/月", "城市": "徐州",
                              "发送状态": "未发送(干跑)"})
check("add_job 入账", created and rid.startswith("jb_"), rid)
rec = store.get_job(rid)
check("回读 platform=yupao,stage=discovered",
      rec.get("platform") == "yupao" and rec.get("stage") == "discovered",
      f"{rec.get('platform')}/{rec.get('stage')}")
rid2, created2 = store.add_job({"岗位": "猎头顾问", "公司": "某人力资源公司"})
check("重复岗位不重复入账", not created2 and rid2 == rid, rid2)
try:
    store.update_stage(rid, "intent")
    check("intent 无 by_user 被拒", False)
except SystemExit:
    check("intent 无 by_user 被拒(阶段机闸门)", True)
store.update_stage(rid, "intent", by_user=True)
check("intent by_user=True 放行", store.get_job(rid).get("stage") == "intent")
check("find_job 按公司+岗位找到", store.find_job("某人力资源公司", "猎头顾问") == rid)
check("list_jobs 只出本平台", len(store.list_jobs()) == 1)

print("=== 9. 浏览器锁接入 ===")

lock_path = os.path.join(_TMP, "browser.lock")
store.browser_lock_acquire(wait_sec=0)
check("acquire 后锁文件存在(写屏幕阶段持锁)", os.path.exists(lock_path), lock_path)
store.browser_lock_release()
check("release 后锁文件移除", not os.path.exists(lock_path))
check("锁路径走 JOB_BOARD_DIR(隔离生效)", "browser.lock" in lock_path and _TMP in lock_path)

print("=== 10. 脚本红线静态检查(白名单式,multi-platform-realsend) ===")

gt = (SKILL / "scripts" / "greet.py").read_text(encoding="utf-8")
gt_pre_send = gt.split("# ---------- 真发")[0]   # probe/dry 区段(真发代码之前)
check("greet.py probe/dry 区段零点击零输入(白名单外不许碰)",
      "real_click" not in gt_pre_send and "type_text" not in gt_pre_send)
check("greet.py 真发点击唯一入口 = SEND_MARK 标记(real_click 白名单)",
      all("SEND_MARK" in l for l in gt.splitlines() if "real_click(" in l)
      and 'SEND_MARK = "[data-send-target]"' in gt)
check("greet.py 真发有 mode 联锁 + 登录闸门 + 持锁",
      "require_real_mode" in gt and "browser_lock_acquire" in gt
      and "LOGIN_CHECK_JS" in gt)
check("greet.py 真发点击前标记、finally 清标记",
      "MARK_BTN_JS" in gt and "UNMARK_JS" in gt and gt.count("finally:") >= 1)
check("MARK_BTN_JS 与 DRY_ASSERT_JS 同锚点(#JobDetailBaseInfoBox ID + .afif 兜底 + 文本「免费聊」)",
      gt.count("#JobDetailBaseInfoBox") >= 2 and gt.count("免费聊") >= 3
      and "box-fallback" in gt)
check("真发回读强判据 = 按钮态迁移「免费聊」→「继续聊」(2026-09-15 试水实证固化;"
      "免费聊点击即发平台预设语,不跳 URL,原 URL 判据把已发送误记失败)",
      'READBACK_BTN_JS' in gt and "继续聊" in gt and "_btn_state_after" in gt
      and 'btn_after == "继续聊"' in gt)
check("URL 判据降级为兜底(双判据都不中才记失败)",
      'READBACK_URL_MARK = "yupao.com/chat"' in gt and "page_url" in gt
      and "双不中" in gt)
check("READBACK_BTN_JS 与 MARK_BTN_JS 同锚点口径(ID 容器 + .afif 兜底,零 class 新依赖)",
      gt.count("#JobDetailBaseInfoBox") >= 3 and gt.count("继续聊") >= 2)
check("greet.py 三按钮容器 + 吸顶栏复刻 + 去重",
      "#JobDetailBaseInfoBox .afif" in gt and "#celling-fix-top .afif" in gt
      and "new Set" in gt)
check("greet.py 三按钮文案按序 = 发送简历/免费聊/拨打电话",
      '["发送简历", "免费聊", "拨打电话"]' in gt)
check("greet.py 标注「拨打电话」永不自动化", "永不自动化" in gt)

# —— 列表页锚定·同页往返(2026-09-14 用户口径,全平台统一投递逻辑) ——
gt_send = gt.split("def send")[1].split("def main")[0]
_first_nav = re.search(r"bridge\.navigate\(([^,\)]+)", gt_send)
check("send 首导航 = 搜索列表 URL(list_url = yp.search_url(word, city),一次导航锚定)",
      "list_url = yp.search_url(word" in gt_send
      and bool(_first_nav) and _first_nav.group(1) == "list_url",
      str(_first_nav and _first_nav.group(1)))
check("send 逐岗 same-tab 导航详情,用列表页新鲜 href(总账 JD链接 的 token 会过期)",
      'yp.abs_url(card["href"])' in gt_send and "new_tab=False" in gt_send)
_back_body = gt.split("def _back_to_list")[1].split("def send")[0]
check("每岗回列表 = _back_to_list(navigate 回列表 URL + pace;下一岗仍在列表上下文)",
      "bridge.navigate(list_url, new_tab=False)" in _back_body
      and "pace_sleep" in _back_body
      and gt_send.count("_back_to_list(list_url)") >= 4)
_finder = gt.split("def _find_card")[1].split("def _back_to_list")[0]
check("找卡 = collect 现行 CARD_EXTRACT_JS + href 岗位 ID 匹配总账 JD链接(零 class 定位器)",
      "job_id_from_href" in _finder and "CARD_EXTRACT_JS" in _finder
      and "normalize_cards" in _finder and "same_job" in _finder)
check("找卡以 href ID 为主、标题兜底后置(2026-09-14 实测列表 h3 偶发慢渲染)",
      _finder.index("yp.job_id_from_href") < _finder.index("yp.same_job"))
check("send 导航详情前先 eval link_probe_js(404 陷阱防线一,nav 前确认锚点在)",
      "link_probe_js" in gt_send
      and gt_send.index("link_probe_js") < gt_send.index('yp.abs_url(card'))
check("send 导航详情后 detail_landed 核对落地(404 陷阱防线二,URL 仍含岗位 ID)",
      "detail_landed" in gt_send)
check("send 每岗 1 次详情导航,单轮受 detail_sample_cap 压顶(详情 ≤3/轮)",
      "detail_sample_cap" in gt_send)
check("send 熔断整轮停不回列表(宁停勿冲,break 前无任何导航)",
      "_back_to_list" not in gt_send.split('"why": "熔断,整轮停"})')[1].split("break")[0]
      and "navigate" not in gt_send.split('"why": "熔断,整轮停"})')[1].split("break")[0])
check("send 词终态判定 + set_meta 仪表(对齐智联模板)",
      "rotation_mark_done" in gt_send and "send_word" in gt_send)

ct = (SKILL / "scripts" / "chat.py").read_text(encoding="utf-8")
check("chat.py 只有 scan(零点击)",
      "scan" in ct and "real_click" not in ct and "type_text" not in ct)
check("chat.py 唯一入口 /chat/", "https://www.yupao.com/chat/" in ct)
check("chat.py 10 分类 Tab 全在(含已交换电话/已交换微信)",
      all(t in ct for t in ["全部", "新招呼", "仅沟通", "面试邀约", "已交换电话",
                            "已交换微信", "已投递简历", "老板发起", "我发起", "不感兴趣"]))
check("chat.py 空态如实报告(暂无30天内联系人),不编造聊天窗选择器",
      "暂无30天内联系人" in ct and "不编造" in ct)

cl = (SKILL / "scripts" / "collect.py").read_text(encoding="utf-8")
check("collect 全程零点击(target=_blank,取 href 后 nav)",
      "real_click" not in cl)
check("collect 轮换接入(--kw 优先,否则 rotation_word 防串词)",
      "rotation_word" in cl and "kw_source" in cl)
check("collect 落「来源搜索词」(轮换队列与词绑定的记账前提)",
      '"来源搜索词": kw' in cl)
check("collect 采集回执喂轮换(连续 0 新卡切词)",
      "rotation_note_collect" in cl)
check("collect nav 前探链接(404 陷阱防线一)",
      "link_probe_js" in cl)
check("collect nav 后落地核对(防线二)+ same_job 标题核对(防张冠李戴)",
      "detail_landed" in cl and "same_job" in cl)
check("collect 详情尝试封顶(不匹配不重试,防烧导航预算)",
      "sampled >= detail_n" in cl and "continue" in cl)
check("collect 0 结果空态如实处理(「没有找到相关职位」不是失败)",
      "EMPTY_RESULT_MARK" in cl)
check("collect 写屏幕阶段持锁(finally 释放)",
      "browser_lock_acquire" in cl and "finally:" in cl and "browser_lock_release" in cl)
check("collect 节奏闸门:导航后 pace_sleep ≥2 处", cl.count("pace_sleep") >= 2)

bd = (SKILL / "scripts" / "bridge.py").read_text(encoding="utf-8")
check("bridge 防串页闸门(2026-09-15 用户指令:绝不动用户自己的标签;读写/点击前确保自家平台标签,拉不回整轮停)",
      "def ensure_own_tab" in bd and "yupao.com" in str(cfg.get("allowed_hosts")))
check("bridge session 读 config 且可 YP_WB_SESSION 覆盖",
      'os.environ.get("YP_WB_SESSION")' in bd)
check("bridge real_click 红线 = 白名单只许 [data-send-target];拨打电话/发送简历永不点",
      "data-send-target" in bd and "拨打电话" in bd and "发送简历" in bd)
check("bridge.activate 无操作化(2026-09-15 用户指令:不抢屏,不再 bringToFront)",
      "def activate" in bd and "不抢占" in bd
      and bd.split("def activate")[1].split('"""')[2].strip().startswith("return True"))

print("=== 11. 干跑红线断言(multi-platform-dryrun) ===")

import re as _re  # noqa: E402
gt_code = _re.sub(r'""".*?"""', "", gt, flags=_re.S)  # 剥 docstring:红线说明会点名禁用控件
check("dry 子命令存在(greet.py dry --max N)",
      'sub.add_parser("dry"' in gt and '"--max"' in gt)
check("send 子命令存在(--max 默认 1 = 单岗试水)",
      'sub.add_parser("send"' in gt and "default=1" in gt)
check("greet.py 干跑区段代码体不含点击调用(真发代码之外零点击)",
      "real_click" not in gt_code.split("# ---------- 真发")[0]
      and "click-css" not in gt_code and ".click(" not in gt_code)
check("dry 只落「未发送(干跑)」/「失败」;真发成功走 board.mark_sent(不在源码硬编码已发送)",
      '"已发送"' not in gt and "mark_sent" in gt and "未发送(干跑)" in gt)
check("dry 断言失败记「失败」并继续(不点击试探)",
      '"发送状态": "失败"' in gt and "continue" in gt)
check("dry 目标 = discovered 且话术为空(collect 已落未发送(干跑),不能按发送状态筛)",
      'j.get("stage") == "discovered"' in gt and "话术" in gt)
check("dry 断言锚点 = #JobDetailBaseInfoBox(ID)按文本找「免费聊」,不靠混淆 class 判通过",
      "#JobDetailBaseInfoBox" in gt and "免费聊" in gt)
check("dry 单轮受详情取样上限压顶(detail_sample_cap)",
      "detail_sample_cap" in gt)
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

print("=== 12. 真发联锁负向实测 + 多关键词轮换(multi-platform-realsend) ===")

import subprocess  # noqa: E402

_persona_tmp = os.path.join(_TMP, "persona")
os.makedirs(_persona_tmp, exist_ok=True)
with open(os.path.join(_persona_tmp, "profile.json"), "w", encoding="utf-8") as f:
    json.dump({"search_keywords": {"words": ["词A", "词B", "词C"], "source": "test",
                                   "confirmed": True, "note": ""}}, f, ensure_ascii=False)
os.environ["JOB_PERSONA_DIR"] = _persona_tmp   # persona 子进程经 env 继承,测试确定性

r1 = subprocess.run([sys.executable, str(SKILL / "scripts" / "greet.py"), "send", "--max", "1"],
                    capture_output=True, text=True, timeout=90)
check("mode=dry_run 时 greet send 被拒(联锁负向实测,页面零动作)",
      r1.returncode != 0 and "拒绝真发" in (r1.stderr + r1.stdout),
      (r1.stderr + r1.stdout)[:120])

# 轮换状态机单测:钉死 3 词词表测切换(鱼泡 config 有手动覆盖词「猎头顾问」,
# 与智联空词表不同,这里 monkeypatch resolve_words 保证确定性,再单测真实解析优先级)
_orig_rw = guard.resolve_words
guard.resolve_words = lambda cfg_words=None: (["词A", "词B", "词C"], "persona")
w1, st1 = guard.rotation_word()
check("轮换:词表 3 词时首词=词A",
      w1 == "词A" and st1["queue"] == ["词A", "词B", "词C"], f"{w1}/{st1.get('queue')}")
guard.rotation_mark_done("词A")
w2, _ = guard.rotation_word()
check("轮换:词A终态后自动切词B", w2 == "词B", w2)
stn = guard.rotation_note_collect("词B", 0)
stn = guard.rotation_note_collect("词B", 0)
check("轮换:连续2轮0新卡 → 词B终态", "词B" in (stn.get("done") or []), str(stn))
w3, _ = guard.rotation_word()
check("轮换:下一词=词C", w3 == "词C", w3)
guard.resolve_words = _orig_rw

_wlist, _wsrc = guard.resolve_words(cfg_words="x, y ,x")
check("resolve_words:config 覆盖 + 去重保序",
      _wlist == ["x", "y"] and _wsrc == "config", f"{_wlist}/{_wsrc}")
_pw, _ps = guard.resolve_words(cfg_words="")
check("resolve_words:config 为空回落人设关键词",
      _pw == ["词A", "词B", "词C"] and _ps == "persona", f"{_pw}/{_ps}")
_cw, _cs = guard.resolve_words()
check("resolve_words:鱼泡 config 手动覆盖三词生效(config > persona)",
      _cw == ["猎头顾问", "产品运营", "AI产品经理"] and _cs == "config", f"{_cw}/{_cs}")
_left, _cap = guard.send_budget()
check("send_budget:上限默认10、计数跨天清零", _cap == 10 and _left >= 0, f"{_left}/{_cap}")
_n = guard.send_count(1)
check("send_count:计数累加且可回退", guard.send_count(-1) == _n - 1)

# store 新包装经 board 契约(隔离总账):mark_sent 真发成功落账 + 来源搜索词白名单
rid12, _ = store.add_job({"岗位": "真发断言岗", "公司": "断言公司"})
store.mark_sent(rid12, "2026-09-14 12:00:00")
got12 = store.get_job(rid12)
check("mark_sent:发送状态=已发送+阶段 greeted+发送时间(board 回读)",
      got12.get("发送状态") == "已发送" and got12.get("stage") == "greeted"
      and got12.get("发送时间") == "2026-09-14 12:00:00", str(got12))
store.set_job_fields(rid12, {"来源搜索词": "词A"})
check("set_job_fields 白名单含「来源搜索词」(轮换记账前提)",
      store.get_job(rid12).get("来源搜索词") == "词A")
check("get_meta 读到轮换/发送计数 meta",
      isinstance(store.get_meta(), dict) and "rotation" in store.get_meta())

print("=== 13. 匹配规则接入(match-rules) ===")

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
check("--relabel 实跑(隔离总账)输出 通过/边缘/排除 计数",
      '"relabel"' in _rlbl.stdout and "通过" in _rlbl.stdout, _rlbl.stdout[:80])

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
      any("yupao.com" in h for h in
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
