#!/usr/bin/env python3
"""chat.py —— 沟通页(/web/geek/chat)红角标会话:扫描 / 采集落账 / 回复

## 铁律对应(SKILL.md + openspec/changes/boss-chat-reply)

- scan 只读,**零点击**(不点会话、不点 tab);tab 计数只做交叉参考,以角标为准
- collect 用 real-click 点会话(真实触发),点开后核对聊天窗头部姓名一致才采集
- 消息统一过 fold_compat();写沟通记录表必回读断言(store.py 已内置)
- 回复范围闸门:对不上「岗位清单」的会话只采不回
- 高风险话题(薪资谈判/offer 条款/违约金)不自动草拟,标「待人工」
- reply 默认干跑(只打印),--send 才真发;发送成功以 chat-last「送达」为准
- 2026-09-13 v2:prepare 输出上下文包 → Agent 按 profile.json 人设拟稿 →
  reply --drafts 发送;人设不全时旧模板链路兜底并明示

## 用法

    python3 scripts/chat.py scan                 # 只读:红角标会话清单(零点击)
    python3 scripts/chat.py collect [--max N]    # 逐会话采集双方消息 → 写沟通记录表
    python3 scripts/chat.py prepare [--out f]    # 待回复会话 → 上下文包(供 Agent 拟稿)
    python3 scripts/chat.py reply [--send]       # 把「草拟」回复发出去(默认干跑)
    python3 scripts/chat.py reply --drafts f [--send]  # 发 Agent 拟的稿
    python3 scripts/chat.py probe                # 点开第一条角标会话,dump 聊天窗结构(勘测用)
"""

import argparse
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge
import boss_parse
import guard
import store
import profile as prof

CHAT_URL = "https://www.zhipin.com/web/geek/chat"

# ---- 勘测判据(2026-09-12,见 references/boss-chat.md;改版只改这里与该文档) ----
JS_SCAN = r"""
(()=>{
  const tabs=[...document.querySelectorAll('.label-name')].map(e=>e.innerText.trim());
  const unreadTab=tabs.find(t=>t.includes('未读'));
  const lis=[];
  for(const c of document.querySelectorAll('.user-list-content')){
    for(const u of c.querySelectorAll('ul')){lis.push(...u.querySelectorAll('li'));}
  }
  const items=[];
  lis.forEach((li,idx)=>{
    const badge=li.querySelector('.notice-badge');
    if(!badge)return;
    const nameEl=li.querySelector('.name-text');
    const org=[...li.querySelectorAll('.name-box *')]
      .filter(e=>!e.className.includes('name-text')&&e.children.length===0)
      .map(e=>e.innerText.trim()).filter(Boolean);
    const timeEl=li.querySelector('.time');
    const msgEl=li.querySelector('.last-msg-text');
    items.push({idx,unread:badge.innerText.trim(),
      name:nameEl?nameEl.innerText.trim():null,org:org.join('|'),
      time:timeEl?timeEl.innerText.trim():null,
      lastMsg:msgEl?msgEl.innerText.trim().slice(0,50):null});
  });
  return JSON.stringify({ok:true,tabTexts:tabs,unreadTab:unreadTab||null,
    rendered:lis.length,unreadItems:items});
})()
"""

JS_CHAT_HEAD = r"""
(()=>{
  const out={url:location.href};
  // 聊天窗头部:右侧面板(排除左栏)里找职位/公司文本
  const panel=document.querySelector('.chat-conversation, .im-content, [class*=conversation]');
  out.panelCls=panel?String(panel.className):null;
  out.panelHead=panel?panel.innerText.slice(0,200):document.body.innerText.slice(0,200);
  return JSON.stringify(out);
})()
"""

JS_MSGS = r"""
(()=>{
  const ul=document.querySelector('ul.im-list');
  if(!ul)return JSON.stringify({ok:false,reason:'no-im-list'});
  const msgs=[];
  ul.querySelectorAll('li.message-item').forEach(li=>{
    if(li.querySelector('.message-card-wrap'))return;      // PK/系统卡片
    if(li.className.includes('item-system'))return;        // 系统回执(请求交换…已发送/附件已发送)
    const body=li.querySelector('.message-content .text'); // 真人消息正文(2026-09-12 勘测)
    if(!body)return;
    let t=(body.innerText||'').trim();
    if(!t)return;
    const timeEl=li.querySelector('.item-time');
    // 🔴 我方消息的 innerText 开头带状态词(已读/送达),必须剥离,
    //    否则落表会变成「[我] 已读」+ 无标记正文两行(2026-09-12 用户纠错)
    const isMe=li.className.includes('item-myself');
    const sys=/请求交换(电话|微信)已发送|已发送给Boss|系统自动向您匹配/.test(t);
    const dir=isMe?'我':(sys?'系统':'HR');
    t=t.replace(/\s+/g,' ').trim();   // 多行消息压成单行,保证一条消息=表格一行
    let status='';
    if(isMe){const m=t.match(/^(已读|送达|未读|发送中|失败)\s*/);
      if(m){status=m[1];t=t.slice(m[0].length).trim();}}
    if(!t)return;
    msgs.push({dir:dir,time:timeEl?timeEl.innerText.trim():'',
      text:t.slice(0,500),status:status});
  });
  return JSON.stringify({ok:true,count:msgs.length,msgs:msgs.slice(-40)});
})()
"""


def _ev_json(code):
    """evaluate 并归一成 dict(bridge.evaluate 可能返回 dict 或 JSON 字符串)。

    🔴 2026-09-12 实测:点击会话触发 SPA 重渲染的瞬间,evaluate 会撞上
    扩展消息通道的瞬态错误(-32602 invalid params),手动单步跑不复现。
    对策:短重试 ×3。
    """
    last = None
    for i in range(3):
        try:
            raw = bridge.evaluate(code)
            if isinstance(raw, dict):
                return raw
            if isinstance(raw, str) and not raw.lstrip().startswith(("{", "[")):
                return {"raw": raw}  # 纯字符串返回值(如 "clicked"),不强行 json
            return json.loads(raw)
        except SystemExit as e:
            last = e
            time.sleep(1.0 + i)
    raise last


def _goto_chat():
    """选中聊天页;不在则导航(错误 13-2:先 try select,失败先导航再选)。"""
    try:
        bridge.select_known_tab("/web/geek/chat", "聊天页")
    except SystemExit:
        bridge.navigate(CHAT_URL, new_tab=True)
        bridge.select_known_tab("/web/geek/chat", "聊天页")
    time.sleep(1)


def _risk_check():
    """风控复检:文本喂 guard,命中 security/ban 整轮停。"""
    url = bridge.page_url()
    text = bridge.page_text()
    d = guard.check_page(url=url, text=text)
    if d.get("verdict") != "ok":
        raise SystemExit(f"✗ 风控拦截 verdict={d.get('verdict')} evidence={d.get('evidence')[:120]}")


def scan(focus_unread=False):
    """只读扫描红角标会话。零点击(focus_unread=True 才点「未读」tab 收窄,默认关)。"""
    _goto_chat()
    _risk_check()
    if focus_unread:
        # 视图筛选操作(非点会话):用于「未读(N)」大于扫到数时收窄列表
        code = ("(()=>{const t=[...document.querySelectorAll('.label-name')]"
                ".find(e=>e.innerText.includes('未读'));if(t){t.click();return 'clicked'}return 'no-tab'})()")
        r = _ev_json(code)
        if r.get("raw") != "clicked":
            raise SystemExit(f"✗ 点「未读」tab 失败: {r}")
        time.sleep(2)
    d = _ev_json(JS_SCAN)
    if not d.get("ok"):
        raise SystemExit(f"✗ 扫描失败: {raw[:200]}")
    tab_n = None
    if d.get("unreadTab"):
        m = re.search(r"\((\d+)\)", d["unreadTab"])
        tab_n = int(m.group(1)) if m else None
    badge_n = sum(int(x["unread"]) for x in d["unreadItems"])
    d["consistency"] = {"tab_count": tab_n, "badge_sum": badge_n,
                        "note": "tab>角标 ⇒ 可能有未渲染会话,建议 scan --focus-unread"}
    return d


def _click_conversation(idx):
    """按列表序号点开会话(real-click)。点击后由调用方核对聊天窗姓名。

    evaluate 带 3 次重试(见 _ev_json 注释);real-click 失败也重试一次
    (重复点同一会话是幂等的,只是切换面板)。
    """
    set_code = ('(()=>{const lis=document.querySelectorAll(".user-list-content li");'
                f'if(!lis[{idx}])return "no-li";lis[{idx}].setAttribute("data-chat-target","1");return "ok"}})()')
    last = None
    for i in range(3):
        try:
            bridge.evaluate(set_code)
            break
        except SystemExit as e:
            last = e
            time.sleep(1.0 + i)
    else:
        raise last
    try:
        bridge.real_click("[data-chat-target]")
    except SystemExit:
        time.sleep(2)
        bridge.real_click("[data-chat-target]")
    finally:
        try:
            bridge.evaluate('(()=>{const e=document.querySelector("[data-chat-target]");'
                            'if(e)e.removeAttribute("data-chat-target");return "ok"})()')
        except SystemExit:
            pass  # 清理失败无害,下一轮 setAttribute 前会先查重
    time.sleep(2.5)


def _chat_head_text():
    return _ev_json(JS_CHAT_HEAD)


def _fetch_msgs():
    d = _ev_json(JS_MSGS)
    if not d.get("ok"):
        raise SystemExit(f"✗ 读消息流失败: {raw[:200]}")
    for m in d["msgs"]:
        m["text"] = boss_parse.fold_compat(m["text"])
    return d["msgs"]


def probe():
    """勘测:点开第一条角标会话,dump 聊天窗结构(仅开发用,不写表)。"""
    d = scan()
    items = d["unreadItems"]
    if not items:
        raise SystemExit("没有红角标会话可探测")
    _click_conversation(items[0]["idx"])
    head = _chat_head_text()
    msgs = _fetch_msgs()
    print(json.dumps({"head": head, "msgCount": len(msgs),
                      "first2": msgs[:2], "last2": msgs[-2:]}, ensure_ascii=False, indent=1))


def _link_job(company, title_from_chat):
    """与「岗位清单」关联。返回 (jobs_rid, city) 或 (None,'')。"""
    rid, city = store.chat_link_from_jobs(company, title_from_chat)
    if rid:
        return rid, city
    # in 匹配不上 → 拉全表用 same_job 归一比对
    for rec in store.list_jobs():
        if company and company not in rec.get("公司", ""):
            continue
        if boss_parse.same_job(title_from_chat, rec.get("岗位", "")):
            return rec.get("_rid", ""), rec.get("城市", "")
    return None, ""


def collect(max_n=10, index=None):
    """逐个红角标会话:点开 → 采集双方消息 → 关联岗位清单 → 写沟通记录表 → 草拟。

    index=列表序号时强制采集该会话(不依赖角标)——补救"已点开导致角标消失"的会话。
    """
    d = scan()
    items = d["unreadItems"]
    if d["consistency"]["tab_count"] and d["consistency"]["tab_count"] > d["consistency"]["badge_sum"]:
        print(f"⚠️ 未读 tab={d['consistency']['tab_count']} > 角标和={d['consistency']['badge_sum']},"
              f"可能有未渲染会话;建议跑 scan --focus-unread 收窄后再 collect")
    if index is not None:
        # 强制模式:从全列表按序号取(不筛角标)
        d2 = _ev_json(
            '(()=>{const lis=[];for(const c of document.querySelectorAll(".user-list-content"))'
            'for(const u of c.querySelectorAll("ul"))lis.push(...u.querySelectorAll("li"));'
            'const li=lis[' + str(index) + '];if(!li)return JSON.stringify({err:"no-li"});'
            'const n=li.querySelector(".name-text");'
            'return JSON.stringify({ok:true,idx:' + str(index) + ',name:n?n.innerText.trim():null})})()')
        if d2.get("err"):
            raise SystemExit(f"✗ 序号 {index} 不存在")
        items = [d2]
    if not items:
        print("没有红角标会话,无事可做")
        return
    results = []
    for it in items[:max_n]:
        guard.count("cards")          # 点开会话按浏览记账
        guard.human_delay("card")
        _click_conversation(it["idx"])
        head = _chat_head_text()
        # 核对:聊天窗头部必须出现该会话姓名,否则面板没切过去(宁可停不乱采)
        if it["name"] and it["name"] not in head["panelHead"]:
            results.append({**it, "error": f"panel_mismatch head={head['panelHead'][:60]}"})
            print(json.dumps(results[-1], ensure_ascii=False))   # 静默失败无感知(坑14 2026-09-15)
            continue
        msgs = _fetch_msgs()
        hr_last = _extract_friend_texts(msgs)
        company, title = _parse_head(head["panelHead"], it)
        jobs_rid, city = _link_job(company, title) if company else (None, "")
        # 一会话一行:先查已有行
        rid, old_msg = store.chat_find_row(company, hr_name=it["name"] or "")
        merged = merge_messages(old_msg, msgs)
        last_ts = now_str()
        if rid:
            store.chat_update_messages(rid, merged, last_ts)
        else:
            rid = store.chat_create(company or "?", title or "?", city,
                                     it["name"] or "?", merged, last_ts)
        # 回复草拟(只采不发;高风险/按钮类标待人工)
        status, draft = draft_reply(hr_last, linked=(jobs_rid is not None))
        if draft:
            store.chat_append_draft(rid, draft, now_short())
        store.chat_mark(rid, status)
        results.append({**it, "company": company, "title": title,
                        "linked": jobs_rid is not None, "record": rid,
                        "msgs": len(msgs), "replyStatus": status, "draft": draft})
        print(json.dumps(results[-1], ensure_ascii=False))
    dump_dashboard_snapshot()
    return results


# ---------------------------------------------------------------------

def _extract_friend_texts(msgs):
    return [m["text"] for m in msgs if m["dir"] == "HR"]


def _parse_head(head_text, it):
    """从聊天窗头部文本解析 公司/职位(2026-09-12 勘测的行序):
    HR姓名 / 公司 / 头衔 / 更多 / 职位名 / 薪资(10-15K) / 城市 / 查看职位 / …
    职位名取「薪资行」的上一行;公司取第 2 行(比会话项 org 可靠,org 会截断)。"""
    lines = [l.strip() for l in head_text.splitlines() if l.strip()]
    company = lines[1] if len(lines) > 1 else ""
    if not company and it.get("org"):
        company = it["org"].split("|")[0]
    title = ""
    for i, l in enumerate(lines):
        if re.match(r"^\d+(\.\d+)?-\d+(\.\d+)?[K万]$", l) and i > 0:
            title = lines[i - 1]
            break
    return company, title


def parse_head(panel_head):
    """从聊天窗头部文本解析 HR/公司/职位名/薪资/城市。

    行序(2026-09-12 勘测):HR姓名 / 公司 / 头衔 / 职位名 / 薪资(5-10K) / 城市(徐州)
    用薪资行做锚点,防公司名里带"XX科技"误判。
    """
    lines = [l.strip() for l in panel_head.splitlines() if l.strip()]
    out = {"hr": None, "company": None, "jobTitle": None, "salary": None, "city": None}
    sal_idx = None
    for i, l in enumerate(lines):
        if re.match(r"^\d+[\-.]\d+K?(·\d+薪)?$", l):
            sal_idx = i
            break
    if sal_idx is not None:
        out["salary"] = lines[sal_idx]
        if sal_idx >= 1:
            out["jobTitle"] = lines[sal_idx - 1]
        if sal_idx + 1 < len(lines):
            out["city"] = lines[sal_idx + 1]
    if len(lines) >= 2:
        out["hr"] = lines[0]
        out["company"] = lines[1]
    return out


def merge_messages(old_msg, msgs):
    """把会话消息渲染成累积单元格(全量重画,来源是页面全量,天然幂等)。

    🔴 每条消息一行、行行带方向标记 [HR]/[我]/[系统](2026-09-12 用户纠错:
    我方回复也要有标记,不能只有 HR 消息带)。多行消息已在 JS_MSGS 压成单行。
    """
    lines = []
    for m in msgs:
        text = (m.get("text", "") or "").strip()
        if not text:
            continue
        tm = (m.get("time", "") or "").strip()
        head = f"[{tm}] " if tm else ""
        lines.append(f"{head}[{m.get('dir', '?')}] {text}")
    return "\n".join(lines)


def now_str():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def now_short():
    return time.strftime("%H:%M")


# ---------- 看板本地快照(2026-09-12;看板插件只读此文件,不直读飞书) ----------
DASHBOARD_DIR = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "看板数据"))


def dump_dashboard_snapshot():
    """沟通记录表全量 → 看板数据/沟通记录.json(原子写)。

    旁路性质:失败只告警,绝不中断 collect/batch/reply 主流程。
    """
    try:
        rows = store.list_chats()
        os.makedirs(DASHBOARD_DIR, exist_ok=True)
        tmp = os.path.join(DASHBOARD_DIR, "沟通记录.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"fetchedAt": now_str(), "rows": rows}, f,
                      ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(DASHBOARD_DIR, "沟通记录.json"))
        print(f"✓ 看板快照:沟通记录 {len(rows)} 条 → 看板数据/沟通记录.json")
    except Exception as e:
        print(f"⚠️ 看板快照落盘失败(不影响主流程):{e}")


RISK_WORDS = ["薪资", "待遇", "offer", "OFFER", "违约", "底薪", "提成", "期权",
              "多少钱", "期望工资", "期望薪资"]
RESUME_WORDS = ["简历", "CV", "cv"]
# 注意:「电话」单字不进联系词 —— 「电话沟通」是约聊场景,不是交换号码
# (交换号码走「换电话」按钮;索要场景文本一般是「留个电话/电话号码」)
CONTACT_WORDS = ["微信", "vx", "VX", "wx", "WX", "留个电话", "电话号码", "留个手机",
                 "手机号", "联系方式"]
TIME_WORDS = ["方便", "时间", "电话", "沟通", "聊聊", "面试", "几点", "明天", "下午", "上午"]


def draft_reply(friend_texts, linked=True):
    """规则引擎:返回 (回复状态, 草拟文本)。

    - 未关联岗位清单 → ('未回复', '') 只采不回
    - 索要简历/联系方式 → ('待人工','') 走按钮交换,人工确认(任务 3.2 后自动化)
    - 高风险(薪资/offer/违约) → ('待人工','')
    - 约时间/一般问候 → ('草拟', 确认式回复)
    """
    if not linked:
        return "未回复", ""
    text = " ".join(friend_texts[-3:])  # 只看最近 3 条
    if not text.strip():
        return "未回复", ""
    if any(w in text for w in RISK_WORDS):
        return "待人工", ""
    if any(w in text for w in RESUME_WORDS + CONTACT_WORDS):
        return "待人工", ""   # 按钮交换实现前先人工
    if any(w in text for w in TIME_WORDS):
        return "草拟", "您好,感谢您的回复!我这边时间比较灵活,您方便的时间都可以,期待与您进一步沟通。"
    return "草拟", "您好,感谢您的回复!我对这个职位很感兴趣,期待与您进一步沟通。"


def prepare(out_path=None):
    """待回复会话 → 上下文包(JSON),供 Agent 按人设档案拟稿(2026-09-13 v2)。

    输出:persona(人设摘要) + resume_text(截断) + conversations[]:
    每条含 rid/公司/HR/岗位/城市/薪资、HR 最近 3 条消息、岗位 JD(截断)、匹配理由。
    高风险(薪资/offer/违约/索简历联系方式)与未关联岗位的会话不进包(待人工/只采不回)。
    """
    p = prof.load()
    p_ok, p_missing = prof.completeness(p)
    packs = []
    for rec in store.list_chats():
        if rec.get("回复状态", "") != "未回复":
            continue
        company, title = rec.get("公司", ""), rec.get("岗位", "")
        linked_rid, _city = store.chat_link_from_jobs(company, title)
        if not linked_rid:
            continue  # 对不上岗位清单:只采不回(回复范围闸门)
        msg = rec.get("消息内容", "")
        hr_lines = [l for l in msg.splitlines() if "] [HR] " in l]
        recent = hr_lines[-3:]
        text = " ".join(recent)
        if any(w in text for w in RISK_WORDS + RESUME_WORDS + CONTACT_WORDS):
            continue  # 高风险 → 待人工,不进包
        job = store.get_row(linked_rid)
        packs.append({"rid": rec.get("_rid", ""), "company": company,
                      "hr": rec.get("HR", ""), "title": title,
                      "city": rec.get("城市", ""), "salary": job.get("薪资", ""),
                      "hr_recent": recent,
                      "jd": (job.get("职位描述", "") or "")[:500],
                      "match_reason": job.get("匹配理由", "")})
    out = {"persona_complete": p_ok, "persona_missing": p_missing,
           "persona": prof.persona_summary(p),
           "resume_text": (p.get("resume_text", "") or "")[:2000],
           "conversations": packs}
    s = json.dumps(out, ensure_ascii=False, indent=1)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(s)
        print(f"✓ 上下文包 {len(packs)} 条会话 → {out_path}")
    if not p_ok:
        print("⚠️ 人设档案不全,拟稿将退回模板(不像本人)。缺:" + "、".join(p_missing))
    if not packs:
        print("没有待回复且可自动回的会话(未关联/高风险/无新消息的已排除)")
    print(s if not out_path else json.dumps(
        {"persona_complete": p_ok, "count": len(packs)}, ensure_ascii=False))
    return out


def _send_targets(targets, max_n):
    """发回复:写屏幕阶段全程持有浏览器锁(board 模式;其他后端空操作)。"""
    store.browser_lock_acquire(wait_sec=30)
    try:
        return _send_targets_impl(targets, max_n)
    finally:
        store.browser_lock_release()


def _send_targets_impl(targets, max_n):
    """reply 的发送主循环(草拟行与 --drafts 文件共用)。

    targets: [{"rid","company","hr","draft"}]。闸门类同打招呼:
    禁跑时段/风控整轮停;逐条 定位会话→核对头部→解禁复核→real-click→送达验证→落账。
    """
    _goto_chat()
    _risk_check()
    from guard import check_hours
    if not check_hours():
        raise SystemExit("✗ 禁跑时段,不发送")
    sent = []
    for t in targets[:max_n]:
        sc = scan()
        match = [x for x in sc["unreadItems"] if x["name"] == t["hr"]]
        if not match:
            # 已读会话不再有角标 → 切「全部」视图 + 滚动扫描按名字找(坑14:
            # 只扫当前渲染窗口会误报找不到;focus-unread 后未读视图里根本没有已读会话)
            idx = _find_conversation_by_name(t["hr"])
            match = [{"idx": idx}] if idx is not None else []
        if not match:
            print(f"⚠️ 找不到会话 {t['company']}/{t['hr']},跳过")
            continue
        _click_conversation(match[0]["idx"])
        head = _chat_head_text()
        if t["hr"] and t["hr"] not in head["panelHead"]:
            print(f"⚠️ 面板未切到 {t['hr']},跳过")
            continue
        bridge.clear_input(".chat-input")
        bridge.type_text(".chat-input", t["draft"])
        # 发送按钮解禁复核
        st = bridge.evaluate('(()=>{const b=document.querySelector("button.btn-send");'
                             'return b?JSON.stringify({ok:!b.disabled,cls:b.className}):"no-btn"})()')
        stj = json.loads(st) if isinstance(st, str) else st
        if not stj.get("ok"):
            print(f"⚠️ 发送按钮未解禁({stj}),跳过 {t['hr']}")
            continue
        bridge.real_click("button.btn-send")
        time.sleep(2)
        last = bridge.chat_last(1)
        ok = '"status":"送达"' in json.dumps(last, ensure_ascii=False) or \
             "送达" in json.dumps(last, ensure_ascii=False)
        if ok:
            if t.get("rid"):
                store.chat_mark(t["rid"], "已回复", now_str())
            # 🔴 发完即把我方回复以 [我] 标记落进消息单元格(2026-09-12 用户纠错)
            msgs_now = _ev_json(JS_MSGS).get("msgs", [])
            if msgs_now and t.get("rid"):
                store.chat_update_messages(t["rid"], merge_messages("", msgs_now), now_str())
            sent.append(t)
            print(f"✓ 已回复 {t['company']}/{t['hr']}")
        else:
            if t.get("rid"):
                store.chat_mark(t["rid"], "失败")
            print(f"✗ 送达验证失败 {t['hr']}: {json.dumps(last, ensure_ascii=False)[:120]}")
        guard.human_delay("greet")  # 复用打招呼长尾间隔
    print(f"完成:真发 {len(sent)}/{len(targets[:max_n])}")
    dump_dashboard_snapshot()


def reply(send=False, max_n=5, drafts_file=None):
    """发送回复。默认干跑只打印。

    两种来源:
    - 默认:沟通记录表里「草拟」状态的行(模板/人工草拟);
    - --drafts <file>:Agent 按 prepare 上下文包拟好的稿子
      (JSON [{company, hr, text}],rid 自动按 公司+HR 反查)。
    """
    if drafts_file:
        with open(drafts_file, encoding="utf-8") as f:
            drafts = json.load(f)
        targets = []
        for d in drafts:
            rid, _ = store.chat_find_row(d.get("company", ""), d.get("hr", ""))
            if not rid:
                print(f"⚠️ 沟通记录里找不到 {d.get('company')}/{d.get('hr')},跳过")
                continue
            targets.append({"rid": rid, "company": d.get("company", ""),
                            "hr": d.get("hr", ""), "draft": d.get("text", "")})
    else:
        targets = []
        for rec in store.list_chats():
            if "草拟" in rec.get("回复状态", ""):
                m = re.search(r"\[草拟 [^\]]+\]\s*(.+)$", rec.get("消息内容", ""), re.M)
                if m:
                    targets.append({"rid": rec.get("_rid", ""), "company": rec.get("公司", ""),
                                    "hr": rec.get("HR", ""), "draft": m.group(1)})
    if not targets:
        print("没有可发送的回复")
        return
    if not send:
        print(json.dumps(targets, ensure_ascii=False, indent=1))
        print(f"—— 干跑:共 {len(targets)} 条,加 --send 真发")
        return
    _send_targets(targets, max_n)


def JS_SCAN_ALL_BY_NAME(name):
    return ('(()=>{const lis=[...document.querySelectorAll(".user-list-content li")];'
            'const items=[];lis.forEach((li,idx)=>{const n=li.querySelector(".name-text");'
            'if(n&&n.innerText.trim()===' + json.dumps(name) + '){'
            'items.push({idx,name:n.innerText.trim()})}});'
            'return JSON.stringify({items:items})})()')


def _ensure_all_tab():
    """确保会话列表在「全部」视图。🔴 2026-09-15 实测:scan --focus-unread 之后
    页面停在「未读」过滤视图,已读会话整个不可见,按名字定位必然扑空(坑14)。
    点「全部」tab 幂等(已在全部视图时点了也无害)。"""
    d = _ev_json(
        '(()=>{const ts=[...document.querySelectorAll(".label-name")];'
        'const t=ts.find(e=>e.innerText.trim()==="全部");'
        'if(!t)return JSON.stringify({err:"no-all-tab",tabs:ts.map(e=>e.innerText.trim())});'
        't.setAttribute("data-chat-tab","1");return JSON.stringify({ok:true})})()')
    if isinstance(d, dict) and d.get("err"):
        return   # 找不到 tab 结构就不动(老版页面兼容),由滚动扫描兜底
    try:
        bridge.real_click("[data-chat-tab]")
    except SystemExit:
        pass
    finally:
        try:
            bridge.evaluate('(()=>{const e=document.querySelector("[data-chat-tab]");'
                            'if(e)e.removeAttribute("data-chat-tab");return 1})()')
        except SystemExit:
            pass
    time.sleep(1)


def _find_conversation_by_name(name, max_steps=24):
    """按名字滚动扫描会话列表,返回列表序号;找不到返回 None。

    🔴 2026-09-15 实测(坑14):JS_SCAN_ALL_BY_NAME 只扫当前渲染窗口(~40 条),
    目标在窗口外就误报「找不到会话」;且列表按活跃度重排、点会话清角标,跨命令
    序号不可复用 —— 定位一律:先确保「全部」视图,再 scrollTop 归零起步分窗
    向下扫(虚拟列表,滚动即渲染)。"""
    _ensure_all_tab()
    bridge.evaluate(
        '(()=>{const c=document.querySelector(".user-list-content");'
        'if(c)c.scrollTop=0;return "top"})()')
    time.sleep(0.8)
    for _ in range(max_steps):
        d = _ev_json(JS_SCAN_ALL_BY_NAME(name))
        items = d.get("items", []) if isinstance(d, dict) else []
        if items:
            return items[0]["idx"]
        at_bottom = bridge.evaluate(
            '(()=>{const c=document.querySelector(".user-list-content");'
            'if(!c)return true;return c.scrollTop+c.clientHeight>=c.scrollHeight-4})()')
        if at_bottom in (True, "true"):
            return None
        bridge.evaluate(
            '(()=>{const c=document.querySelector(".user-list-content");'
            'if(c)c.scrollBy(0,560);return 1})()')
        time.sleep(0.6)
    return None


# ---------- batch:全列表流式巡检+按 HR 消息回复(2026-09-12 多会话验证沉淀) ----------
# 词表复用上方 RISK_WORDS/RESUME_WORDS/CONTACT_WORDS/TIME_WORDS(唯一一份,勿在此重复定义)

AD_WORDS = ["急招", "操盘手", "大量", "兼职", "线上"]

# 业务词表:从 HR 消息里提取关键业务点,回复时复述以体现"看了你的消息"
BIZ_WORDS = ["AI", "ai", "人工智能", "大模型", "外呼", "小程序", "软件开发", "硬件",
             "直播", "短视频", "投放", "拍摄", "剪辑", "脚本", "获客", "运营",
             "猎头", "标注", "训练师", "新媒体", "私域", "电商", "跨境"]

BATCH_REPLIES = {
    "约时间": "您好,方便的,您看今天下午或者明天上午哪个时间合适?我可以配合您的时间",
    "一般": "您好,感谢您的回复,我对这个职位很感兴趣,期待与您进一步沟通",
}


def draft_personal_reply(hr_text, head_info):
    """结合 HR 消息内容 + 聊天窗头部(岗位名)生成个性化回复。

    结构:开场(回应对方问句/致谢) + 针对点(复述对方业务词/岗位关联) + 行动(约时间)。
    """
    job = (head_info or {}).get("jobTitle") or ""
    job = job.strip()[:20]
    text = hr_text or ""
    biz = [w for w in BIZ_WORDS if w in text][:2]
    # 开场:回应对方的核心问句
    if "考虑" in text and "机会" in text:
        opener = "您好,是的,我目前正在看新的工作机会"
    elif "方便" in text and ("聊" in text or "沟通" in text):
        opener = "您好,方便的"
    elif "在看" in text or "看机会" in text:
        opener = "您好,是的,最近在看机会"
    else:
        opener = "您好,感谢您的关注和介绍"
    # 针对点:复述对方提到的业务方向
    mids = []
    if biz:
        mids.append(f"了解到贵司主要做{'、'.join(biz)}方向,和我的经验比较契合")
    if job:
        mids.append(f"对贵司「{job}」这个岗位很感兴趣")
    else:
        mids.append("对该职位很感兴趣")
    # 行动:约时间
    tail = "方便的话今天下午或者明天上午都可以详细沟通,我时间比较灵活"
    return ",".join([opener] + mids + [tail])


def _locate_by_name(name):
    """按名字唯一定位会话 li 并打标记。重名/找不到返回 err。"""
    code = ('(()=>{const lis=[...document.querySelectorAll(".user-list-content li")];'
            'const hits=lis.filter(li=>{const n=li.querySelector(".name-text");'
            'return n&&n.innerText.trim()===' + json.dumps(name) + '});'
            'if(hits.length!==1)return JSON.stringify({err:"ambig",n:hits.length});'
            'hits[0].setAttribute("data-chat-target","1");return JSON.stringify({ok:true})})()')
    return _ev_json(code)


def _click_marked():
    bridge.real_click('[data-chat-target="1"]')
    bridge.evaluate('(()=>{const e=document.querySelector("[data-chat-target]");'
                    'if(e)e.removeAttribute("data-chat-target");return "ok"})()')
    time.sleep(1.2)


def batch_send_text(text):
    bridge.clear_input(".chat-input")
    bridge.type_text(".chat-input", text)
    st = _ev_json('(()=>{const b=document.querySelector("button.btn-send");'
                  'return b?JSON.stringify({ok:!b.disabled}):"no-btn"})()')
    if not st.get("ok"):
        return {"ok": False, "why": "发送按钮未解禁"}
    bridge.real_click("button.btn-send")
    time.sleep(2)
    # 🔴 用 JS_MSGS 按发送内容前缀验证(chat_last 渲染滞后会误报失败,2026-09-12 邹女士实测)
    msgs = _ev_json(JS_MSGS).get("msgs", [])
    key = text[:15]
    ok = any(m.get("dir") == "我" and key in m.get("text", "") for m in msgs[-3:])
    out = {"ok": ok}
    if not ok:
        out["why"] = "发送后未在消息流中找到该内容"
        out["lastMsg"] = json.dumps(msgs[-1], ensure_ascii=False)[:120] if msgs else "无消息"
    return out


def batch_send_resume():
    bridge.evaluate('(()=>{const b=[...document.querySelectorAll(".toolbar-btn")]'
                    '.find(e=>e.innerText.trim()==="发简历");'
                    'if(!b)return "no-btn";b.setAttribute("data-tb","resume");return "ok"})()')
    bridge.real_click('[data-tb="resume"]')
    time.sleep(2)
    dlg = bridge.evaluate('(()=>{const d=document.querySelector(".boss-popup__wrapper");'
                          'if(!d||!d.offsetParent)return "no-dlg";'
                          'const li=d.querySelector("li.list-item");'
                          'if(!li)return "no-li";li.setAttribute("data-pick","1");return "ok"})()')
    if dlg != "ok":
        return {"ok": False, "why": f"简历弹窗异常:{dlg}"}
    bridge.real_click('[data-pick="1"]')
    time.sleep(1)
    st = _ev_json('(()=>{const d=document.querySelector(".boss-popup__wrapper");'
                  'const b=[...d.querySelectorAll("button.btn-confirm,span.btn-confirm")]'
                  '.find(e=>e.innerText.trim()==="发送");'
                  'if(!b)return JSON.stringify({ok:false});'
                  'return JSON.stringify({ok:!b.className.includes("disabled")})})()')
    if not st.get("ok"):
        return {"ok": False, "why": "发送按钮未解禁"}
    bridge.evaluate('(()=>{const d=document.querySelector(".boss-popup__wrapper");'
                    'const b=[...d.querySelectorAll("button.btn-confirm,span.btn-confirm")]'
                    '.find(e=>e.innerText.trim()==="发送");'
                    'b.setAttribute("data-sendbtn","1");return "ok"})()')
    bridge.real_click('[data-sendbtn="1"]')
    time.sleep(2.5)
    msgs = _ev_json(JS_MSGS).get("msgs", [])
    ok = any(m.get("dir") == "我" and "投递简历" in m.get("text", "") for m in msgs[-3:])
    return {"ok": ok}


def batch_exchange(kind):
    """kind: 换电话 / 换微信。确认卡是聊天流内嵌 .btns .btn-sure-v2。"""
    bridge.evaluate('(()=>{const b=[...document.querySelectorAll(".toolbar-btn")]'
                    '.find(e=>e.innerText.trim()==="' + kind + '");'
                    'if(!b)return "no-btn";b.setAttribute("data-tb","ex");return "ok"})()')
    bridge.real_click('[data-tb="ex"]')
    time.sleep(1.5)
    n = _ev_json('(()=>{const els=[...document.querySelectorAll(".btns .btn-sure-v2")]'
                 '.filter(e=>e.innerText.trim()==="确定"&&e.offsetParent!==null);'
                 'if(els.length!==1)return JSON.stringify({n:els.length});'
                 'els[0].setAttribute("data-ok","1");return JSON.stringify({n:1})})()')
    if n.get("n") != 1:
        return {"ok": False, "why": f"确认卡不唯一:{n}"}
    bridge.real_click('[data-ok="1"]')
    time.sleep(2)
    return {"ok": "已发送" in json.dumps(bridge.chat_last(2), ensure_ascii=False)}


def classify(text):
    # 考察式追问(有没有做过/是否有经验)→ 不能模板硬答,待人工
    if re.search(r"(有没有|是否|是否有过|是否具备).{0,12}(做过|完成过|经验)", text) or \
       ("吗" in text and any(w in text for w in ["有没有", "是否"])):
        return "待人工"
    if any(w in text for w in RISK_WORDS):
        return "待人工"
    if "简历" in text:
        return "发简历"
    if any(w in text for w in CONTACT_WORDS):
        return "交换联系方式"
    if any(w in text for w in TIME_WORDS):
        return "约时间"
    return "一般"


def _rescroll_top():
    """会话列表是虚拟滚动,点名找人前必须滚回顶部。"""
    bridge.evaluate('(()=>{const c=document.querySelector(".user-list-content");'
                    'if(c){const s=c.closest("[class*=scroll]")||c.parentElement||c;'
                    's.scrollTop=0;}return "ok"})()')
    time.sleep(1)


def _grab_names():
    r = bridge.evaluate('(()=>{const out=[];for(const c of document.querySelectorAll('
                        '".user-list-content"))for(const u of c.querySelectorAll("ul"))'
                        'u.querySelectorAll("li").forEach((li)=>{const n=li.querySelector('
                        '".name-text");if(n)out.push(n.innerText.trim())});'
                        'return JSON.stringify(out)})()')
    return json.loads(r) if isinstance(r, str) else r


def batch(start=0, count=999, max_rounds=3):
    """红角标驱动的流式巡检:识别未读 → 逐个处理 → 再识别 → 再处理,直到无未读。

    🔴 不用全列表快照:处理过程中列表持续重排(活跃度排序+虚拟滚动),快照必过期。
    红角标(.notice-badge)是新消息的可靠信号,处理完再 scan,直到一轮无未读。
    """
    _risk_check()
    actions = []
    for rnd in range(max_rounds):
        _rescroll_top()
        # focus_unread: 点「未读」tab 收窄视图——未读会话可能不在默认视图的渲染范围里
        d = scan(focus_unread=True)
        targets = [it["name"] for it in d["unreadItems"]][start:start + count]
        if not targets:
            actions.append({"round": rnd, "action": "无红角标未读会话,巡检结束"})
            break
        prev_acts = len(actions)
        for name in targets:
            loc = _locate_by_name(name)
            if not loc.get("ok"):
                actions.append({"name": name, "action": f"skip:定位异常{loc}"})
                continue
            _click_marked()
            head = _chat_head_text()
            if name not in head["panelHead"].splitlines()[0]:
                actions.append({"name": name, "action": f"skip:面板不匹配"})
                continue
            # 🔴 用 JS_MSGS(双方消息都读)判断方向,不能用 chat_last(只返回我方消息,
            #    会把"HR 已回复"的会话误判成 无消息/等HR回 —— 2026-09-12 周畅实测)
            msgs = _ev_json(JS_MSGS).get("msgs", [])
            act = {"name": name}
            if not msgs:
                act["action"] = "skip:无消息"
                actions.append(act); continue
            if msgs[-1].get("dir") != "HR":
                act["action"] = f"skip:最后一条是{msgs[-1].get('dir')}方消息,等HR回"
                actions.append(act); continue
            body = msgs[-1].get("text", "").strip()
            act["hrLast"] = body[:50]
            if len(body) > 80 and any(w in body for w in AD_WORDS):
                act["action"] = "skip:疑似广告群发"
                actions.append(act); continue
            kind = classify(body)
            act["kind"] = kind
            if kind == "待人工":
                act["action"] = "skip:高风险话题待人工"
                actions.append(act); continue
            h = parse_head(head["panelHead"])
            comp = h.get("company") or ""
            now = now_str()
            rid = store.chat_find_row(comp, name)[0]
            msg_text = merge_messages("", msgs)
            if rid:
                store.chat_update_messages(rid, msg_text, now)
            else:
                rid = store.chat_create(comp, h.get("jobTitle") or "", h.get("city") or "",
                                         name, msg_text, now)
            if kind == "发简历":
                r = batch_send_resume()
                act["result"] = r
                if r.get("ok"):
                    store.chat_mark(rid, "已发简历(按钮)", now)
            elif kind == "交换联系方式":
                r1, r2 = batch_exchange("换电话"), batch_exchange("换微信")
                act["result"] = {"phone": r1, "wx": r2}
                if r1.get("ok") or r2.get("ok"):
                    store.chat_mark(rid, "已交换联系方式(按钮)", now)
            else:
                r = batch_send_text(draft_personal_reply(body, h))
                act["result"] = r
                if r.get("ok"):
                    store.chat_mark(rid, "已回复", now)
            # 动作后补采一次,把我方刚发出的回复也落进消息单元格
            msgs2 = _ev_json(JS_MSGS).get("msgs", [])
            if len(msgs2) > len(msgs):
                store.chat_update_messages(rid, merge_messages("", msgs2), now_str())
            actions.append(act)
            guard.human_delay("card")  # 被动回复,短间隔即可
        acted = [a for a in actions[prev_acts:] if "result" in a]
        if not acted:
            break  # 本轮无实际动作,不再重复识别
    dump_dashboard_snapshot()
    print(json.dumps(actions, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("--focus-unread", action="store_true")
    c = sub.add_parser("collect")
    c.add_argument("--max", type=int, default=10)
    c.add_argument("--index", type=int, default=None)
    sub.add_parser("probe")
    r = sub.add_parser("reply")
    r.add_argument("--send", action="store_true")
    r.add_argument("--max", type=int, default=5)
    r.add_argument("--drafts", default=None,
                   help="Agent 拟稿 JSON [{company,hr,text}](配合 prepare 使用)")
    pr = sub.add_parser("prepare")
    pr.add_argument("--out", default=None, help="上下文包输出路径(默认打印到 stdout)")
    b = sub.add_parser("batch")
    b.add_argument("--start", type=int, default=0)
    b.add_argument("--count", type=int, default=999)
    b.add_argument("--send", action="store_true",
                   help="不加=只巡检不回复(推荐先跑一遍看清单)")
    a = ap.parse_args()
    if a.cmd == "scan":
        print(json.dumps(scan(focus_unread=a.focus_unread), ensure_ascii=False, indent=1))
    elif a.cmd == "probe":
        probe()
    elif a.cmd == "collect":
        collect(max_n=a.max, index=a.index)
    elif a.cmd == "reply":
        reply(send=a.send, max_n=a.max, drafts_file=a.drafts)
    elif a.cmd == "prepare":
        prepare(out_path=a.out)
    elif a.cmd == "batch":
        if not a.send:
            print("—— 巡检模式:只看不回,加 --send 才会真回复")
        batch(start=a.start, count=a.count)


if __name__ == "__main__":
    main()
