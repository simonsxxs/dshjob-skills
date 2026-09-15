#!/usr/bin/env python3
"""greet.py —— 猎聘「聊一聊」侦察 + 干跑预演 + 真发(2026-09-14)

🔴 红线(multi-platform-realsend 白名单口径):
- probe:只读打印详情页「聊一聊」按钮存在性与 data-params **键名**,零点击;
- dry:干跑预演——逐个导航岗位详情页,**只读**断言「聊一聊」
  (div.job-apply-operate a.btn-main)存在,生成打招呼拟稿,落总账
  (发送状态=未发送(干跑),话术列存拟稿),**全程不点「聊一聊」**;
- send:真发「聊一聊」(列表页锚定,2026-09-14 用户口径:搜索出列表 → 看这一批
  卡片 → 匹配的定位卡片 → 采集 → 点「聊一聊」→ 留在列表 → 下一张),双闸门
  缺一不可 —— CLI send 子命令 + config.json mode=real(mode=dry_run 时代码级
  拒绝,require_real_mode 先于一切闸门)。用户对猎聘单独明确说「可以真发」后
  才允许切 real(不沿用 BOSS/智联授权)。整轮只导航**一次**搜索列表页,之后按
  卡片根 data-tlg-ext 解码 jobId 定位卡片,CDP 悬停唤出**卡内**「聊一聊」直达
  发送(零导航,路径A);卡内无按钮才走详情页 a.btn-main 兜底(路径B,算导航
  预算)。真实点击的唯一目标 = [data-send-target] 标记(白名单之外的业务按钮
  永不点);点击发出的是账号预设招呼语。

侦察对象(全部勘测实证选择器):
- 详情页主按钮「聊一聊」:div.job-apply-operate a.btn-main
  (data-selector="chat-chat",data-params 含 jobId/jobKind/recruiterId/imId 等)
- 右侧招聘者卡「聊一聊」:section.recruiter-container a.btn-chat
- 旁边的「收藏」:div.job-apply-operate a.favor-box
- 列表卡片根 data-tlg-ext(URL 编码 JSON,含 jobId/jobKind)= 定位锚
  (2026-09-14 深夜实证,jobId=84666029 实读)
- 卡内直达:CDP 悬停卡片中心 1 秒内浮现可见 <span>聊一聊</span>(叶子 span
  无 class,按卡内文本恰等定位;未悬停时卡内不渲染该文本——同晚实证)
- 点击后权威回读:站内 IM 弹层 div.im-ui-chat-modal-container
  (2026-09-14 补测:风控后遗时弹层 60×0 零子节点不挂载)

每个动作前后查 safe.liepin.com 熔断(最高优先级);冷却期 24h 前置拒跑;
动作间隔 ≥60s(guard.pace_sleep 已钉死),单轮详情数走 detail_sample_cap,
send 单轮岗数 ≤2(min(max_n,2)),路径B 另有导航预算 ≤2(去+回)。

用法:
  greet.py probe                          # 侦察当前页(需已在详情页)
  greet.py probe --url <detail-url>       # 导航到详情页再侦察(吃导航预算)
  greet.py dry [--max 5]                  # 干跑预演(受单轮详情上限压顶,默认 ≤2)
  greet.py send [--max 1]                 # 🔴 真发「聊一聊」(双闸门;默认单岗试水,
                                          #    须用户在场,见 SKILL.md 真发小节)
"""

import argparse
import json
import os
import random
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge  # noqa: E402
import guard  # noqa: E402
import store  # noqa: E402
import lp_parse as lp  # noqa: E402


def _cfg():
    try:
        with open(bridge.CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def circuit_or_die(where):
    hostname = bridge.evaluate(guard.SAFE_CHECK_JS) or ""
    r = guard.check_safe(hostname)
    if r["verdict"] != "ok":
        guard.record_circuit()
        try:
            bridge.call("screenshot", {"format": "jpeg", "quality": 70,
                                       "path": f"/tmp/liepin-circuit-{int(time.time())}.jpg"})
        except SystemExit:
            pass
        raise SystemExit(f"✗ safe 熔断@{where}:{r['evidence']}。{r['action']}")
    url = bridge.page_url() or ""
    text = bridge.page_text() or ""
    r = guard.check_page(url, text)
    if r["verdict"] != "ok":
        guard.record_circuit()
        raise SystemExit(f"✗ 熔断@{where}:{r['evidence']}。{r['action']}")


# 干跑只读断言:详情页主按钮「聊一聊」div.job-apply-operate a.btn-main。
# 不点任何元素,纯 querySelector;data-params 不取值(账号上下文)。
DRY_ASSERT_JS = (
    "(()=>{const q=s=>document.querySelector(s);"
    "const btn=q('div.job-apply-operate a.btn-main');"
    "const t=btn?(btn.textContent||'').replace(/\\s+/g,' ').trim():null;"
    "return JSON.stringify({url:location.href,"
    "chat_exists:!!btn,chat_text:t})})()"
)


def _greeting_draft(job):
    """打招呼拟稿(模板兜底;真发版点「聊一聊」开 IM 弹层后再发,本期只拟稿)。"""
    title = (job.get("岗位") or "这个岗位").strip()
    company = (job.get("公司") or "贵司").strip()
    salary = (job.get("薪资") or "").strip()
    draft = f"您好,我对{company or '贵司'}的「{title}」岗位很感兴趣"
    if salary:
        draft += f",看到薪资{salary}与我的期望相符"
    return draft + ",方便的话想聊一聊岗位详情,期待您的回复,谢谢!"


def dry(max_n=5):
    """干跑预演:对总账 liepin discovered 岗位逐个导航详情页,只读断言
    「聊一聊」存在 → 拟稿 → 落账(发送状态=未发送(干跑),话术列存拟稿)。

    目标筛选:stage=discovered 且话术为空。
    注:collect 在 dry_run 下落账时已把发送状态写成「未发送(干跑)」,
    所以不能用「发送状态为空」筛;话术为空才是「还没预演过」的可靠信号。
    断言失败 → 发送状态记「失败」+ 事件,继续下一个;熔断(safe.liepin.com
    最高优先级)→ 立即整轮停止(circuit_or_die),不继续烧导航预算。
    单轮详情数走 guard.detail_sample_cap 硬上限(猎聘默认 ≤2),
    导航间隔 ≥60s(guard.pace_sleep)。全程不点按钮。
    """
    ok, why = guard.check_hours()
    if not ok:
        raise SystemExit(f"✗ 时段闸门:{why}")
    ok, why = guard.check_cooldown()
    if not ok:
        raise SystemExit(f"✗ 冷却期闸门:{why}")
    max_n = guard.detail_sample_cap(max_n)
    if max_n <= 0:
        raise SystemExit("✗ 详情取样上限为 0,本轮不跑")
    targets = [j for j in store.list_jobs()
               if j.get("stage") == "discovered" and not (j.get("话术") or "").strip()
               and j.get("匹配状态") == "通过"]   # match-rules:dry 也只预演通过岗
    if not targets:
        print("没有待预演的岗位(discovered 且话术为空)")
        return
    results = []
    login_checked = False
    for job in targets[:max_n]:
        rid, title = job.get("_rid"), job.get("岗位", "?")
        url = (job.get("JD链接") or "").strip()
        if not url:
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, "干跑预演失败:岗位记录无 JD链接")
            results.append({"rid": rid, "title": title, "ok": False, "why": "无JD链接"})
            print(json.dumps(results[-1], ensure_ascii=False))
            continue
        print(f"→ 导航 {url}", file=sys.stderr)
        bridge.navigate(url, new_tab=False)
        bridge.activate()
        guard.pace_sleep()   # 导航间隔 ≥60s(事故实录从严)
        circuit_or_die(f"导航后:{title}")
        if not login_checked:
            logged, why_l = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
            print(f"→ {why_l}", file=sys.stderr)
            if not logged:
                raise SystemExit(f"✗ 登录闸门:{why_l}")
            login_checked = True
        a = bridge.evaluate(DRY_ASSERT_JS)
        if isinstance(a, str):
            a = json.loads(a)
        circuit_or_die(f"断言后:{title}")
        if not a.get("chat_exists") or "聊一聊" not in (a.get("chat_text") or ""):
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, "干跑预演失败:「聊一聊」按钮未找到(只读断言)")
            results.append({"rid": rid, "title": title, "ok": False,
                            "why": "聊一聊按钮未找到", "url": a.get("url"),
                            "chat_text": a.get("chat_text")})
            print(json.dumps(results[-1], ensure_ascii=False))
            continue
        draft = _greeting_draft(job)
        store.set_job_fields(rid, {"发送状态": "未发送(干跑)", "话术": draft})
        store.add_event(rid, "干跑预演:「聊一聊」存在,拟稿已落话术列,未点击")
        results.append({"rid": rid, "title": title, "ok": True,
                        "chat_text": a["chat_text"], "draft": draft})
        print(json.dumps(results[-1], ensure_ascii=False))
    store.set_meta({"greet_dry_last": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "greet_dry_n": len(results)})
    ok_n = sum(1 for x in results if x.get("ok"))
    fail_n = len(results) - ok_n
    skip_n = len(targets) - len(results)
    print(json.dumps({"summary": {"total_targets": len(targets), "ran": len(results),
                                  "ok": ok_n, "fail": fail_n, "skipped": skip_n,
                                  "clicked": False}},
                     ensure_ascii=False))
    print(f"—— 干跑预演完成:{ok_n}/{len(results)} 通过,全程未点任何按钮")


# ---------- 真发「聊一聊」(multi-platform-realsend;列表页锚定,2026-09-14 用户口径) ----------
# 🔴 流程口径(用户 2026-09-14 指定,全平台统一):搜索出列表 → 看这一批卡片 →
# 匹配的定位卡片 → 采集 → 点「聊一聊」→ 留在列表 → 下一张。
# - 首导航 = 搜索列表页(每轮固定 1 次入口导航);此后**零导航投递为主**(卡内直达)。
# - 定位:卡片根 data-tlg-ext(URL 编码 JSON,含 jobId)解码比对总账 JD链接里的
#   jobId(/job/19<id> 族剥 19 前缀);对不上退标题 same_job 兜底;找不到卡 →
#   skip(not_in_list,列表 42 卡基本覆盖当前词的待发岗),不翻页、不烧导航预算。
# - 路径A(主,零导航):CDP 悬停卡片中心(只发 mouseMoved,绝不 press)→ 等 1s
#   卡内浮现「聊一聊」叶子 span(无 class,按卡内文本恰等定位)→ 标记 →
#   circuit_or_die → 真点 → circuit_or_die → 弹层判据(childElementCount>0)。
# - 路径B(兜底,吃导航预算):悬停后卡内无「聊一聊」→ 预算有余(去+回 2 次)才
#   same-tab 导航详情页,走既有 a.btn-main 断言+点击+弹层判据 → 回列表;
#   预算尽 → skip(nav_budget)。
# - 广告遮罩(adslot-sdk-dialog-modal,勘测实证盖满视口)会让悬停/点击坐标落在
#   遮罩上 → 宁停勿冲,停下让用户人工关闭后重跑,不点白名单外的广告关闭钮。

SEND_MARK = "[data-send-target]"   # 真发点击唯一入口:先给「聊一聊」打标记再 real-click(白名单)

# 路径A:悬停后在卡内找「聊一聊」叶子元素并打标(2026-09-14 深夜实证:叶子 span
# 无 class,定位按卡内文本**恰等**「聊一聊」;未悬停时卡内不渲染该文本)。
# 顺带识别「已沟通/继续沟通」文案(宁少勿多:命中才判已联系过,跳过不重复打扰)。
# %d = 卡片 DOM 序号(querySelectorAll 顺序,与 _find_card 的枚举一致)。
CARD_ACTION_MARK_JS = (
    "(()=>{const cs=[...document.querySelectorAll('div.job-card-pc-container')];"
    "const c=cs[%d];if(!c)return JSON.stringify({ok:false,reason:'no-card'});"
    "const norm=s=>s?(s||'').replace(/\\s+/g,' ').trim():'';"
    "const leaves=[...c.querySelectorAll('*')].filter(e=>!e.children.length);"
    "const hit=leaves.find(e=>norm(e.textContent)==='聊一聊');"
    "if(hit){hit.setAttribute('data-send-target','1');"
    "return JSON.stringify({ok:true,where:'card',text:'聊一聊'})}"
    "const done=leaves.find(e=>{const t=norm(e.textContent);"
    "return t&&(t.indexOf('已沟通')>=0||t.indexOf('继续沟通')>=0)});"
    "if(done)return JSON.stringify({ok:false,reason:'already',"
    "text:norm(done.textContent)});"
    "return JSON.stringify({ok:false,reason:'no-chat-in-card'})})()"
)

# 路径B:详情页主按钮「聊一聊」div.job-apply-operate a.btn-main(勘测实证)。
MARK_BTN_JS = (
    "(()=>{const b=document.querySelector('div.job-apply-operate a.btn-main');"
    "if(!b)return JSON.stringify({ok:false,reason:'no-btn'});"
    "b.setAttribute('data-send-target','1');"
    "return JSON.stringify({ok:true,text:(b.textContent||'').replace(/\\s+/g,' ').trim()})})()"
)
UNMARK_JS = ("(()=>{const e=document.querySelector('[data-send-target]');"
             "if(e)e.removeAttribute('data-send-target');return 'ok'})()")

# 点击后权威回读(强判据,勘测+2026-09-14 补测实证;路径A/B 共用):
# 站内 IM 弹层 div.im-ui-chat-modal-container 存在且 childElementCount>0 才算成功
# (证据 = 子节点数);容器 60×0/零子节点 = 弹层未挂载(风控后遗)→ 记失败,
# 不重试、不二次点击。
READBACK_JS = (
    "(()=>{const m=document.querySelector('div.im-ui-chat-modal-container');"
    "return JSON.stringify({url:location.href,"
    "im_modal_exists:!!m,"
    "im_modal_children:m?m.childElementCount:0})})()"
)

SKIPPED_TEXT = ("已沟通", "继续沟通")   # 按钮文案命中 = 已联系过,跳过不重复打扰
                                          # (点后真实文案未实测,宁少勿多;命中才跳)


def hover_card(idx):
    """CDP 悬停卡片中心:**只发 mouseMoved(button:none),绝不 press**。

    2026-09-14 深夜实证:悬停后 1 秒内卡内浮现可见「聊一聊」span;未悬停时
    卡内无该文本(DOM 不渲染或隐藏),必须先悬停再找。坐标取法与真点同源
    (bridge.element_pos:scrollIntoView instant 后取视口中心,防平滑滚动动画
    期间坐标落空)。"""
    pos = bridge.element_pos(
        js="document.querySelectorAll('div.job-card-pc-container')[%d]" % idx)
    if not pos:
        return None
    x = pos["x"] + random.randint(-3, 3)
    y = pos["y"] + random.randint(-3, 3)
    bridge.call("cdp", {"method": "Input.dispatchMouseEvent",
                        "params": {"type": "mouseMoved", "x": x, "y": y,
                                   "button": "none", "clickCount": 0}})
    return pos


def _job_id_of(job):
    """总账 JD链接里的 jobId(正则取,勘测实证两族):
    /a/<jobId>.shtml(猎头)直取;/job/19<jobId>.shtml(企业直招)剥「19」前缀
    (实测 jobId=84471501 → /job/1984471501.shtml)。异形保守返回空串,不猜。"""
    url = (job.get("JD链接") or "").strip()
    m = re.search(r"liepin\.com/a/(\d+)\.shtml", url)
    if m:
        return m.group(1)
    m = re.search(r"liepin\.com/job/(\d+)\.shtml", url)
    if m and len(m.group(1)) > 2:
        return m.group(1)[2:]      # kind=2:详情 URL = 19 + jobId
    return ""


def _find_card(job_id, title):
    """当前列表里定位岗位卡片:data-tlg-ext 解码 jobId 精确比对(定位锚),
    对不上退标题 same_job 兜底。返回卡片 DOM 序号;找不到返回 None
    (调用方 skip not_in_list——列表 42 卡基本覆盖当前词,不翻页不烧导航预算)。"""
    cards = lp.parse_cards(bridge.evaluate(lp.CARD_EXTRACT_JS))
    if job_id:
        for i, c in enumerate(cards):
            if c.get("job_id") == job_id:
                return i
    if title:
        for i, c in enumerate(cards):
            if lp.same_job(title, c.get("title") or ""):
                return i
    return None


def _nav(url, note, nav):
    """预算导航(路径B 专用):去/回各计 1 次,超预算返回 False(调用方 skip)。
    导航后 activate(后台标签懒加载被节流)+ ≥60s pace + circuit_or_die(导航后)。"""
    if nav["used"] + 1 > nav["budget"]:
        return False
    bridge.navigate(url, new_tab=False)
    bridge.activate()
    nav["used"] += 1
    guard.pace_sleep()
    circuit_or_die(f"{note}(兜底导航第{nav['used']}次)")
    return True


def _esc_close_modal():
    """IM 弹层挂载后按 Esc 关掉(非业务键事件,不点任何按钮;对齐智联「留在此页」
    的非业务关闭思路)。只在弹层确实挂载时调用——不派发多余键事件。
    Esc 是否真能关掉猎聘弹层未实测;关不掉时下一岗悬停无「聊一聊」会自动退化
    路径B(详情去回后列表全新),自愈不硬试。"""
    for _t in ("keyDown", "keyUp"):
        bridge.call("cdp", {"method": "Input.dispatchKeyEvent",
                            "params": {"type": _t, "key": "Escape", "code": "Escape",
                                       "windowsVirtualKeyCode": 27}})
    time.sleep(1.0)


def _fire_and_readback(rid, title, where):
    """标记后的真点 + 弹层回读 + 落账(SEND_MARK 唯一白名单入口;路径A/B 共用)。
    点击前/点击后 circuit_or_die 包夹;弹层挂载后 Esc 关掉留在列表。
    返回结果 dict;弹层未挂载记失败不重试;熔断走 circuit_or_die 整轮停。"""
    circuit_or_die(f"点击前:{title}")   # 最后一道熔断,过了才真点
    try:
        guard.send_count(1)
        bridge.real_click(SEND_MARK)
        time.sleep(3)
        circuit_or_die(f"点击后:{title}")
        rb = bridge.evaluate(READBACK_JS)
        if isinstance(rb, str):
            rb = json.loads(rb)
        mounted = bool(rb.get("im_modal_exists")) and int(rb.get("im_modal_children") or 0) > 0
        if mounted:
            store.mark_sent(rid, time.strftime("%Y-%m-%d %H:%M:%S"))
            store.add_event(rid, f"真发成功:{where},IM 弹层挂载"
                            f"(子节点 {rb.get('im_modal_children')})")
            r = {"rid": rid, "ok": True, "path": where,
                 "evidence": f"im_modal_children={rb.get('im_modal_children')}"}
        else:
            # 弹层未挂载(2026-09-14 实测 60×0 零子节点,风控后遗):
            # 记失败,不重试、不二次点击,留人工接管。
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, f"真发失败:{where},IM 弹层未挂载(容器零子节点),"
                            "不重试不二次点击,留人工接管")
            r = {"rid": rid, "ok": False, "path": where, "why": "弹层未挂载",
                 "readback": rb}
        if mounted:
            # 弹层盖在列表上会挡住下一岗的悬停坐标 → Esc 关掉留在列表
            _esc_close_modal()
            circuit_or_die(f"关弹层后:{title}")
        return r
    finally:
        try:
            bridge.evaluate(UNMARK_JS)
        except SystemExit:
            pass


def _word_of(job):
    """岗位来源词:新字段「来源搜索词」优先;老记录回退解析匹配理由里的 kw=...。"""
    w = (job.get("来源搜索词") or "").strip()
    if w:
        return w
    m = re.search(r"kw=([^;]+)", job.get("匹配理由") or "")
    return m.group(1).strip() if m else ""


def send(max_n=1):
    """🔴 真发「聊一聊」(列表页锚定)。双闸门:send 子命令本身 + config.mode=real
    (缺一拒绝)。统一序列:mode 联锁 → 时段 → 冷却期(24h 前置)→ 轮换词 →
    额度预检 → 登录闸门 → **一次**导航搜索列表(含广告遮罩探测,有遮罩即停)→
    持锁 → 逐岗(data-tlg-ext 定位卡 → 悬停唤出卡内「聊一聊」→ 标记 →
    circuit_or_die 包夹 → 真点 → 弹层判据 → 落账 → 岗间长尾;卡内无按钮走
    路径B 详情兜底,导航预算 ≤2)。弹层容器 childElementCount>0 才记成功;
    弹层未挂载 = 记失败不重试;熔断路径走 circuit_or_die(record_circuit +
    截图)整轮停,绝不重试。"""
    guard.require_real_mode()
    ok, why = guard.check_hours()
    if not ok:
        raise SystemExit(f"✗ 时段闸门:{why}")
    ok, why = guard.check_cooldown()
    if not ok:
        raise SystemExit(f"✗ 冷却期闸门:{why}")
    word, rot = guard.rotation_word()          # 队列与词绑定,防串词
    left, cap = guard.send_budget()
    if left <= 0:
        raise SystemExit(f"✗ 日发送额度已用完({cap});明日再战。")
    max_n = guard.nav_cap(max_n)               # 硬顶 ≤8(铁律)
    max_n = min(max_n, 2)                      # 🔴 真发单轮 ≤2 岗(spec multi-platform-realsend,
                                               #    严于 collect;路径A 零导航,岗数即主要节奏)
    if max_n <= 0:
        raise SystemExit("✗ 单轮上限压顶后为 0,本轮不跑")
    logged, why = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
    print(f"→ {why}", file=sys.stderr)
    if not logged:
        raise SystemExit(f"✗ 登录闸门:{why}")
    city = _cfg().get("search", {}).get("cities") or "上海"
    if isinstance(city, list):
        city = city[0] if city else "上海"

    # 首导航(每轮固定一次):搜索列表页。表外城市码 search_url 直接拒绝,不许猜。
    list_url = lp.search_url(word, city)
    print(f"→ 导航列表页(一次): {list_url}", file=sys.stderr)
    bridge.navigate(list_url, new_tab=False)
    bridge.activate()          # 后台标签懒加载被节流 + CDP 事件只发激活页
    guard.pace_sleep()         # 导航间隔 ≥60s(事故实录从严水位)
    circuit_or_die("列表导航后")
    ad = bridge.evaluate(guard.AD_PROBE_JS) or {}
    if ad.get("ad_exists"):
        # 广告遮罩盖满视口(勘测实证):悬停/点击坐标会落在遮罩上(补测点 IM 入口
        # 即被它挡掉)。宁停勿冲——不点白名单外的广告关闭钮,停下让用户人工关闭。
        raise SystemExit("✗ 检测到广告弹窗遮罩(adslot-sdk-dialog-modal),"
                         "悬停/点击坐标会落在遮罩上。请人工关闭广告后重跑 send"
                         "(宁停勿冲,不点白名单外的广告关闭钮)。")

    def _pending(w):
        return [j for j in store.list_jobs()
                if j.get("stage") == "discovered"
                and j.get("发送状态") in ("未发送(干跑)", "待发送", "")
                and _word_of(j) == w
                and j.get("匹配状态") == "通过"]   # 🔴 match-rules:只投「通过」,边缘/空值不投

    targets = _pending(word)
    # 边缘/未判定岗汇总(安全网:报给用户确认或改词,绝不自动投)
    edges = [{"公司": j.get("公司", ""), "岗位": j.get("岗位", ""),
              "理由": (j.get("匹配理由") or "").split(";匹配:")[-1]}
             for j in store.list_jobs()
             if j.get("stage") == "discovered"
             and j.get("发送状态") in ("未发送(干跑)", "待发送", "")
             and _word_of(j) == word and j.get("匹配状态") != "通过"]
    if edges:
        print("→ 边缘/未判定岗位(不自动投;说「这岗投」或改词后重判):", file=sys.stderr)
        for e in edges[:10]:
            print(f"   · {e['公司'][:14]} {e['岗位'][:18]} —— {e['理由'][:44]}", file=sys.stderr)
    if not targets:
        print(json.dumps({"ok": True, "word": word, "targets": 0,
                          "note": f"词「{word}」无待发岗位(全部终态或未采集);"
                                  f"跑 collect 采该词,或已投完等轮换"}, ensure_ascii=False))
        return

    # 🔴 导航预算:路径B 兜底导航(详情去+回)≤2;路径A 零导航不占池。
    # 首导航(列表页)是每轮固定入口,单独计,汇总如实上报总导航数。
    nav = {"budget": guard.nav_cap(2), "used": 0}
    results, sent, failed = [], 0, 0
    path_a = path_b = 0

    def _path_b(rid, title, url):
        """路径B:卡内悬停后无「聊一聊」→ 详情页 a.btn-main 兜底。
        前置预算预检(去+回 2 次);返回 (result, went)——went=False 表示
        没进详情(预算尽,无需回列表)。"""
        nonlocal path_b
        if nav["used"] + 2 > nav["budget"]:
            store.add_event(rid, "真发跳过:导航预算尽(nav_budget),不进详情兜底")
            return {"rid": rid, "ok": False, "why": "nav_budget"}, False
        if not _nav(url, f"兜底详情:{title}", nav):
            return {"rid": rid, "ok": False, "why": "nav_budget"}, False
        a = bridge.evaluate(DRY_ASSERT_JS)
        if isinstance(a, str):
            a = json.loads(a)
        circuit_or_die(f"断言后:{title}")
        if not a.get("chat_exists"):
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, "真发失败(路径B):「聊一聊」按钮未找到")
            return {"rid": rid, "ok": False, "path": "B", "why": "按钮未找到"}, True
        chat_text = a.get("chat_text") or ""
        if any(k in chat_text for k in SKIPPED_TEXT):
            store.mark_sent(rid, time.strftime("%Y-%m-%d %H:%M:%S"))
            store.add_event(rid, f"跳过:按钮文案「{chat_text}」=已联系过,不重复打扰")
            return {"rid": rid, "ok": True, "path": "B", "skipped": chat_text}, True
        if "聊一聊" not in chat_text:
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, f"真发失败(路径B):按钮文案异常「{chat_text}」,不敢点")
            return {"rid": rid, "ok": False, "path": "B", "why": "按钮文案异常",
                    "chat_text": chat_text}, True
        mk = bridge.evaluate(MARK_BTN_JS)
        if isinstance(mk, str):
            mk = json.loads(mk)
        if not mk.get("ok"):
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, f"真发失败(路径B):标记按钮失败 {mk.get('reason')}")
            return {"rid": rid, "ok": False, "path": "B", "why": "标记失败"}, True
        path_b += 1
        return _fire_and_readback(rid, title, "路径B:详情页聊一聊"), True

    store.browser_lock_acquire(wait_sec=30)
    try:
        for job in targets[:max_n]:
            rid, title = job.get("_rid"), job.get("岗位", "?")
            url = (job.get("JD链接") or "").strip()
            # 额度复检(逐岗,宁停勿冲)
            if guard.send_budget()[0] <= 0:
                store.add_event(rid, "真发跳过:日额度用完")
                results.append({"rid": rid, "ok": False, "why": "日额度用完,整轮停"})
                print(json.dumps(results[-1], ensure_ascii=False))
                break
            if not url:
                store.set_job_fields(rid, {"发送状态": "失败"})
                store.add_event(rid, "真发失败:无 JD链接")
                failed += 1
                continue
            # 定位卡片:data-tlg-ext jobId(兜底标题 same_job);找不到不翻页不烧预算
            idx = _find_card(_job_id_of(job), title)
            if idx is None:
                store.add_event(rid, "真发跳过:当前列表批未找到该岗位卡片"
                                "(not_in_list;不翻页不烧导航预算)")
                results.append({"rid": rid, "ok": False, "why": "not_in_list"})
                failed += 1
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            # 路径A:CDP 悬停卡片中心 → 卡内浮现「聊一聊」叶子 span
            circuit_or_die(f"悬停前:{title}")
            if not hover_card(idx):
                store.set_job_fields(rid, {"发送状态": "失败"})
                store.add_event(rid, "真发失败:卡片坐标取不到(悬停失败)")
                failed += 1
                results.append({"rid": rid, "ok": False, "why": "悬停失败"})
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            time.sleep(1.0)      # 悬停后 1 秒内浮现(2026-09-14 深夜实证)
            m = bridge.evaluate(CARD_ACTION_MARK_JS % idx)
            if isinstance(m, str):
                m = json.loads(m)
            if not isinstance(m, dict):
                m = {"ok": False, "reason": "unreadable"}
            if m.get("ok"):
                # 路径A:卡内直达(零导航)
                path_a += 1
                r = _fire_and_readback(rid, title, "路径A:卡内聊一聊(零导航)")
                results.append(r)
                print(json.dumps(r, ensure_ascii=False))
            elif m.get("reason") == "already":
                # 卡内文案已是已沟通/继续沟通 → 已联系过,不重复打扰
                store.mark_sent(rid, time.strftime("%Y-%m-%d %H:%M:%S"))
                store.add_event(rid, f"跳过:卡内文案「{m.get('text')}」"
                                "=已联系过,不重复打扰")
                results.append({"rid": rid, "ok": True, "skipped": m.get("text")})
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            elif m.get("reason") == "no-chat-in-card":
                # 路径B:悬停后卡内无「聊一聊」→ 详情页兜底(吃导航预算)
                r, went = _path_b(rid, title, url)
                results.append(r)
                print(json.dumps(r, ensure_ascii=False))
                if went and not _nav(list_url, "回列表", nav):
                    print("⚠ 回列表导航预算不足,本轮止于详情页", file=sys.stderr)
                    break
            else:
                # no-card(卡片消失)/ unreadable(DOM 读取异常):保守记失败,不盲走兜底
                store.set_job_fields(rid, {"发送状态": "失败"})
                store.add_event(rid, f"真发失败:卡内状态异常 {m.get('reason')!r},"
                                "不盲走详情兜底")
                failed += 1
                results.append({"rid": rid, "ok": False, "why": f"卡内状态异常:{m.get('reason')}"})
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            if r.get("skipped"):
                pass
            elif r.get("ok"):
                sent += 1
            else:
                failed += 1
            guard.pace_sleep()   # 岗间长尾(≥60s)
    finally:
        store.browser_lock_release()

    # 词终态:该词已无待发岗位且队里还有下一词 → 标记投完,下一轮自动切词
    nxt = ""
    if not _pending(word):
        q = rot.get("queue") or []
        if word in q and q.index(word) + 1 < len(q):
            guard.rotation_mark_done(word)
            nxt = q[q.index(word) + 1]
    store.set_meta({"send_last": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "send_word": word, "send_sent": sent, "send_failed": failed})
    print(json.dumps({"ok": True, "mode": "real",
                      "flow": "列表页锚定/悬停卡内聊一聊/详情兜底",
                      "word": word, "sent": sent, "failed": failed,
                      "edge_jobs": len(edges),
                      "skipped": sum(1 for x in results if x.get("skipped")),
                      "path_a": path_a, "path_b": path_b,
                      "navs_entry": 1, "navs_fallback": nav["used"],
                      "nav_budget": nav["budget"],
                      "next_word": nxt, "budget_left": guard.send_budget()[0]},
                     ensure_ascii=False, indent=1))


def main():
    p = argparse.ArgumentParser(
        description="猎聘「聊一聊」:probe 侦察 / dry 干跑预演(不点)/ send 真发(双闸门)")
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("probe", help="只读打印按钮存在性与 data-params 键名")
    pr.add_argument("--url", help="详情页 URL;不给则侦察当前标签页")
    d = sub.add_parser("dry", help="干跑预演:只读断言「聊一聊」+ 拟稿落账(不点;≥60s 间隔)")
    d.add_argument("--max", type=int, default=5, help="本轮最多预演几个岗位(受详情取样上限压顶)")
    sd = sub.add_parser("send", help="🔴 真发「聊一聊」(双闸门:还需 config.mode=real;须用户在场)")
    sd.add_argument("--max", type=int, default=1, help="本轮最多真发几个(默认 1=单岗试水)")
    args = p.parse_args()

    if args.cmd == "probe":
        ok, why = guard.check_hours()
        if not ok:
            raise SystemExit(f"✗ 时段闸门:{why}")
        ok, why = guard.check_cooldown()
        if not ok:
            raise SystemExit(f"✗ 冷却期闸门:{why}")
        if args.url:
            print(f"→ 导航 {args.url}", file=sys.stderr)
            bridge.navigate(args.url, new_tab=False)
            bridge.activate()
            guard.pace_sleep()
        circuit_or_die("导航后")
        logged, why = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
        print(f"→ {why}", file=sys.stderr)
        if not logged:
            raise SystemExit(f"✗ 登录闸门:{why}")

        probe = bridge.evaluate(lp.GREET_PROBE_JS)
        circuit_or_die("侦察后")
        print(json.dumps({
            "ok": True, "readonly": True, "clicked": False,
            "note": "本期只侦察不点击。「聊一聊」点击后行为未实测(预判开 IM 弹层);"
                    "真发需用户对猎聘单独授权后再开,不沿用 BOSS/智联授权。"
                    "data-params 只打印键名,不打印值(recruiterId/imId 属账号上下文)。",
            "login": logged, "probe": probe,
        }, ensure_ascii=False, indent=1))
    elif args.cmd == "dry":
        # dry 内部:时段+冷却期闸门、逐页 safe 熔断、首次详情页后登录闸门
        dry(max_n=args.max)
    elif args.cmd == "send":
        send(max_n=args.max)


if __name__ == "__main__":
    main()
