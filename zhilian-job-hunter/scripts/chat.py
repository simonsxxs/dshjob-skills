#!/usr/bin/env python3
"""chat.py —— 智联聊天页:scan(只读)/ collect(采集落账)/ prepare(上下文包)/ reply(干跑)

🔴 红线(multi-platform-dryrun):全程不向真实 HR 发任何消息。
- reply 默认干跑(打印拟稿清单);真发 = --send + config.mode=real 双闸门
  (multi-platform-realsend,用户对智联单独说「可以真发」后才切 real);
- 发送钮/输入框只在 reply --send(mode=real)路径使用;
- 联系资料授予(contact-policy,2026-09-15):索要简历卡的「同意」=
  偏好勾选(granted)×匹配状态通过×双闸门 全过才点;「拒绝」**任何时候
  都不点**;偏好唯一真源 = 人设 contact_policy(多选确认一次全平台遵循),
  本文件不存联系方式明文;智联微信/手机号交换卡未勘测,索要一律待人工;
- 允许的浏览器动作:导航、只读 evaluate、real-click 点开会话列表面板(浏览性质);
- 高风险话题(薪资/offer/违约/拒信)标「待人工」,不草拟、不受偏好覆盖;
- 真发需用户对智联单独明确授权,不沿用 BOSS 授权。

选择器全部实测(references/zhilian-survey-2026-09-13.md 第五节 +
「2026-09-14 消息泡实证」一节):
- 会话项 .im-session-item;聊天窗头部 .im-chat-header(__name/__job-title/__salary/
  __city/.im-chat-header__meta-text[0]=公司 [1]=HR头衔,title 属性是全称)
- 消息行 = .im-main-panel__timeline-inner 的**直接子代**(class 以 im-message 开头);
  🔴 .im-message 会嵌套重复(气泡内组件根又渲染一个 .im-message),
  全局 querySelectorAll('.im-message') 会把每条数两遍,必须只取直接子代
- 方向:气泡带 .im-message__bubble--me = 我方;系统提示行 im-message--tip;
  时间 .im-message__time;正文 .im-message__bubble-inner(textContent)
- 卡片:[card-type] 177=我方附件简历卡、11=HR索要简历卡(带拒绝/同意,永不点)
- 🔴 点开会话前必须 bridge.activate():后台标签 CDP 点击落空,面板不开(2026-09-14 probe 实测)
- 🔴 2026-09-15 用户实测:会话列表分「全部/未读/新招呼/沟通中/不合适」页签,
  处理**先「未读」后「全部」**;未读里处理过的会话会从列表消失,「全部」排序
  不固定(未读/已读变化即重排)⇒ 会话点击一律先重扫、按姓名+公司原子定位
  (PANEL_MARK),绝不沿用上一轮扫描的列表序号。

用法:
  chat.py scan [--no-nav]        # 只读列出会话列表(零点击)
  chat.py probe                  # 点开第一个会话,dump 聊天窗结构(勘测用,不写账)
  chat.py collect [--max N] [--index i]   # 先未读后全部,逐会话采集落账+规则草拟
  chat.py prepare [--out f]      # 待回复会话 → 上下文包(供 Agent 拟稿)
  chat.py reply [--drafts f]     # 干跑:打印拟稿清单(默认)
  chat.py reply --send [--drafts f]  # 🔴 真发(双闸门:--send + config.mode=real)
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge  # noqa: E402
import guard  # noqa: E402
import store  # noqa: E402

IM_URL = "https://i.zhaopin.com/im"
SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 🔴 2026-09-15 用户实测(已同步步骤登记/references):
# - 会话列表分页签「全部/未读/新招呼/沟通中/不合适」,处理顺序必须「未读」优先;
# - 未读页签里处理过的会话会从列表**消失** —— 边处理边缩短,列表序号必漂移;
# - 「全部」排序不固定,出现/处理未读都会触发重排。
# ⇒ 任何会话点击都必须先重扫、按身份(姓名+公司)在同一次 evaluate 里
#   原子定位并打标记再点,绝不沿用上一轮扫描的序号(同 greet.py 点卡教训)。
PANEL_MARK = "[data-chat-target]"   # 会话项/页签等会话面板内浏览性点击的统一标记

SCAN_JS = (
    "(()=>{const q=s=>[...document.querySelectorAll(s)];"
    "const t=e=>e?(e.textContent||'').replace(/\\s+/g,' ').trim():'';"
    "const tabs=q('.im-side-panel-tabs__tab').map(t);"
    "const sessions=q('.im-session-item').map(it=>({"
    "name:t(it.querySelector('.im-session-item__name')),"
    "company:t(it.querySelector('.im-session-item__company-name')),"
    "job:t(it.querySelector('.im-session-item__job')),"
    "salary:t(it.querySelector('.im-session-item__salary')),"
    "preview:t(it.querySelector('.im-session-item__preview-text')),"
    "time:t(it.querySelector('.im-session-item__time')),"
    "tag:t(it.querySelector('.im-session-item__tag'))"
    "}));"
    "return JSON.stringify({url:location.href,tabs:tabs,"
    "session_count:sessions.length,sessions:sessions})})()"
)

# collect 用:带列表序号 idx(点开按序号定位)
SCAN_IDX_JS = (
    "(()=>{const q=s=>[...document.querySelectorAll(s)];"
    "const t=e=>e?(e.textContent||'').replace(/\\s+/g,' ').trim():'';"
    "const sessions=q('.im-session-item').map((it,idx)=>({"
    "idx:idx,"
    "name:t(it.querySelector('.im-session-item__name')),"
    "company:t(it.querySelector('.im-session-item__company-name')),"
    "job:t(it.querySelector('.im-session-item__job')),"
    "salary:t(it.querySelector('.im-session-item__salary')),"
    "preview:t(it.querySelector('.im-session-item__preview-text')),"
    "time:t(it.querySelector('.im-session-item__time')),"
    "tag:t(it.querySelector('.im-session-item__tag'))"
    "}));"
    "return JSON.stringify({ok:true,count:sessions.length,sessions:sessions})})()"
)

# 聊天窗头部(2026-09-14 实证:meta-text 的 title 属性是公司/头衔全称,textContent 会截断)
HEAD_JS = (
    "(()=>{const h=document.querySelector('.im-chat-header');"
    "if(!h)return JSON.stringify({ok:false,reason:'no-header'});"
    "const gt=e=>e?((e.getAttribute('title')||(e.textContent||'').trim())):'';"
    "const tx=e=>e?(e.textContent||'').replace(/\\s+/g,' ').trim():'';"
    "const q=s=>h.querySelector(s);"
    "const metas=[...h.querySelectorAll('.im-chat-header__meta-text')].map(gt);"
    "return JSON.stringify({ok:true,"
    "name:gt(q('.im-chat-header__name')),"
    "company:metas[0]||'',hrTitle:metas[1]||'',"
    "jobTitle:tx(q('.im-chat-header__job-title')),"
    "salary:tx(q('.im-chat-header__salary')),"
    "city:tx(q('.im-chat-header__city')),"
    "headText:tx(h).slice(0,200)})})()"
)

# 消息流(2026-09-14 消息泡实证,见 references 同名言):
# 只取 .im-main-panel__timeline-inner 直接子代;.im-message 嵌套重复是坑;
# 方向看气泡 .im-message__bubble--me;回执 .im-message__receipt 在 bubble-inner 外,天然剥离。
MSGS_JS = (
    "(()=>{const inner=document.querySelector('.im-main-panel__timeline-inner');"
    "if(!inner)return JSON.stringify({ok:false,reason:'no-timeline'});"
    "const t=e=>e?(e.textContent||'').replace(/\\s+/g,' ').trim():'';"
    "const msgs=[];"
    "for(const row of inner.children){"
    "const cls=String(row.className||'');"
    "if(cls.includes('history-tip'))continue;"          # 「以下是90天内的聊天消息」
    "if(!cls.startsWith('im-message'))continue;"
    "const time=t(row.querySelector(':scope > .im-message__time'));"
    "const bubble=row.querySelector(':scope > .im-message__bubble');"
    "const isMe=!!(bubble&&String(bubble.className).includes('im-message__bubble--me'));"
    "let dir=isMe?'我':'HR',text='';"
    "if(cls.includes('im-message--tip')){"
    "dir='系统';text=t(row.querySelector('.im-message__toast'))||t(row);"
    "}else{"
    "text=t(row.querySelector('.im-message__bubble-inner'));"
    "const card=row.querySelector('[card-type]');"
    "const ct=card?card.getAttribute('card-type'):'';"
    "if(ct==='177')text='[附件简历] '+text;"
    "else if(ct==='11'){text=text.replace(/\\s*拒绝\\s*同意\\s*$/,'').trim();"  # 索要卡按钮文案不入正文
    "text='[索要简历卡] '+text;}"           # 标记供 draft_reply 判定;「同意」点击归 _exec_agree(偏好门控)
    "}"
    "if(time)text=text.replace(time,'').trim();"
    "if(!text)continue;"
    "msgs.push({dir:dir,time:time,text:text.slice(0,500)});"
    "}"
    "return JSON.stringify({ok:true,count:msgs.length,msgs:msgs.slice(-60)})})()"
)

# ---------- 高风险词表(同 BOSS 模板,唯一一份) ----------
RISK_WORDS = ["薪资", "待遇", "offer", "OFFER", "违约", "底薪", "提成", "期权",
              "多少钱", "期望工资", "期望薪资"]
RESUME_WORDS = ["简历", "CV", "cv"]
# 「电话」单字不进联系词 —— 「电话沟通」是约聊场景(同 BOSS 注释)
CONTACT_WORDS = ["微信", "vx", "VX", "wx", "WX", "留个电话", "电话号码", "留个手机",
                 "手机号", "联系方式"]
TIME_WORDS = ["方便", "时间", "电话", "沟通", "聊聊", "面试", "几点", "明天", "下午", "上午"]
# 拒信识别(2026-09-15 实操发现):HR 婉拒后再自动回「很感兴趣」很尴尬,
# 一律待人工(要回也是礼貌致谢,由人决定)
REJECT_WORDS = ["很遗憾", "不匹配", "祝早日", "祝您早日", "找到心仪",
                "另行投递", "后续有合适", "暂停推进"]

# ---------- 联系资料授予(contact-policy,2026-09-15) ----------
# 偏好唯一真源在人设(contact_policy,多选确认一次全平台遵循);本文件不存
# 联系方式明文 —— 授予动作 = 点击平台交换按钮,内容平台自带。
ACTION_AGREE = "[同意简历-自动]"            # 动作型草稿标记(reply --send 识别)
AGREE_BTN = ".im-msg-11__btn--agree"       # 勘测实证 2026-09-15(拒绝=--refuse,🔴 永不点)
# 🔴 智联微信/手机号交换卡未勘测到样本:即使偏好勾选,索要微信/手机号也一律
# 待人工(reason=按钮未勘测);勘测补证后再放开。


def _grant_policy():
    """读人设 contact-policy 生效矩阵 {简历,微信,手机号};读取失败全 False(保守)。"""
    try:
        d = _persona_cli("contact-policy")
        ge = d.get("grant_effective") or {}
    except (SystemExit, OSError, subprocess.TimeoutExpired, ValueError):
        return {"简历": False, "微信": False, "手机号": False}
    return {"简历": bool(ge.get("简历")), "微信": bool(ge.get("微信")),
            "手机号": bool(ge.get("手机号"))}


def now_str():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def now_short():
    return time.strftime("%H:%M")


def _ev(code):
    """bridge.evaluate 归一(dict 直返;JSON 字符串解析)。"""
    raw = bridge.evaluate(code)
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and not raw.lstrip().startswith(("{", "[")):
        return {"raw": raw}
    return json.loads(raw)


def _gates():
    """时段闸门 + 熔断 + 登录闸门(collect/probe 共用)。"""
    ok, why = guard.check_hours()
    if not ok:
        raise SystemExit(f"✗ 时段闸门:{why}")
    url = bridge.page_url() or ""
    if "i.zhaopin.com" not in url:
        raise SystemExit(f"✗ 当前页不是智联 IM 页: {url}")
    text = bridge.page_text() or ""
    r = guard.check_page(url, text)
    if r["verdict"] != "ok":
        raise SystemExit(f"✗ 熔断:{r['evidence']}。{r['action']}")
    logged, why = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
    print(f"→ {why}", file=sys.stderr)
    if not logged:
        raise SystemExit(f"✗ 登录闸门:{why}")


def _goto_im(no_nav=False):
    """到 IM 页;导航前先锚定我们自己的智联页签(绝不动用户其他页签,
    同 greet select_tab 护栏教训);导航后激活标签(后台标签 CDP 点击
    落空,2026-09-14 实测)。"""
    if not no_nav:
        anchored = False
        for dom in ("i.zhaopin.com", "www.zhaopin.com"):
            try:
                bridge.select_tab(dom)
                if "zhaopin.com" in (bridge.page_url() or ""):
                    anchored = True
                    break
            except SystemExit:
                continue
        if not anchored:
            raise SystemExit("✗ 没有可锚定的智联页签(搜索/IM 均无);"
                             "先手动打开任一智联页再跑,避免动你其他页签")
        print(f"→ 导航 {IM_URL}", file=sys.stderr)
        bridge.navigate(IM_URL, new_tab=False)
        guard.pace_sleep()
    bridge.activate()
    time.sleep(1)


def _raw_of(r):
    """_ev 结果还原成裸字符串('ok'/'not-found' 等标记点击 JS 的返回)。"""
    return r.get("raw") if isinstance(r, dict) else r


def _js_str(s):
    """字符串安全嵌入 JS(字面中文,不转 \\uXXXX,便于日志核对)。"""
    return json.dumps(s, ensure_ascii=False)


def _unmark_panel():
    try:
        bridge.evaluate('(()=>{const e=document.querySelector("[data-chat-target]");'
                        'if(e)e.removeAttribute("data-chat-target");return "ok"})()')
    except SystemExit:
        pass


def _key(it):
    """会话身份键(姓名+公司+岗位):列表重排/未读消失后仍稳定的定位依据。"""
    return ((it.get("name") or "").strip(), (it.get("company") or "").strip(),
            (it.get("job") or "").strip())


def _click_tab(label):
    """切换会话列表分类页签(未读/全部;浏览性质,统一 PANEL_MARK 标记)。

    页签结构勘测实证:references/zhilian-survey-2026-09-13.md 第五节
    (全部/未读/新招呼/沟通中/不合适)。找不到返回 'no-tab',调用方降级继续。
    """
    r = _ev(
        "(()=>{const tab=[...document.querySelectorAll('.im-side-panel-tabs__tab')]"
        ".find(t=>(t.textContent||'').replace(/\\s+/g,'').indexOf("
        + _js_str(label.replace(" ", "")) + ")>=0);"
        "if(!tab)return 'no-tab';"
        "tab.setAttribute('data-chat-target','1');return 'ok'})()")
    if _raw_of(r) != "ok":
        _unmark_panel()
        return "no-tab"
    try:
        bridge.real_click(PANEL_MARK)
    except SystemExit:
        time.sleep(2)
        try:
            bridge.real_click(PANEL_MARK)
        except SystemExit:
            return "tab_click_failed"
    finally:
        _unmark_panel()
    time.sleep(1.5)
    return "ok"


def _click_session(name, company=""):
    """按身份(姓名,辅以公司)原子定位会话并 real-click 点开(浏览性质,红线允许)。

    🔴 绝不按列表序号点:未读页签处理过的会话会消失、全部页签会重排,
    序号在两次扫描之间必然漂移(2026-09-15 实测)。定位+核对+打标记必须在
    同一次 evaluate 里完成,消除读点竞态(同 greet.py 点卡教训)。
    """
    js = ("(()=>{const t=e=>e?(e.textContent||'').replace(/\\s+/g,' ').trim():'';"
          "const items=[...document.querySelectorAll('.im-session-item')];"
          "const nameOf=it=>t(it.querySelector('.im-session-item__name'));"
          "const compOf=it=>t(it.querySelector('.im-session-item__company-name'));"
          "const want=" + _js_str((name or "").strip()) + ";"
          "const comp=" + _js_str((company or "").strip()) + ";"
          "let hit=items.filter(it=>nameOf(it)===want);"
          "if(!hit.length)hit=items.filter(it=>want&&nameOf(it)&&nameOf(it).indexOf(want)>=0);"
          "if(hit.length>1&&comp){const f=hit.filter(it=>compOf(it).indexOf(comp)>=0);"
          "if(f.length)hit=f;}"
          "const li=hit[0];"
          "if(!li)return 'not-found';"
          "li.setAttribute('data-chat-target','1');return 'ok'})()")
    r = _ev(js)
    if _raw_of(r) != "ok":
        _unmark_panel()
        return _raw_of(r) or "not-found"
    try:
        bridge.real_click(PANEL_MARK)
    except SystemExit:
        time.sleep(2)
        try:
            bridge.real_click(PANEL_MARK)  # 重试点同一会话是幂等的
        except SystemExit:
            return "locate_failed"   # 标记丢失(列表重渲染),交调用方记失败继续
    finally:
        _unmark_panel()
    time.sleep(3)
    return "ok"


def _fetch_head():
    return _ev(HEAD_JS)


def _fetch_msgs():
    d = _ev(MSGS_JS)
    if not d.get("ok"):
        raise SystemExit(f"✗ 读消息流失败: {d}")
    return d["msgs"]


def merge_messages(msgs):
    """消息渲染成累积单元格,每条一行带 [HR]/[我]/[系统] 方向标记(同 BOSS)。"""
    lines = []
    for m in msgs:
        text = (m.get("text", "") or "").strip()
        if not text:
            continue
        tm = (m.get("time", "") or "").strip()
        head = f"[{tm}] " if tm else ""
        lines.append(f"{head}[{m.get('dir', '?')}] {text}")
    return "\n".join(lines)


def draft_reply(hr_texts, linked=True, match_status="", grant=None):
    """规则引擎(contact-policy 偏好化):返回 (回复状态, 草拟文本, 原因)。

    顺序(高风险最优先,偏好只作用于「索要」类):
    - 高风险(薪资/offer/违约) → 待人工(偏好不覆盖)
    - 拒信(很遗憾/不匹配/祝早日…) → 待人工(2026-09-15 实操教训)
    - 索要简历卡([索要简历卡] 标记):偏好勾选 且 匹配状态==通过
      → 动作草稿 [同意简历-自动](执行=点「同意」,非打字);
      否则待人工(原因:未勾选/匹配非通过/纯文字索要无交换卡)
    - 索要微信/手机号:🔴 智联交换卡未勘测 → 一律待人工
      (原因区分 未勾选 / 按钮未勘测)
    - 未关联岗位(非索要类) → 未回复,只采不回
    - 约时间/一般问候 → 模板草拟
    """
    grant = grant or {}
    text = " ".join(hr_texts[-3:])
    if not text.strip():
        return "未回复", "", ""
    if any(w in text for w in RISK_WORDS):
        return "待人工", "", "高风险话题(薪资/offer类),偏好不覆盖"
    if any(w in text for w in REJECT_WORDS):
        return "待人工", "", "拒信,不自动回(2026-09-15 实操教训)"
    wants_card = "[索要简历卡]" in text
    if wants_card or any(w in text for w in RESUME_WORDS):
        if wants_card and grant.get("简历") and match_status == "通过":
            return "草拟", ACTION_AGREE, "授予:简历×偏好勾选×匹配通过"
        if not wants_card:
            return "待人工", "", "纯文字索要简历(无交换卡),人工发"
        why = ("偏好未勾选/未确认「简历」" if not grant.get("简历")
               else f"匹配状态={match_status or '无匹配标'}≠通过")
        return "待人工", "", "索要简历:" + why
    hit_wx = any(w in text for w in ("微信", "vx", "VX", "wx", "WX"))
    hit_ph = any(w in text for w in ("电话号码", "手机号", "留个手机", "留个电话"))
    if hit_wx or hit_ph or "联系方式" in text:
        item = "微信" if hit_wx else ("手机号" if hit_ph else "")
        # 🔴 勾选了也一样:智联交换卡未勘测到样本,先人工
        if not item or not grant.get(item):
            return "待人工", "", "索要" + (item or "联系方式") + ":偏好未勾选/未确认"
        return "待人工", "", "索要" + item + ":交换卡未勘测,暂人工"
    if not linked:
        return "未回复", "", ""
    if any(w in text for w in TIME_WORDS):
        return ("草拟",
                "您好,感谢您的回复!我这边时间比较灵活,您方便的时间都可以,期待与您进一步沟通。", "")
    return ("草拟",
            "您好,感谢您的回复!我对这个职位很感兴趣,期待与您进一步沟通。", "")


def probe():
    """勘测:点开第一个会话,dump 聊天窗结构(不写账)。"""
    _goto_im()
    _gates()
    d = _ev(SCAN_IDX_JS)
    if not d.get("sessions"):
        raise SystemExit("没有会话可探测")
    store.browser_lock_acquire(wait_sec=30)   # 写屏幕(点会话)持锁
    try:
        bridge.activate()   # 🔴 不激活点了没反应(2026-09-14 实测)
        first = d["sessions"][0]
        r = _click_session(first.get("name", ""), first.get("company", ""))
        if r != "ok":
            raise SystemExit(f"✗ 定位第一个会话失败:{r}(列表可能刚重排,重跑一次)")
        head = _fetch_head()
        msgs = _fetch_msgs()
    finally:
        store.browser_lock_release()
    struct = _ev(
        "(()=>{const inner=document.querySelector('.im-main-panel__timeline-inner');"
        "if(!inner)return JSON.stringify({err:'no-timeline'});"
        "return JSON.stringify({kids:[...inner.children].map(c=>String(c.className))})})()")
    print(json.dumps({"head": head, "msgCount": len(msgs),
                      "first2": msgs[:2], "last2": msgs[-2:],
                      "timelineKids": struct}, ensure_ascii=False, indent=1))


def _collect_one(it, results, grant=None):
    """点开单个会话 → 核对头部姓名 → 采集双方消息 → 落总账 → 规则草拟。

    点开失败(定位不到/面板没切对)记 error 返回,不中断整轮。
    grant:人设 contact-policy 生效矩阵(collect 每轮读一次传入)。
    """
    guard.pace_sleep()          # 点会话按浏览动作记账,间隔 ≥20s
    bridge.activate()           # 🔴 后台标签 CDP 点击落空(2026-09-14 实测)
    loc = _click_session(it.get("name", ""), it.get("company", ""))
    if loc != "ok":
        results.append({**it, "error": "locate_failed", "locate": loc})
        print(json.dumps(results[-1], ensure_ascii=False))
        return
    head = _fetch_head()
    # 核对:聊天窗头部姓名必须与会话项一致,否则面板没切过去(宁可跳过不乱采)
    if not head.get("ok") or (it.get("name") and it["name"] not in head.get("name", "")):
        results.append({**it, "error": "panel_mismatch",
                        "head": (head.get("name") or head.get("reason"))})
        print(json.dumps(results[-1], ensure_ascii=False))
        return
    msgs = _fetch_msgs()
    hr_texts = [m["text"] for m in msgs if m["dir"] == "HR"]
    company = head.get("company") or it.get("company") or "?"
    title = head.get("jobTitle") or it.get("job") or "?"
    city = head.get("city") or ""
    merged = merge_messages(msgs)
    rid = store.upsert_chat(company, title, city, it["name"] or "?",
                            merged, now_str(), status="未回复")
    # 关联岗位 + 匹配状态(match-rules 接缝:授予的信任基础就是投递链打的匹配标)
    jrid = store.find_job(company, title)
    linked = bool(jrid)
    match_status = (store.get_job(jrid).get("匹配状态", "") if jrid else "")
    status, draft, why = draft_reply(hr_texts, linked=linked,
                                     match_status=match_status, grant=grant)
    if draft:
        cur = store.get_chat(rid)
        cell = (cur.get("消息内容", "") or "") + f"\n[草拟 {now_short()}] {draft}"
        store.set_messages(rid, cell, now_str())
    elif why and status == "待人工":
        cur = store.get_chat(rid)
        cell = (cur.get("消息内容", "") or "") + f"\n[待人工 {now_short()}] {why}"
        store.set_messages(rid, cell, now_str())
    store.set_reply_status(rid, status)
    results.append({**it, "company": company, "title": title, "linked": linked,
                    "match": match_status or "-",
                    "record": rid, "msgs": len(msgs),
                    "replyStatus": status, "draft": draft, "why": why})
    print(json.dumps(results[-1], ensure_ascii=False))


def collect(max_n=10, index=None):
    """先「未读」页签、后「全部」页签,逐会话按身份原子定位采集落账。

    🔴 2026-09-15 用户实测平台行为(处理逻辑按此设计):
    - 未读页签里处理过的会话会从列表消失 → 未读列表边处理边缩短;
    - 「全部」排序不固定,未读/已读变化即触发重排。
    所以:① 先切「未读」页签优先处理;② 每次点开前都重新扫描当前列表,
    取第一个「未处理身份」的会话,按姓名+公司原子定位点击 —— 绝不缓存
    序号;③ 已处理身份(含失败)记入 done 集合,两板块间自然去重、必终止。

    index=列表序号时只采当前列表该序号的会话(勘测/复测用;仍是身份点击)。
    max_n 是两板块合计的采集上限。
    """
    _goto_im()
    _gates()
    results = []
    grant = _grant_policy()   # 人设授予偏好每轮读一次(现场改档下轮生效)
    store.browser_lock_acquire(wait_sec=30)   # 写屏幕(切页签/逐会话点开)持锁
    try:
        if index is not None:
            d = _ev(SCAN_IDX_JS)
            items = [it for it in (d.get("sessions") or []) if it["idx"] == index]
            if not items:
                raise SystemExit(f"✗ 序号 {index} 不存在(共 {d.get('count')} 个会话)")
            _collect_one(items[0], results, grant=grant)
        else:
            done = set()   # 已处理(含失败)身份键;列表怎么重排都不重采
            for phase in ("未读", "全部"):
                if len(results) >= max_n:
                    break
                tr = _click_tab(phase)
                if tr != "ok":
                    # 页签缺失/点击失败 → 降级:未读缺失直接做全部;全部缺失则本轮结束
                    print(f"⚠️ 「{phase}」页签切换失败({tr}),"
                          + ("跳过该板块" if phase == "未读" else "结束本轮"),
                          file=sys.stderr)
                    if phase == "未读":
                        continue
                    break
                while len(results) < max_n:
                    d = _ev(SCAN_IDX_JS)   # 🔴 每轮重扫:未读会消失、全部会重排
                    pend = [it for it in (d.get("sessions") or [])
                            if _key(it) not in done]
                    if not pend:
                        break
                    it = pend[0]
                    done.add(_key(it))    # 先记键再处理,失败也不会死循环
                    _collect_one(it, results, grant=grant)
    finally:
        store.browser_lock_release()
    store.set_meta({"chat_last_collect": now_str(), "chat_collect_n": len(results),
                    "chat_collect_phases": "未读→全部"})
    return results


# ---------- prepare:上下文包(人设走 job-persona CLI,跨 skill 唯一入口) ----------

def _persona_cli(cmd):
    cfg = {}
    try:
        with open(os.path.join(SKILL_DIR, "config.json"), encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, json.JSONDecodeError):
        pass
    script = os.path.normpath(os.path.join(
        SKILL_DIR, (cfg.get("persona") or {}).get("path") or "../job-persona",
        "scripts", "persona.py"))
    p = subprocess.run([sys.executable, script, cmd],
                       capture_output=True, text=True, timeout=15)
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise SystemExit(f"✗ persona.py {cmd} 无 JSON 输出: {p.stdout[:200]} {p.stderr[:200]}")


def prepare(out_path=None):
    """待回复会话 → 上下文包(JSON)。高风险与未关联岗位的会话不进包。"""
    comp = _persona_cli("completeness")
    persona = _persona_cli("summary")
    full = _persona_cli("get")
    packs = []
    for rec in store.list_chats():
        if rec.get("回复状态", "") != "未回复":
            continue
        company, title = rec.get("公司", ""), rec.get("岗位", "")
        jrid = store.find_job(company, title)
        if not jrid:
            continue  # 未关联岗位:只采不回
        msg = rec.get("消息内容", "") or ""
        hr_lines = [l for l in msg.splitlines() if "[HR] " in l]
        recent = hr_lines[-3:]
        text = " ".join(recent)
        if any(w in text for w in RISK_WORDS + RESUME_WORDS + CONTACT_WORDS):
            continue  # 高风险 → 待人工,不进包
        job = store.get_job(jrid)
        packs.append({"rid": rec.get("_rid", ""), "company": company,
                      "hr": rec.get("HR", ""), "title": title,
                      "city": rec.get("城市", ""), "salary": job.get("薪资", ""),
                      "hr_recent": recent,
                      "jd": (job.get("职位描述", "") or "")[:500],
                      "match_reason": job.get("匹配理由", "")})
    out = {"persona_complete": comp.get("complete"),
           "persona_missing": comp.get("missing"),
           "persona": persona,
           "resume_text": (full.get("resume_text", "") or "")[:2000],
           "conversations": packs}
    s = json.dumps(out, ensure_ascii=False, indent=1)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(s)
        print(f"✓ 上下文包 {len(packs)} 条会话 → {out_path}")
    if not comp.get("complete"):
        print("⚠️ 人设档案不全,拟稿将退回模板(不像本人)。缺:"
              + "、".join(comp.get("missing") or []))
    if not packs:
        print("没有待回复且可自动回的会话(未关联/高风险/无新消息的已排除)")
    print(s if not out_path else json.dumps(
        {"persona_complete": comp.get("complete"), "count": len(packs)},
        ensure_ascii=False))
    return out


# ---------- 真发回复(multi-platform-realsend;双闸门:--send + config.mode=real) ----------

INPUT_SEL = "textarea.im-sender__input"     # 勘测实证(2026-09-14);真发唯一输入框
SEND_BTN_SEL = ".im-sender__send-btn"       # 勘测实证;真发唯一发送钮

INPUT_STATE_JS = (
    "(()=>{const ta=document.querySelector('%s');const b=document.querySelector('%s');"
    "return JSON.stringify({has_input:!!ta,value:ta?ta.value.slice(0,80):'',"
    "has_btn:!!b,btn_disabled:b?(b.disabled||b.getAttribute('disabled')!==null):null})"
    "})()" % (INPUT_SEL, SEND_BTN_SEL)
)

# 「同意简历」授予(contact-policy):状态探测 + 按钮标记。🔴 标记 JS 只认
# --agree;--refuse(拒绝)永不标记、永不点(红线)。
AGREE_STATE_JS = (
    "(()=>{const inner=document.querySelector('.im-main-panel__timeline-inner');"
    "if(!inner)return JSON.stringify({err:'no-timeline'});"
    "return JSON.stringify({"
    "agree_btn:!!inner.querySelector('.im-msg-11__btn--agree'),"
    "cards177:inner.querySelectorAll('[card-type=\"177\"]').length,"
    "cards11:inner.querySelectorAll('[card-type=\"11\"]').length})})()"
)

AGREE_MARK_JS = (
    "(()=>{const inner=document.querySelector('.im-main-panel__timeline-inner');"
    "if(!inner)return 'no-timeline';"
    "const rows=[...inner.children].filter(r=>String(r.className||'')"
    ".startsWith('im-message'));"
    "for(let i=rows.length-1;i>=0;i--){"
    "const b=rows[i].querySelector('.im-msg-11__btn--agree');"
    "if(b){b.setAttribute('data-chat-target','1');return 'ok'}}"
    "return 'no-agree-btn'})()"
)


def _find_session(hr="", company=""):
    """在会话列表里找目标会话:先按 HR 名,再按公司。找不到返回 None。"""
    d = _ev(SCAN_IDX_JS)
    items = d.get("sessions") or []
    for it in items:
        if hr and hr in (it.get("name") or ""):
            return it
    for it in items:
        if company and company in (it.get("company") or ""):
            return it
    return None


def _exec_agree(rid, company, title):
    """执行「同意简历」授予:复验偏好+匹配 → 点 11 卡「同意」(🔴 永不点拒绝)
    → 177 简历卡权威回读 → 落账。返回 (ok, why)。

    复验不通过/回读不见我方简历卡都不记账为成功(宁失败不误记)。"""
    g = _grant_policy()          # 发送现场重读偏好:现场改档即时生效
    if not g.get("简历"):
        return False, "复验不过:偏好未勾选/未确认「简历」(现场改档即时生效)"
    jrid = store.find_job(company, title)
    mst = (store.get_job(jrid).get("匹配状态", "") if jrid else "")
    if mst != "通过":
        return False, f"复验不过:匹配状态={mst or '无'}≠通过"
    pre = _ev(AGREE_STATE_JS)
    if not pre.get("agree_btn"):
        return False, "无可处理的「同意」按钮(已同意过或非卡片索要)"
    r = _ev(AGREE_MARK_JS)
    if _raw_of(r) != "ok":
        return False, "定位「同意」钮失败:" + str(_raw_of(r))
    try:
        bridge.real_click(PANEL_MARK)
    except SystemExit:
        time.sleep(2)
        try:
            bridge.real_click(PANEL_MARK)
        except SystemExit:
            return False, "「同意」钮点击失败(标记丢失,列表可能重渲染)"
    finally:
        _unmark_panel()
    time.sleep(3)
    post = _ev(AGREE_STATE_JS)
    if post.get("cards177", 0) > pre.get("cards177", 0):
        ts = now_str()
        cur = store.get_chat(rid)
        cell = (cur.get("消息内容", "") or "") + \
            f"\n[{now_short()}] [我] [同意简历] 发送附件简历(177卡回读确认)"
        store.set_messages(rid, cell, ts)
        store.set_reply_status(rid, "已回复", ts)
        return True, "已点「同意」,我方 177 简历卡回读确认"
    return False, "回读未见新增我方简历卡(177),未记账,请人工核对"


def _send_targets(targets):
    """真发回复统一序列:定位会话 → 核对面板 → 输入(INPUT_SEL)→ 发送钮解禁
    复核 → real_click(SEND_BTN_SEL)→ 消息流权威回读(我方文本前缀匹配)→
    落账已回复+消息回写。判据不命中记失败,不凭点击返回 ok 记账。"""
    guard.require_real_mode()
    ok, why = guard.check_hours()
    if not ok:
        raise SystemExit(f"✗ 时段闸门:{why}")
    _goto_im()
    _gates()
    results = []
    store.browser_lock_acquire(wait_sec=30)
    try:
        for t in targets:
            rid = t["rid"]
            hr, company, draft = t.get("hr", ""), t.get("company", ""), (t.get("draft") or "").strip()
            if not draft:
                results.append({**t, "ok": False, "why": "空稿"})
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            if any(w in draft for w in RISK_WORDS):
                print(f"⚠️ 草稿含高风险词(薪资类),本条发送前请人工复核:{company}/{hr}",
                      file=sys.stderr)
            it = _find_session(hr, company)
            if not it:
                store.set_reply_status(rid, "失败")
                results.append({**t, "ok": False, "why": "会话列表找不到该 HR/公司"})
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            guard.pace_sleep()
            bridge.activate()            # 🔴 后台标签 CDP 点击落空(2026-09-14 实测)
            # 🔴 不按 it["idx"] 点:上一条发送后列表已重排,序号随时漂移
            # (2026-09-15 实测);用刚现找现得的身份(姓名+公司)原子定位
            loc = _click_session(it.get("name", "") or hr,
                                 it.get("company", "") or company)
            if loc != "ok":
                store.set_reply_status(rid, "失败")
                results.append({**t, "ok": False, "why": "locate_failed",
                                "locate": loc})
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            head = _fetch_head()
            if not head.get("ok") or (hr and hr not in (head.get("name") or "")):
                store.set_reply_status(rid, "失败")
                results.append({**t, "ok": False, "why": "panel_mismatch",
                                "head": head.get("name") or head.get("reason")})
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            # 授予动作分支(contact-policy):点「同意」发简历,不走输入框
            if draft.startswith("[同意简历"):
                ok2, why2 = _exec_agree(rid, head.get("company") or company,
                                        head.get("jobTitle") or "")
                if not ok2:
                    store.set_reply_status(rid, "失败")
                results.append({**t, "ok": ok2,
                                **({"sent": "同意简历"} if ok2 else {"why": why2})})
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            pre = _fetch_msgs()
            bridge.type_text(INPUT_SEL, draft)
            time.sleep(1)
            st = _ev(INPUT_STATE_JS)
            if not st.get("has_input") or draft[:6] not in (st.get("value") or ""):
                store.set_reply_status(rid, "失败")
                results.append({**t, "ok": False, "why": "输入框未写入", "input": st})
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            if st.get("btn_disabled"):
                store.set_reply_status(rid, "失败")
                results.append({**t, "ok": False, "why": "发送钮未解禁"})
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            bridge.real_click(SEND_BTN_SEL)
            time.sleep(2.5)
            post = _fetch_msgs()
            mine_new = ([m for m in post[len(pre):] if m.get("dir") == "我"]
                        if len(post) >= len(pre) else [m for m in post[-3:] if m.get("dir") == "我"])
            if any((m.get("text") or "").startswith(draft[:8]) for m in mine_new):
                ts = now_str()
                cur = store.get_chat(rid)
                cell = (cur.get("消息内容", "") or "") + f"\n[{now_short()}] [我] {draft}"
                store.set_messages(rid, cell, ts)
                store.set_reply_status(rid, "已回复", ts)
                results.append({**t, "ok": True, "sent": draft[:40]})
            else:
                store.set_reply_status(rid, "失败")
                results.append({**t, "ok": False, "why": "消息流未见我方文本(回读不通过)"})
            print(json.dumps(results[-1], ensure_ascii=False))
    finally:
        store.browser_lock_release()
    ok_n = sum(1 for x in results if x.get("ok"))
    store.set_meta({"reply_send_last": now_str(), "reply_sent": ok_n,
                    "reply_failed": len(results) - ok_n})
    print(f"—— 真发完成:{ok_n}/{len(results)} 条已回复")
    return results


def reply(drafts_file=None, do_send=False):
    """拟稿清单处理:默认干跑打印;do_send=True 走真发(双闸门已过)。

    两种来源:总账里「草拟」状态的行;或 --drafts <file>(Agent 按 prepare
    上下文包拟好的稿子,JSON [{company,hr,text}])。
    """
    if do_send:
        guard.require_real_mode()   # 联锁前置:空 targets 也不许绕过授权检查
    targets = []
    if drafts_file:
        with open(drafts_file, encoding="utf-8") as f:
            drafts = json.load(f)
        for d in drafts:
            rid, _ = store.find_chat(d.get("company", ""), d.get("hr", ""))
            if not rid:
                print(f"⚠️ 总账里找不到 {d.get('company')}/{d.get('hr')},跳过")
                continue
            targets.append({"rid": rid, "company": d.get("company", ""),
                            "hr": d.get("hr", ""), "draft": d.get("text", "")})
    else:
        for rec in store.list_chats():
            if "草拟" in rec.get("回复状态", ""):
                # 取**最后一条**草拟行(单元格会累积,旧模板稿可能已被新动作稿取代)
                ms = re.findall(r"\[草拟 [^\]]+\]\s*(.+)$", rec.get("消息内容", ""), re.M)
                if ms:
                    targets.append({"rid": rec.get("_rid", ""), "company": rec.get("公司", ""),
                                    "hr": rec.get("HR", ""), "draft": ms[-1].strip()})
    if not targets:
        print("没有草拟中的回复")
        return
    if do_send:
        _send_targets(targets)
        return
    print(json.dumps(targets, ensure_ascii=False, indent=1))
    print(f"—— 干跑:共 {len(targets)} 条,未发送。加 --send 真发(还需 config.mode=real,双闸门)。")


def main():
    p = argparse.ArgumentParser(description="智联聊天:scan/collect/prepare/reply(全程干跑)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scan", help="只读列出会话列表(.im-session-item)")
    sc.add_argument("--no-nav", action="store_true", help="已在 IM 页,不导航")
    sub.add_parser("probe", help="点开第一个会话,dump 聊天窗结构(勘测用)")
    c = sub.add_parser("collect",
                       help="先「未读」后「全部」逐会话采集 → 落总账 → 规则草拟"
                            "(按身份原子定位,不依赖列表序号)")
    c.add_argument("--max", type=int, default=10)
    c.add_argument("--index", type=int, default=None, help="强制采集指定序号的会话")
    pr = sub.add_parser("prepare", help="待回复会话 → 上下文包(供 Agent 拟稿)")
    pr.add_argument("--out", default=None, help="上下文包输出路径(默认打印到 stdout)")
    r = sub.add_parser("reply", help="拟稿清单:默认干跑打印;--send 真发(双闸门)")
    r.add_argument("--drafts", default=None,
                   help="Agent 拟稿 JSON [{company,hr,text}](配合 prepare 使用)")
    r.add_argument("--send", action="store_true",
                   help="🔴 真发(还需 config.mode=real;默认单批全发,高风险词仅告警)")
    args = p.parse_args()

    if args.cmd == "scan":
        ok, why = guard.check_hours()
        if not ok:
            raise SystemExit(f"✗ 时段闸门:{why}")
        if not args.no_nav:
            print(f"→ 导航 {IM_URL}", file=sys.stderr)
            bridge.navigate(IM_URL, new_tab=False)
            guard.pace_sleep()
        url = bridge.page_url() or ""
        if "i.zhaopin.com" not in url:
            raise SystemExit(f"✗ 当前页不是智联 IM 页: {url}\n"
                             f"  去掉 --no-nav 让我导航,或先手动切到 {IM_URL}")
        text = bridge.page_text() or ""
        r_ = guard.check_page(url, text)
        if r_["verdict"] != "ok":
            raise SystemExit(f"✗ 熔断:{r_['evidence']}。{r_['action']}")
        logged, why = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
        print(f"→ {why}", file=sys.stderr)
        if not logged:
            raise SystemExit(f"✗ 登录闸门:{why}")

        scan = bridge.evaluate(SCAN_JS)
        print(json.dumps({
            "ok": True, "readonly": True, "clicked": False,
            "note": "scan 只列会话;collect/prepare/reply 已建成(reply 只干跑)。",
            "login": logged, "scan": scan,
        }, ensure_ascii=False, indent=1))
    elif args.cmd == "probe":
        probe()
    elif args.cmd == "collect":
        collect(max_n=args.max, index=args.index)
    elif args.cmd == "prepare":
        prepare(out_path=args.out)
    elif args.cmd == "reply":
        reply(drafts_file=args.drafts, do_send=args.send)


if __name__ == "__main__":
    main()
