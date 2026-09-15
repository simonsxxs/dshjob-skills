#!/usr/bin/env python3
"""greet.py —— 智联「先聊聊/立即投递」侦察 + 干跑预演(2026-09-14)

🔴 红线(multi-platform-dryrun):全程不点任何按钮。
- probe:只读打印两条路径按钮存在性与弹窗骨架;
- dry:干跑预演——逐个导航岗位详情页,**只读**断言「先聊聊」按钮存在,
  生成将发送的打招呼拟稿,落总账(发送状态=未发送(干跑),话术列存拟稿),
  **全程不点「先聊聊」「立即投递」**;
- 真发(multi-platform-realsend):`send` 子命令,双闸门缺一不可 ——
  CLI `--send` 语义(send 子命令本身就是真发入口)+ config.json mode=real
  (mode=dry_run 时代码级拒绝)。用户对智联单独说「可以真发」后才允许切 real。
  点击发出的是**账号预设招呼语**(平台设置页默认招呼,非话术列拟稿)。

侦察对象(全部勘测实证选择器):
- 分栏右栏:先聊聊 .job-detail-summary__prechat / 立即投递 .job-detail-summary__apply
- 独立详情页:先聊聊 .summary-planes__prechat / 立即投递容器 .job-apply-button
- 投递弹窗骨架(常驻 DOM):.deliver-greeting-modal
  主按钮 .deliver-greeting-modal__btn--pri(勘测实测文案「继续沟通」)

用法:
  greet.py probe                          # 侦察当前页(需已在搜索/详情页)
  greet.py probe --url <jobdetail-url>    # 导航到独立详情页再侦察
  greet.py dry [--max 5]                  # 干跑预演:对总账 discovered 岗位逐个预演
  greet.py send [--max 1]                 # 🔴 真发「先聊聊」(双闸门;默认单岗试水)
"""

import argparse
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge  # noqa: E402
import guard  # noqa: E402
import store  # noqa: E402
import zl_parse as zp  # noqa: E402

PROBE_JS = (
    "(()=>{const q=s=>document.querySelector(s);"
    "const t=e=>e?(e.textContent||'').replace(/\\s+/g,' ').trim():null;"
    "const modal=q('.deliver-greeting-modal');"
    "return JSON.stringify({"
    "url:location.href,"
    "split_prechat:t(q('.job-detail-summary__prechat')),"     # 分栏右栏「先聊聊」
    "split_apply:t(q('.job-detail-summary__apply')),"         # 分栏右栏「立即投递」
    "page_prechat:t(q('.summary-planes__prechat')),"          # 独立详情页「先聊聊」
    "page_apply:t(q('.job-apply-button')),"                   # 独立详情页「立即投递」容器
    "modal_exists:!!modal,"
    "modal_visible:modal?getComputedStyle(modal).display!=='none':false,"
    "modal_primary_btn:t(q('.deliver-greeting-modal__btn--pri')),"
    "modal_text:modal?(modal.textContent||'').replace(/\\s+/g,' ').trim().slice(0,300):null"
    "})})()"
)

DRY_ASSERT_JS = (
    "(()=>{const q=s=>document.querySelector(s);"
    "const t=e=>e?(e.textContent||'').replace(/\\s+/g,' ').trim():null;"
    "const split=q('.job-detail-summary__prechat');"
    "const page=q('.summary-planes__prechat');"
    "return JSON.stringify({url:location.href,"
    "prechat:t(split)||t(page),"          # 任一形态存在即通过(只读断言,不点)
    "prechat_where:split?'split':(page?'page':null)"
    "})})()"
)


def _greeting_draft(job):
    """打招呼拟稿(模板兜底;人设档案补全后可在真发版按人设生成)。"""
    title = (job.get("岗位") or "这个岗位").strip()
    salary = (job.get("薪资") or "").strip()
    draft = f"您好,我对贵司「{title}」岗位很感兴趣"
    if salary:
        draft += f",看到薪资{salary}与我的期望相符"
    return draft + ",方便的话想先聊聊岗位详情,期待您的回复,谢谢!"


def dry(max_n=5):
    """干跑预演:对总账 zhilian discovered 岗位逐个导航详情页,只读断言
    「先聊聊」存在 → 拟稿 → 落账(发送状态=未发送(干跑),话术列存拟稿)。

    目标筛选:stage=discovered 且话术为空。
    注:collect 在 dry_run 下落账时已把发送状态写成「未发送(干跑)」,
    所以不能用「发送状态为空」筛;话术为空才是「还没预演过」的可靠信号。
    按钮断言失败 → 发送状态记「失败」+ 事件,继续下一个。全程不点按钮。
    """
    ok, why = guard.check_hours()
    if not ok:
        raise SystemExit(f"✗ 时段闸门:{why}")
    max_n = guard.detail_sample_cap(max_n)   # 单轮 ≤3 压顶(对齐 51JOB;验收修复 tasks 1.2)
    targets = [j for j in store.list_jobs()
               if j.get("stage") == "discovered" and not (j.get("话术") or "").strip()
               and j.get("匹配状态") == "通过"]   # match-rules:dry 也只预演通过岗
    if not targets:
        print("没有待预演的岗位(discovered 且话术为空)")
        return
    results = []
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
        guard.pace_sleep()   # 导航间隔 ≥20s
        # 熔断检查(每个详情页都查)
        purl = bridge.page_url() or ""
        ptext = bridge.page_text() or ""
        r = guard.check_page(purl, ptext)
        if r["verdict"] != "ok":
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, f"干跑预演失败:熔断 {r['evidence'][:60]}")
            results.append({"rid": rid, "title": title, "ok": False,
                            "why": f"熔断:{r['evidence'][:60]}"})
            print(json.dumps(results[-1], ensure_ascii=False))
            continue
        a = bridge.evaluate(DRY_ASSERT_JS)
        if isinstance(a, str):
            a = json.loads(a)
        if not a.get("prechat"):
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, "干跑预演失败:「先聊聊」按钮未找到(只读断言)")
            results.append({"rid": rid, "title": title, "ok": False,
                            "why": "先聊聊按钮未找到", "url": a.get("url")})
            print(json.dumps(results[-1], ensure_ascii=False))
            continue
        draft = _greeting_draft(job)
        store.set_job_fields(rid, {"发送状态": "未发送(干跑)", "话术": draft})
        store.add_event(rid, f"干跑预演:「先聊聊」存在({a.get('prechat_where')}),拟稿已落话术列,未点击")
        results.append({"rid": rid, "title": title, "ok": True,
                        "prechat": a["prechat"], "where": a.get("prechat_where"),
                        "draft": draft})
        print(json.dumps(results[-1], ensure_ascii=False))
    store.set_meta({"greet_dry_last": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "greet_dry_n": len(results)})
    ok_n = sum(1 for x in results if x.get("ok"))
    print(f"—— 干跑预演完成:{ok_n}/{len(results)} 通过,全程未点任何按钮")



# ---------- 真发「立即投递」(multi-platform-realsend;列表页锚定,2026-09-14 用户口径) ----------
# 🔴 流程口径(用户 2026-09-14 指定):搜索出列表 → 看这一批卡片 → 匹配的点卡片
# 进内联详情 → 采集核对 → 点「立即投递」→ 弹窗点「留在此页」→ 停在列表页下一张。
# ❌ 绝不跳独立 /jobdetail/ 详情页(丢列表);❌ 不点弹窗主按钮「继续沟通」(会离开列表)。
# 点击实证(2026-09-14):点卡=右面板内联切换,URL 不变;弹窗标题「已向对方发送简历
# 和打招呼语」= 投递已发出的权威判据;已沟通岗位的「先聊聊」自动变「继续沟通」(去重信号)。

CARD_MARK = "[data-card-target]"     # 点卡(浏览性质,内联切换面板)
SEND_MARK = "[data-send-target]"     # 点「立即投递」(真发)
CLOSE_MARK = "[data-modal-close]"    # 点弹窗「留在此页」(留在列表)
CLICK_WHITELIST = (CARD_MARK, SEND_MARK, CLOSE_MARK)

MODAL_OK_TEXT = "已向对方发送"        # 弹窗标题判据(2026-09-14 实证)
STAY_TEXT = "留在此页"               # 弹窗次按钮文案(实证 .deliver-greeting-modal__btn--sec)
SKIPPED_TEXT = ("已沟通", "继续沟通", "已投递")   # 按钮文案命中 = 已联系过,跳过

# 列表卡片读取(2026-09-15 站点改版:卡标题不再渲染成文本,title-row 变薪资占位;
# 公司行 company-row 文本可靠,定位一律走公司互含 + 薪资数字一致优先)
CARDS_JS = (
    "(()=>{const qa=s=>[...document.querySelectorAll(s)];"
    "const t=e=>e?(e.textContent||'').replace(/\\s+/g,' ').trim():'';"
    "return JSON.stringify(qa('.job-card').map((c,i)=>({idx:i,"
    "title:t(c.querySelector('.job-card__title-row')),"
    "company:t(c.querySelector('.job-card__company-row')),"
    "salary:t(c.querySelector('.job-card__salary')),"
    "active:String(c.className).includes('--active')})))})()"
)

PANEL_JS = (
    "(()=>{const t=e=>e?(e.textContent||'').replace(/\\s+/g,' ').trim():'';"
    "const p=document.querySelector('.job-detail-panel');"
    "return JSON.stringify({url:location.href,"
    "panel:p?t(p.querySelector('.job-detail-summary__title')):null,"
    "apply:t(p.querySelector('.job-detail-summary__apply')),"
    "prechat:t(p.querySelector('.job-detail-summary__prechat')),"
    "jd_len:p?p.textContent.length:0})})()"
)

MODAL_JS = (
    "(()=>{const m=document.querySelector('.deliver-greeting-modal');"
    "if(!m)return JSON.stringify({visible:false});"
    "const r=m.getBoundingClientRect();"
    "const vis=getComputedStyle(m).display!=='none'&&r.width>0&&r.height>0;"
    "const t=e=>e?(e.textContent||'').trim():'';"
    "const bs=[...m.querySelectorAll('button')];"
    "const stay=bs.find(b=>(b.textContent||'').indexOf('留在此页')>=0);"
    "const pri=bs.find(b=>(b.textContent||'').indexOf('继续沟通')>=0);"
    "return JSON.stringify({visible:vis,title:t(m.querySelector('h3')),"
    "stay:t(stay),pri:t(pri)})})()"
)


def _mark(selector_expr_js):
    """给元素打标记,返回 ok/err;selector_expr_js 必须只用白名单标记常量配套选择器。"""
    r = bridge.evaluate(selector_expr_js)
    if isinstance(r, str) and r != "ok":
        return False
    return r == "ok" if not isinstance(r, dict) else bool(r.get("ok"))


def _unmark(mark_sel):
    try:
        bridge.evaluate(
            '(()=>{const e=document.querySelector("%s");if(e)e.removeAttribute'
            '("data-card-target").removeAttribute("data-send-target");return "ok"})()' % mark_sel)
    except SystemExit:
        pass


def _unmark_all():
    for attr in ("data-card-target", "data-send-target", "data-modal-close"):
        try:
            bridge.evaluate(
                '(()=>{const e=document.querySelector("[%s]");if(e)e.removeAttribute("%s");'
                'return "ok"})()' % (attr, attr))
        except SystemExit:
            pass


def _word_of(job):
    """岗位来源词:新字段「来源搜索词」优先;老记录回退解析匹配理由里的 kw=...。"""
    w = (job.get("来源搜索词") or "").strip()
    if w:
        return w
    m = re.search(r"kw=([^;]+)", job.get("匹配理由") or "")
    return m.group(1).strip() if m else ""


def _salary_key(s):
    """薪资串 → 数字序列键(「4-6K」vs「4000-6000元」格式差异会失配,
    仅作候选排序加分项,不匹配也不影响公司定位)。"""
    return "".join(re.findall(r"[\d.]+", s or ""))


def _find_cards_by_company(company, salary):
    """按公司互含找候选卡序号(≤3;薪资数字一致的排前)。返回列表。
    2026-09-15 改版后列表卡标题无文本,身份锚点 = 公司(面板标题做终审)。"""
    d = bridge.evaluate(CARDS_JS)
    if isinstance(d, str):
        d = json.loads(d)
    ws = _salary_key(salary)
    exact, loose = [], []
    for c in d:
        cc = c.get("company") or ""
        if company and (company[:6] in cc or cc[:6] in (company or " ")):
            if ws and _salary_key(c.get("salary")) == ws:
                exact.append(c["idx"])
            else:
                loose.append(c["idx"])
    return (exact + loose)[:3]


def _find_card(job):
    """在当前列表里找岗位对应的卡(公司互含+薪资优先)。返回卡片序号;
    找不到返回 None(由调用方滚一屏再试一次)。"""
    cands = _find_cards_by_company(job.get("公司", ""), job.get("薪资", ""))
    return cands[0] if cands else None


def _click_card(title, company="", salary=""):
    """按公司+薪资定位候选卡(≤3)逐个点开,面板标题 same_job 核对,对了才返回
    True(🔴 2026-09-15 站点改版:列表标题不渲染文本,标题定位失效;竞态教训:
    定位与标记必须在同一次 JS 里完成,面板标题核对兜底防张冠李戴)。"""
    for idx in _find_cards_by_company(company, salary):
        ok = _mark('(()=>{const c=document.querySelectorAll(".job-card")[' + str(int(idx)) + '];'
                   'if(!c)return "no";c.setAttribute("data-card-target","1");'
                   'return "ok"})()')
        if not ok:
            continue
        try:
            bridge.real_click(CARD_MARK)
        finally:
            _unmark_all()
        time.sleep(2.0)
        pn = bridge.evaluate(PANEL_JS)
        if isinstance(pn, str):
            pn = json.loads(pn)
        if pn.get("panel") and zp.same_job(title, pn["panel"]):
            return True
    return False


def _close_modal():
    """关投递弹窗:按文本找「留在此页」点击(🔴 绝不点主按钮「继续沟通」——会离开
    列表页);Esc 兜底;回读确认已隐藏。返回是否确认关闭。
    2026-09-15 实战教训:关不掉弹窗时遮罩会挡住后续点卡(panel_mismatch 连环假失败)。"""
    try:
        r = bridge.evaluate(
            '(()=>{const m=document.querySelector(".deliver-greeting-modal");'
            'if(!m)return "no-modal";'
            'const b=[...m.querySelectorAll("button")].find(x=>(x.textContent||"").includes("留在此页"));'
            'if(!b)return "no-btn";b.setAttribute("data-modal-close","1");return "ok"})()')
        if r == "ok":
            try:
                bridge.real_click(CLOSE_MARK)
            finally:
                _unmark_all()
            time.sleep(1.2)
        mo = bridge.evaluate(MODAL_JS)
        if isinstance(mo, str):
            mo = json.loads(mo)
        if not mo.get("visible"):
            return True
        for _t in ("keyDown", "keyUp"):
            bridge.call("cdp", {"method": "Input.dispatchKeyEvent",
                                "params": {"type": _t, "key": "Escape", "code": "Escape",
                                           "windowsVirtualKeyCode": 27}})
        time.sleep(1.0)
        mo = bridge.evaluate(MODAL_JS)
        if isinstance(mo, str):
            mo = json.loads(mo)
        return not mo.get("visible")
    except SystemExit:
        return False


def send(max_n=1):
    """🔴 真发「立即投递」(列表页锚定)。双闸门:send 子命令 + config.mode=real。
    序列:时段→联锁→轮换词→额度→登录→**一次**导航搜索列表→持锁→逐岗
    (找卡→点卡→面板标题核对→按钮文案去重→熔断复检→额度复检→标记→real-click
    「立即投递」→弹窗标题判据→点「留在此页」留在列表→mark_sent→长尾)。
    全程不离开 /jobs 列表页;不点弹窗主按钮「继续沟通」。
    🔴 投递链路绝不进沟通列表(i.zhaopin.com/im)——会话核验/收消息是独立的
    chat 流程,只在用户明确要求时单独跑,不与投递混合(用户口径 2026-09-15)。"""
    guard.require_real_mode()
    ok, why = guard.check_hours()
    if not ok:
        raise SystemExit(f"✗ 时段闸门:{why}")
    word, rot = guard.rotation_word()
    left, cap = guard.send_budget()
    if left <= 0:
        raise SystemExit(f"✗ 日发送额度已用完({cap});明日再战。")
    # 切回智联标签(2026-09-15 教训:用户可能正在用浏览器,活动标签是别的站点时,
    # 登录判据 eval 会打在错误页面上误报未登录)
    try:
        bridge.select_tab("zhaopin.com")
    except SystemExit:
        pass
    logged, why = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
    print(f"→ {why}", file=sys.stderr)
    if not logged:
        raise SystemExit(f"✗ 登录闸门:{why}")
    try:
        cfg_city = ((json.load(open(os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "config.json"), encoding="utf-8"))
            .get("search") or {}).get("cities") or ["徐州"])
        city = cfg_city[0] if isinstance(cfg_city, list) else (cfg_city or "徐州")
    except (OSError, json.JSONDecodeError):
        city = "徐州"

    list_url = zp.search_url(word, city)
    print(f"→ 导航列表页(一次): {list_url}", file=sys.stderr)
    bridge.navigate(list_url, new_tab=False)
    guard.pace_sleep()
    bridge.activate()
    time.sleep(1.5)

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
                          "note": f"词「{word}」无待发岗位;跑 collect 采该词或等轮换"},
                         ensure_ascii=False))
        return
    results, sent, failed = [], 0, 0
    store.browser_lock_acquire(wait_sec=30)
    try:
        for job in targets[:max_n]:
            rid, title, company = job.get("_rid"), job.get("岗位", "?"), job.get("公司", "")
            # 找卡:当前屏找不到 → 滚一屏再找一次;仍没有 → 跳过
            if _find_card(job) is None:
                bridge.scroll_load(target_cards=60, max_rounds=4, stable_rounds=2, log_every=0)
                guard.pace_sleep()
            if _find_card(job) is None:
                store.add_event(rid, "真发跳过:当前列表批中未找到该岗位卡片(可能已翻页)")
                results.append({"rid": rid, "ok": False, "why": "not_in_list"})
                failed += 1
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            if not _click_card(title, company, job.get("薪资", "")):
                store.set_job_fields(rid, {"发送状态": "失败"})
                store.add_event(rid, "真发失败:点卡失败")
                failed += 1
                continue
            pn = bridge.evaluate(PANEL_JS)
            if isinstance(pn, str):
                pn = json.loads(pn)
            # 面板标题核对(防张冠李戴;不依赖 state.selectedJobId——2026-09-14 实证它不反映)
            if not pn.get("panel") or not zp.same_job(title, pn["panel"]):
                store.set_job_fields(rid, {"发送状态": "失败"})
                store.add_event(rid, f"真发失败:面板标题不符 面板={str(pn.get('panel'))[:30]!r}")
                failed += 1
                results.append({"rid": rid, "ok": False, "why": "panel_mismatch"})
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            if any(k in (pn.get("prechat") or "") for k in SKIPPED_TEXT) \
                    or (pn.get("apply") or "") != "立即投递":
                why_skip = f"prechat={pn.get('prechat')!r}/apply={pn.get('apply')!r}"
                store.mark_sent(rid, time.strftime("%Y-%m-%d %H:%M:%S"))
                store.add_event(rid, f"跳过:按钮状态显示已联系过({why_skip}),不重复打扰")
                results.append({"rid": rid, "ok": True, "skipped": why_skip})
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            r = guard.check_page(bridge.page_url() or "", "")
            if r["verdict"] != "ok":
                store.set_job_fields(rid, {"发送状态": "失败"})
                store.add_event(rid, f"真发中断:熔断 {r['evidence'][:60]} —— 整轮停")
                results.append({"rid": rid, "ok": False, "why": "熔断,整轮停"})
                print(json.dumps(results[-1], ensure_ascii=False))
                break                                   # 宁停勿冲
            if guard.send_budget()[0] <= 0:
                store.add_event(rid, "真发跳过:日额度用完")
                results.append({"rid": rid, "ok": False, "why": "日额度用完,整轮停"})
                print(json.dumps(results[-1], ensure_ascii=False))
                break
            try:
                okmark = _mark('(()=>{const p=document.querySelector(".job-detail-panel");'
                               'const b=p&&p.querySelector(".job-detail-summary__apply");'
                               'if(!b)return "no";b.setAttribute("data-send-target","1");'
                               'return "ok"})()')
                if not okmark:
                    store.set_job_fields(rid, {"发送状态": "失败"})
                    store.add_event(rid, "真发失败:「立即投递」按钮标记失败")
                    failed += 1
                    continue
                guard.send_count(1)
                bridge.real_click(SEND_MARK)
                time.sleep(3)
                readback_crashed = False
                try:
                    mo = bridge.evaluate(MODAL_JS)
                    if isinstance(mo, str):
                        mo = json.loads(mo)
                except SystemExit:
                    # 🔴 崩溃恢复(2026-09-15 实战教训):点击已真实发出,回读失败≠没投。
                    # 按实证判据(点击立即投递=已发出简历+招呼语)补记,事件留人工复核线索。
                    readback_crashed = True
                    mo = {"visible": None, "title": None, "_crashed": True}
                evidence = []
                if mo.get("_crashed"):
                    evidence.append("回读崩溃补记(点击已执行,判据见事件)")
                if mo.get("visible") and MODAL_OK_TEXT in (mo.get("title") or ""):
                    evidence.append(f"弹窗标题「{mo.get('title')}」")
                if evidence:
                    store.mark_sent(rid, time.strftime("%Y-%m-%d %H:%M:%S"))
                    store.add_event(rid, "真发成功:立即投递(" + ";".join(evidence) + ")"
                                    + ("。🔴 回读阶段曾崩溃,建议在智联「已投递」列表人工复核一次"
                                       if mo.get("_crashed") else ""))
                    sent += 1
                    results.append({"rid": rid, "ok": True, "evidence": evidence})
                else:
                    store.set_job_fields(rid, {"发送状态": "失败"})
                    store.add_event(rid, "真发失败:弹窗判据未命中:"
                                    + json.dumps(mo, ensure_ascii=False)[:160])
                    failed += 1
                    results.append({"rid": rid, "ok": False, "why": "弹窗判据未命中",
                                    "modal": mo})
            finally:
                _unmark_all()
            # 关弹窗闭环(用户口径 2026-09-15):立即投递→弹窗→点「留在此页」→
            # 核对按钮变「继续沟通」→ 下一单;关不掉整轮停(遮罩挡点卡,实战教训)。
            closed = _close_modal()
            if closed:
                try:
                    pn2 = bridge.evaluate(PANEL_JS)
                    if isinstance(pn2, str):
                        pn2 = json.loads(pn2)
                    if "继续沟通" in ((pn2.get("apply") or "") + (pn2.get("prechat") or "")):
                        store.add_event(rid, "投递确认:「留在此页」后按钮已变「继续沟通」")
                        if results and results[-1].get("rid") == rid and results[-1].get("ok"):
                            results[-1]["confirmed"] = "继续沟通"
                    elif results and results[-1].get("rid") == rid and results[-1].get("ok"):
                        store.add_event(rid, "⚠ 投递后按钮未变「继续沟通」,建议人工复核")
                except SystemExit:
                    pass
            else:
                store.add_event(rid, "🔴 弹窗未能关闭(留在此页+Esc 均无效),整轮停 —— "
                                "遮罩会挡住后续点卡,2026-09-15 实战教训")
                results.append({"rid": rid, "ok": False, "why": "弹窗关不掉,整轮停"})
                print(json.dumps(results[-1], ensure_ascii=False))
                break
            print(json.dumps(results[-1], ensure_ascii=False))
            guard.pace_sleep()
    finally:
        store.browser_lock_release()

    nxt = ""
    if not _pending(word):
        q = rot.get("queue") or []
        if word in q and q.index(word) + 1 < len(q):
            guard.rotation_mark_done(word)
            nxt = q[q.index(word) + 1]
    store.set_meta({"send_last": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "send_word": word, "send_sent": sent, "send_failed": failed})
    print(json.dumps({"ok": True, "mode": "real", "flow": "列表页锚定/立即投递/留在此页",
                      "word": word, "sent": sent, "failed": failed,
                      "edge_jobs": len(edges),
                      "skipped": sum(1 for x in results if x.get("skipped")),
                      "next_word": nxt, "budget_left": guard.send_budget()[0]},
                     ensure_ascii=False, indent=1))


def main():
    p = argparse.ArgumentParser(description="智联打招呼:probe 侦察 / dry 干跑预演(不点)")
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("probe", help="只读打印按钮存在性与弹窗骨架")
    pr.add_argument("--url", help="独立详情页 URL;不给则侦察当前标签页")
    d = sub.add_parser("dry", help="干跑预演:只读断言「先聊聊」+ 拟稿落账(不点)")
    d.add_argument("--max", type=int, default=5, help="本轮最多预演几个岗位")
    sd = sub.add_parser("send", help="🔴 真发「先聊聊」(双闸门:还需 config.mode=real)")
    sd.add_argument("--max", type=int, default=1, help="本轮最多真发几个(默认 1=单岗试水)")
    args = p.parse_args()

    if args.cmd == "probe":
        ok, why = guard.check_hours()
        if not ok:
            raise SystemExit(f"✗ 时段闸门:{why}")
        if args.url:
            print(f"→ 导航 {args.url}", file=sys.stderr)
            bridge.navigate(args.url, new_tab=False)
            guard.pace_sleep()
        url = bridge.page_url() or ""
        text = bridge.page_text() or ""
        r = guard.check_page(url, text)
        if r["verdict"] != "ok":
            raise SystemExit(f"✗ 熔断:{r['evidence']}。{r['action']}")
        logged, why = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
        print(f"→ {why}", file=sys.stderr)
        if not logged:
            raise SystemExit(f"✗ 登录闸门:{why}")

        probe = bridge.evaluate(PROBE_JS)
        print(json.dumps({
            "ok": True, "readonly": True, "clicked": False,
            "note": "probe 只侦察不点击。「先聊聊」点击后行为未实测;"
                    "真发需用户对智联单独授权后再开。",
            "login": logged, "probe": probe,
        }, ensure_ascii=False, indent=1))
    elif args.cmd == "dry":
        # 切回智联标签再探登录(2026-09-15 教训:用户可能在用浏览器,活动标签
        # 是别的站点时登录判据会误报);dry 内部逐页做熔断
        try:
            bridge.select_tab("zhaopin.com")
        except SystemExit:
            pass
        logged, why = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
        print(f"→ {why}", file=sys.stderr)
        if not logged:
            raise SystemExit(f"✗ 登录闸门:{why}")
        dry(max_n=args.max)
    elif args.cmd == "send":
        send(max_n=args.max)


if __name__ == "__main__":
    main()
