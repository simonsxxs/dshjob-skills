#!/usr/bin/env python3
"""apply.py —— 51JOB「立即申请」投递侦察 + 干跑预演 + 真发(2026-09-14)

🔴 红线:probe/dry 全程不点任何按钮;真发走白名单。
- probe:只读打印「立即申请」按钮与简历选择弹窗结构;
- dry:干跑预演——逐个导航岗位详情页,**只读**断言「立即申请」(a.btn)与
  投递弹窗骨架(.apply-component-resume-dialog,常驻 DOM)存在,生成投递拟稿,
  落总账(发送状态=未发送(干跑),话术列存拟稿),**全程不点「立即申请」**
  及弹窗内任何确认钮;
- 真发(multi-platform-realsend,列表页锚定 2026-09-14 用户口径):`send` 子命令,
  双闸门缺一不可 —— CLI `--send` 语义(send 子命令本身就是真发入口)+
  config.json mode=real(mode=dry_run 时代码级拒绝)。用户对 51JOB 单独说
  「可以真发」后才允许切 real。流程 = 搜索出列表 → 看这一批卡片 → 匹配的进
  详情 → 点「立即申请」→ 回列表继续下一张,**不盲跳详情页**:一次导航列表
  搜索 URL → 逐岗按 sensorsdata **jobId 在列表定位卡片**(找不到滚一屏再找,
  仍无 skip)→ same-tab 进详情(pace ≥20s)→ 两步投递:「立即申请」a.btn →
  选简历弹窗 → footer「立即申请」确认 → **navigate 回列表**(每岗导航=去+回
  2 次,--max 默认 1)。熔断检查只按 URL 判(JD 正文可能含「拖动/滑块」业务词,
  坑 8);任何验证码/安全验证 URL 命中 → 整轮停,此时**不回列表**(宁停勿冲,
  停止一切浏览器动作)。

侦察对象(全部勘测实证选择器):
- 「立即申请」 a.btn(href="javascript:;")
- 简历选择弹窗(常驻 DOM,预置隐藏):.apply-component-resume-dialog
  正文「请选择需要投递的简历」,footer 确认按钮在
  .apply-component-resume-dialog-footer
- ⚠️ 弹窗**内部**简历项选择器未勘测:send 回读时 dump 弹窗结构进结果 JSON
  (试水取证),按「形似简历项」启发式找(找不到记失败不硬点),试水后固化
- 「立即沟通」 span.but(同容器有「微信扫码」div.chat,疑似跳微信 ——
  SHALL NOT 纳入自动化,这里只记录存在性)
- 列表锚定实证(2026-09-14 23:36-23:55 补勘,详见 references 补充章节):
  搜索页卡片内**无投递按钮**(「立即申请」只在独立详情页,无内联面板);
  点 `.joblist-item` 会**开新标签**并切走焦点(列表标签留后台)——
  同页往返用 same-tab navigate,不点卡(点卡方案要 close_tab/find_tab,不采用)。

用法:
  apply.py probe                          # 侦察当前页(需已在详情页)
  apply.py probe --url <jobs.51job.com/城市拼音/jobId.html>
  apply.py dry [--max 5]                  # 干跑预演:对总账 discovered 岗位逐个预演
  apply.py send [--max 1]                 # 🔴 真发(列表页锚定批量投递;双闸门;默认单岗试水)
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
import wj_parse as wp  # noqa: E402

PROBE_JS = (
    "(()=>{const q=s=>document.querySelector(s);"
    "const qa=s=>[...document.querySelectorAll(s)];"
    "const t=e=>e?(e.textContent||'').replace(/\\s+/g,' ').trim():null;"
    "const dlg=q('.apply-component-resume-dialog');"
    "const btns=qa('a.btn').map(b=>t(b)).filter(Boolean);"
    "const footer=q('.apply-component-resume-dialog-footer');"
    "return JSON.stringify({"
    "url:location.href,"
    "apply_btns:btns,"                                       # 「立即申请」等 a.btn 文案
    "comm_btn:t(q('span.but')),"                             # 「立即沟通」(疑似跳微信,不自动化)
    "wechat_hint:!!q('.butbox.initiator .chat'),"            # 同容器「微信扫码」提示
    "resume_dialog_exists:!!dlg,"
    "resume_dialog_visible:dlg?getComputedStyle(dlg).display!=='none':false,"
    "resume_dialog_text:dlg?t(dlg).slice(0,300):null,"
    "resume_dialog_footer:footer?t(footer).slice(0,200):null"
    "})})()"
)

# 平台侧已投递态预检(2026-09-15 用户误点事件勘测实证):已投的岗,详情页
# 可见按钮 div.apply-btn-new.big.disabled 文本=「已投递」(未投=「立即申请」;
# a.btn/弹窗骨架是常驻隐藏 DOM,不能当判据,必须看可见的 apply-btn-new)。
APPLY_STATE_JS = (
    "(()=>{const b=document.querySelector('.apply-btn-new');"
    "if(!b)return JSON.stringify({applied:false});"
    "const t=(b.textContent||'').replace(/\\s+/g,' ').trim();"
    "const rc=b.getBoundingClientRect();"
    "return JSON.stringify({applied:t.indexOf('已投递')>=0&&rc.width>0,"
    "text:t})})()"
)

# 干跑只读断言:「立即申请」可见按钮(.apply-btn-new,2026-09-15 误点事件勘测
# 实证:可见申请按钮是 div.apply-btn_new —— 未投=「立即申请」/已投=「已投递」
# disabled;a.btn 是弹窗骨架里的隐藏元素不能当判据)+ 弹窗骨架常驻 DOM。
# 不点任何元素,纯 querySelector。
DRY_ASSERT_JS = (
    "(()=>{const q=s=>document.querySelector(s);"
    "const qa=s=>[...document.querySelectorAll(s)];"
    "const t=e=>e?(e.textContent||'').replace(/\\s+/g,' ').trim():null;"
    "const bnew=qa('.apply-btn-new').find(x=>x.getBoundingClientRect().width>0)||null;"
    "const btns=qa('a.btn').map(b=>t(b)).filter(Boolean);"
    "const apply=btns.find(x=>x.includes('立即申请'))||null;"
    "const dlg=q('.apply-component-resume-dialog');"
    "return JSON.stringify({url:location.href,"
    "apply_btn_new:bnew?t(bnew):null,"
    "apply_btn:apply,"
    "dialog_exists:!!dlg,"
    "dialog_footer_exists:!!q('.apply-component-resume-dialog-footer')"
    "})})()"
)


def _apply_draft(job):
    """投递拟稿(模板兜底;真投版可在弹窗内选默认简历后确认,本期只拟稿)。"""
    title = (job.get("岗位") or "这个岗位").strip()
    company = (job.get("公司") or "").strip()
    salary = (job.get("薪资") or "").strip()
    draft = f"拟向{company or '贵司'}投递「{title}」岗位(默认在线简历)"
    if salary:
        draft += f",薪资{salary}与期望相符"
    return draft + ";正式投递走「立即申请」→ 选简历弹窗确认,本干跑未点击。"


def dry(max_n=5):
    """干跑预演:对总账 job51 discovered 岗位逐个导航详情页,只读断言
    「立即申请」a.btn + 投递弹窗骨架存在 → 拟稿 → 落账
    (发送状态=未发送(干跑),话术列存拟稿)。

    目标筛选:stage=discovered 且话术为空。
    注:collect 在 dry_run 下落账时已把发送状态写成「未发送(干跑)」,
    所以不能用「发送状态为空」筛;话术为空才是「还没预演过」的可靠信号。
    断言失败或熔断 → 发送状态记「失败」+ 事件,继续下一个。全程不点按钮。
    单轮详情导航数走 guard.detail_sample_cap 硬上限(51JOB 默认 ≤3)。
    """
    ok, why = guard.check_hours()
    if not ok:
        raise SystemExit(f"✗ 时段闸门:{why}")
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
        guard.pace_sleep()   # 导航间隔 ≥20s
        # 熔断检查(详情页只按 URL 判:JD 正文可能含熔断词业务词)
        purl = bridge.page_url() or ""
        r = guard.check_page(purl, "")
        if r["verdict"] != "ok":
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, f"干跑预演失败:熔断 {r['evidence'][:60]}")
            results.append({"rid": rid, "title": title, "ok": False,
                            "why": f"熔断:{r['evidence'][:60]}"})
            print(json.dumps(results[-1], ensure_ascii=False))
            continue
        if not login_checked:
            logged, why_l = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
            print(f"→ {why_l}", file=sys.stderr)
            if not logged:
                raise SystemExit(f"✗ 登录闸门:{why_l}")
            login_checked = True
        a = bridge.evaluate(DRY_ASSERT_JS)
        if isinstance(a, str):
            a = json.loads(a)
        if not a.get("apply_btn") or not a.get("dialog_exists"):
            miss = []
            if not a.get("apply_btn"):
                miss.append("「立即申请」a.btn 未找到")
            if not a.get("dialog_exists"):
                miss.append("投递弹窗骨架未找到")
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, f"干跑预演失败:{'/'.join(miss)}(只读断言)")
            results.append({"rid": rid, "title": title, "ok": False,
                            "why": "/".join(miss), "url": a.get("url")})
            print(json.dumps(results[-1], ensure_ascii=False))
            continue
        draft = _apply_draft(job)
        store.set_job_fields(rid, {"发送状态": "未发送(干跑)", "话术": draft})
        store.add_event(rid, "干跑预演:「立即申请」+投递弹窗骨架均在,拟稿已落话术列,未点击")
        results.append({"rid": rid, "title": title, "ok": True,
                        "apply_btn": a["apply_btn"],
                        "dialog_footer": a.get("dialog_footer_exists"),
                        "draft": draft})
        print(json.dumps(results[-1], ensure_ascii=False))
    store.set_meta({"apply_dry_last": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "apply_dry_n": len(results)})
    ok_n = sum(1 for x in results if x.get("ok"))
    fail_n = len(results) - ok_n
    skip_n = len(targets) - len(results)
    print(json.dumps({"summary": {"total_targets": len(targets), "ran": len(results),
                                  "ok": ok_n, "fail": fail_n, "skipped": skip_n,
                                  "clicked": False}},
                     ensure_ascii=False))
    print(f"—— 干跑预演完成:{ok_n}/{len(results)} 通过,全程未点任何按钮")


# ---------- 真发「立即申请」(multi-platform-realsend;列表页锚定批量投递,2026-09-14 用户口径) ----------
# 🔴 流程口径(用户 2026-09-14 指定,全平台统一):搜索出列表 → 看这一批卡片 →
# 匹配的进详情采集 → 点「立即申请」→ 回列表继续下一张;**不盲跳详情页**。
# 51JOB 形态(2026-09-14 补勘):搜索页卡片内无投递按钮,「立即申请」只在
# 独立详情页。v1 同页往返(same-tab 去详情 + navigate 回列表)在 2026-09-15
# 实战暴露两个问题:① 回列表整页重载丢滚动位置;② 重载触发推荐流换卡,
# collect 采到的通过岗到 send 时 not_in_list。**2026-09-15 用户新口径(现行)**:
# 列表标签页全程不动(保滚动/保批次),详情页由会话**开新标签**进
# (navigate newTab,等效点卡片开新标签且 daemon 可接管),读完/投完
# close_tab 关掉,find_tab 切回列表继续 —— 仍是「一个列表标签 + 至多一个
# 临时详情标签」,符合单列表页铁律。列表锚定保留:只投当前列表页可见
# jobId 的岗(read sensorsdata,不点卡)。

SEND_MARK = "[data-send-target]"   # 真发点击唯一入口:先给按钮打标记再 real-click(白名单)

MARK_BTN_JS = (
    "(()=>{const t=e=>e?(e.textContent||'').replace(/\\s+/g,' ').trim():'';"
    # 🔴 2026-09-15 两轮真发教训:① 可见申请按钮是 div.apply-btn-new,
    # a.btn 是弹窗骨架里的隐藏元素(CDP 点了没反应);② 按钮文案有 variants
    # ——有的页「立即申请」,有的页「立即投递」(jobId=171567462 实证可见
    # 203x48「立即投递」),两种都认;「已投递」disabled 由 APPLY_STATE_JS
    # 先挡,这里再排除一次双保险。
    "const vis=e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0;};"
    "const b=[...document.querySelectorAll('.apply-btn-new')]"
    ".find(x=>vis(x)&&x.className.indexOf('disabled')<0"
    "&&(t(x).indexOf('立即申请')>=0||t(x).indexOf('立即投递')>=0));"
    "if(!b)return JSON.stringify({ok:false,reason:'no-btn'});"
    "b.setAttribute('data-send-target','1');"
    "return JSON.stringify({ok:true,text:t(b)})})()"
)
UNMARK_JS = ("(()=>{const e=document.querySelector('[data-send-target]');"
             "if(e)e.removeAttribute('data-send-target');return 'ok'})()")

# 第一步点击「立即申请」a.btn 后的权威回读(四相的前两相):
# ① 弹窗 .apply-component-resume-dialog 可见 = 第一步达成;② dump 弹窗内部结构
# (textContent 前 500 字 + 子元素 tag.class 轮廓,试水取证 —— 弹窗内部选择器未勘测,
# dump 回写 references 后才能固化)。
DIALOG_READBACK_JS = (
    "(()=>{const q=s=>document.querySelector(s);"
    "const t=e=>e?(e.textContent||'').replace(/\\s+/g,' ').trim():'';"
    "const dlg=q('.apply-component-resume-dialog');"
    "if(!dlg)return JSON.stringify({url:location.href,dialog_exists:false,"
    "dialog_visible:false,dialog_text:null,outline:[]});"
    "const cs=getComputedStyle(dlg);"
    "const visible=cs.display!=='none'&&cs.visibility!=='hidden'"
    "&&dlg.offsetWidth>0&&dlg.offsetHeight>0;"   # 常驻隐藏弹窗:display/visibility/尺寸三判
    "const outline=[...dlg.querySelectorAll('*')].slice(0,40)"
    ".map(e=>e.tagName+'.'+(typeof e.className==='string'?e.className:''))"
    ".filter(x=>x.length>2&&x.length<80);"
    "return JSON.stringify({url:location.href,dialog_exists:true,"
    "dialog_visible:visible,dialog_text:t(dlg).slice(0,500),outline})})()"
)

# 第三相:在弹窗内按「形似简历项」启发式找第一个候选并打标记 —— li/label/单选复选
# 容器且文案含「简历」、文案短(防命中包住整个弹窗的大容器)。找不到不硬点:
# 记失败保留 dump,等试水固化精确选择器(选择器未勘测,不盲猜)。
FIND_RESUME_JS = (
    "(()=>{const dlg=document.querySelector('.apply-component-resume-dialog');"
    "if(!dlg)return JSON.stringify({ok:false,reason:'no-dialog'});"
    "const t=e=>(e.textContent||'').replace(/\\s+/g,' ').trim();"
    "const cands=[...dlg.querySelectorAll("
    "'li,label,[class*=\"radio\"],[class*=\"checkbox\"],[class*=\"resume\"],[class*=\"Resume\"]')]"
    ".filter(e=>t(e).includes('简历')&&t(e).length>0&&t(e).length<200);"
    "if(!cands.length)return JSON.stringify({ok:false,reason:'no-resume-item'});"
    "cands[0].setAttribute('data-send-target','1');"
    "return JSON.stringify({ok:true,text:t(cands[0]).slice(0,80),"
    "tag:cands[0].tagName})})()"
)

# 第四相确认:footer .apply-component-resume-dialog-footer 里文案含「立即申请」
# 的按钮(取文案最短者 = 按钮本体,不点包住别的大容器),打标记交给 real-click。
FOOTER_BTN_JS = (
    "(()=>{const f=document.querySelector('.apply-component-resume-dialog-footer');"
    "if(!f)return JSON.stringify({ok:false,reason:'no-footer'});"
    "const t=e=>(e.textContent||'').replace(/\\s+/g,' ').trim();"
    "const btns=[...f.querySelectorAll('button,a,[role=\"button\"],span,div')]"
    ".filter(e=>t(e).includes('立即申请')||t(e).includes('立即投递'));"
    "if(!btns.length)return JSON.stringify({ok:false,reason:'no-confirm-btn'});"
    "const btn=btns.sort((a,b)=>t(a).length-t(b).length)[0];"
    "btn.setAttribute('data-send-target','1');"
    "return JSON.stringify({ok:true,text:t(btn)})})()"
)

# 确认后的终态回读:弹窗隐藏 + URL 无熔断词(只按 URL 判,坑 8)才算投递成功。
FINAL_READBACK_JS = (
    "(()=>{const dlg=document.querySelector('.apply-component-resume-dialog');"
    "let visible=false;"
    "if(dlg){const cs=getComputedStyle(dlg);"
    "visible=cs.display!=='none'&&cs.visibility!=='hidden'"
    "&&dlg.offsetWidth>0&&dlg.offsetHeight>0;}"
    "return JSON.stringify({url:location.href,dialog_exists:!!dlg,"
    "dialog_visible:visible})})()"
)


def _word_of(job):
    """岗位来源词:新字段「来源搜索词」优先;老记录回退解析匹配理由里的 kw=...。"""
    w = (job.get("来源搜索词") or "").strip()
    if w:
        return w
    m = re.search(r"kw=([^;]+)", job.get("匹配理由") or "")
    return m.group(1).strip() if m else ""


def _click_marked(mark_js):
    """标记 → real_click → 清标记。真发点击唯一入口(SEND_MARK 白名单);
    标记失败(元素没找到)返回带 reason 的 dict,不硬点。"""
    m = bridge.evaluate(mark_js)
    if isinstance(m, str):
        m = json.loads(m)
    if not m.get("ok"):
        return m
    try:
        bridge.real_click(SEND_MARK)
    finally:
        try:
            bridge.evaluate(UNMARK_JS)
        except SystemExit:
            pass
    return m


def _job_id_of(job):
    """岗位 jobId = 列表锚定的精确锚点。JD链接(jobs.51job.com/{拼音}/{jobId}.html)
    正则取;取不到回退「备注」列的 jobId=...(collect 落账时写入);都没有返回 ''。"""
    m = re.search(r"jobs\.51job\.com/[^/]+/(\d+)\.html", job.get("JD链接") or "")
    if m:
        return m.group(1)
    m = re.search(r"jobId=(\d+)", job.get("备注") or "")
    return m.group(1) if m else ""


def _find_card(jid):
    """在当前列表页按 jobId 精确找卡(sensorsdata 结构化锚点)。
    复用 collect 的 CARD_EXTRACT_JS + parse_cards;⚠️ 只信 sensorsdata 的
    jobId 精确匹配 —— 标题文本匹配会撞「同岗位不同公司」的卡,不用。
    返回解析后的卡片 dict(job_id/title/...);找不到返回 None(调用方滚一屏
    再找一次,仍无则 skip not_in_list,不盲跳详情页)。"""
    if not jid:
        return None
    raw = bridge.evaluate(wp.CARD_EXTRACT_JS)
    for c in wp.parse_cards(raw):
        if c.get("job_id") == jid:
            return c
    return None


def _two_step_apply(rid):
    """独立详情页上的两步「立即申请」+ 四相回读 + 落账(从旧版 send 逐分支
    搬来,分支语义不变)。返回结果 dict;stop:True = 熔断,调用方整轮停且
    **不回列表**(宁停勿冲:停止一切浏览器动作)。"""
    a = bridge.evaluate(DRY_ASSERT_JS)
    if isinstance(a, str):
        a = json.loads(a)
    if not a.get("apply_btn_new") or not a.get("dialog_exists"):
        store.set_job_fields(rid, {"发送状态": "失败"})
        store.add_event(rid, "真发失败:可见「立即申请」按钮(.apply-btn_new)"
                        f"或投递弹窗骨架未找到(apply_btn_new={a.get('apply_btn_new')!r})")
        return {"rid": rid, "ok": False, "why": "按钮/弹窗骨架未找到"}
    # —— 第一步:点可见「立即申请」.apply-btn-new(标记后 real-click)——
    try:
        mb = _click_marked(MARK_BTN_JS)
        if not mb.get("ok"):
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, f"真发失败:标记按钮失败 {mb.get('reason')}")
            return {"rid": rid, "ok": False, "why": "标记按钮失败"}
        time.sleep(3)
        # —— 回读①+②:点击后两种达成形态(2026-09-15 真发实测)——
        #   A. 一步直投:账号已有默认简历 → 无弹窗,直接跳
        #      jobs.51job.com/applysuccess.php?jobid=<jid>(权威成功判据);
        #   B. 两步:选简历弹窗可见 → 走原弹窗流程。
        rb = bridge.evaluate(DIALOG_READBACK_JS)
        if isinstance(rb, str):
            rb = json.loads(rb)
        if guard.check_page(rb.get("url") or "", "")["verdict"] != "ok":
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, "真发中断:点击后 URL 命中熔断词 —— 整轮停")
            return {"rid": rid, "ok": False, "why": "熔断,整轮停", "stop": True,
                    "readback": rb}
        cur_url = rb.get("url") or ""
        m_land = re.search(r"applysuccess\.php\?jobid=(\d+)", cur_url)
        if m_land:
            jid_me = _job_id_of(store.get_job(rid) or {})
            if not jid_me or m_land.group(1) == jid_me:
                guard.send_count(1)
                store.mark_sent(rid, time.strftime("%Y-%m-%d %H:%M:%S"))
                store.add_event(rid, "真发成功(一步直投,默认简历无弹窗),落地页:"
                                + cur_url[:100])
                return {"rid": rid, "ok": True, "one_step": True,
                        "landing": cur_url[:100]}
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, f"真发失败:落地页 jobid={m_land.group(1)} 与目标 "
                            f"{jid_me} 不符(张冠李戴保护):" + cur_url[:100])
            return {"rid": rid, "ok": False, "why": "落地页 jobid 不符",
                    "readback": rb}
        if not rb.get("dialog_visible"):
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, "真发失败:点击申请按钮后既无落地页也无弹窗"
                            "(试水取证):" + json.dumps(rb, ensure_ascii=False)[:200])
            return {"rid": rid, "ok": False, "why": "弹窗未出现", "readback": rb}
        store.add_event(rid, "真发第一步达成:选简历弹窗已打开")
        dump = {"dialog_text": rb.get("dialog_text"), "outline": rb.get("outline")}
        # —— 回读③:启发式找简历项并点第一个;找不到记失败保留 dump ——
        fr = bridge.evaluate(FIND_RESUME_JS)
        if isinstance(fr, str):
            fr = json.loads(fr)
        if not fr.get("ok"):
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, f"真发失败:{fr.get('reason')}"
                            "(弹窗内部未实证,待试水固化,不盲猜硬点):"
                            + json.dumps(dump, ensure_ascii=False)[:200])
            return {"rid": rid, "ok": False,
                    "why": "弹窗内简历项未找到(内部未实证)", "dialog_dump": dump}
        cr = _click_marked(FIND_RESUME_JS)   # 同一 JS 再执行:标记→点击→清标记
        if not cr.get("ok"):
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, f"真发失败:简历项点击失败 {cr.get('reason')}"
                            "(弹窗内部未实证,待试水固化):"
                            + json.dumps(dump, ensure_ascii=False)[:200])
            return {"rid": rid, "ok": False, "why": "简历项点击失败(内部未实证)",
                    "dialog_dump": dump}
        time.sleep(1.5)
        # —— 第四相:footer「立即申请」确认(标记后 real-click)——
        fb = _click_marked(FOOTER_BTN_JS)
        if not fb.get("ok"):
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, f"真发失败:footer 确认按钮 {fb.get('reason')}"
                            ":" + json.dumps(dump, ensure_ascii=False)[:200])
            return {"rid": rid, "ok": False, "why": "footer 确认按钮未找到",
                    "dialog_dump": dump}
        time.sleep(3)
        fin = bridge.evaluate(FINAL_READBACK_JS)
        if isinstance(fin, str):
            fin = json.loads(fin)
        if guard.check_page(fin.get("url") or "", "")["verdict"] != "ok":
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, "真发中断:确认后 URL 命中熔断词"
                            "(疑似验证码/安全验证)—— 整轮停:"
                            + (fin.get("url") or "")[:100])
            return {"rid": rid, "ok": False, "why": "熔断,整轮停", "stop": True,
                    "readback": fin}
        if not fin.get("dialog_visible"):
            guard.send_count(1)   # 2026-09-15 修正:只有终态达成才计数,
            # 失败路径(弹窗未出现/内部未实证/确认未关)不再耗日额度
            store.mark_sent(rid, time.strftime("%Y-%m-%d %H:%M:%S"))
            store.add_event(rid, "真发成功:两步投递完成(弹窗已关闭,"
                            "选简历项=" + str(fr.get("text")) + ")")
            return {"rid": rid, "ok": True, "resume_item": fr.get("text"),
                    "confirm_btn": fb.get("text")}
        store.set_job_fields(rid, {"发送状态": "失败"})
        store.add_event(rid, "真发失败:footer 确认后弹窗未关闭"
                        "(试水取证,判据待人工固化):"
                        + json.dumps(fin, ensure_ascii=False)[:200])
        return {"rid": rid, "ok": False, "why": "确认后弹窗未关闭", "readback": fin}
    finally:
        try:
            bridge.evaluate(UNMARK_JS)
        except SystemExit:
            pass


def send(max_n=1):
    """🔴 真发「立即申请」(列表页锚定批量投递)。双闸门:send 子命令本身 +
    config.mode=real(缺一拒绝)。序列:联锁→时段→轮换词→额度→登录→**一次**
    导航列表搜索 URL(collect 同款 wp.search_url(当前词);搜索 URL 无城市参数,
    城市只用于拼详情 URL)→持锁→逐岗(列表按 jobId 定位卡→滚屏兜底→same-tab
    进详情→熔断复检(仅 URL)→详情 URL 含 jobId 核对(坑 2)→额度复检→
    两步申请+四相回读(_two_step_apply)→落账→navigate 回列表→pace→下一岗)。
    每岗导航=去+回 2 次,--max 默认 1;熔断/额度尽 = 整轮停,**不回列表**
    (停止一切浏览器动作,宁停勿冲)。"""
    guard.require_real_mode()
    ok, why = guard.check_hours()
    if not ok:
        raise SystemExit(f"✗ 时段闸门:{why}")
    word, rot = guard.rotation_word()          # 队列与词绑定,防串词
    left, cap = guard.send_budget()
    if left <= 0:
        raise SystemExit(f"✗ 日发送额度已用完({cap});明日再战。")
    logged, why = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
    print(f"→ {why}", file=sys.stderr)
    if not logged:
        raise SystemExit(f"✗ 登录闸门:{why}")
    # 城市只用于拼详情 URL 拼音(搜索 URL 无城市参数,勘测实证)
    try:
        _c = ((json.load(open(bridge.CONFIG_PATH, encoding="utf-8"))
               .get("search") or {}).get("cities")) or "徐州"
        city = _c[0] if isinstance(_c, list) and _c else (
            _c if isinstance(_c, str) and _c.strip() else "徐州")
    except (OSError, json.JSONDecodeError):
        city = "徐州"

    def _pending(word):
        return [j for j in store.list_jobs()
                if j.get("stage") == "discovered"
                and j.get("发送状态") in ("未发送(干跑)", "待发送", "")
                and _word_of(j) == word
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
                          "note": f"词「{word}」无待投岗位(全部终态或未采集);"
                                  f"跑 collect 采该词,或已投完等轮换"}, ensure_ascii=False))
        return

    # —— 一次导航列表(collect 同款搜索 URL,当前词);每岗去详情申请后回到这里 ——
    list_url = wp.search_url(word)
    # 2026-09-15 实战:51JOB 默认推荐排序,每次导航可能换一批卡(collect 采到的
    # 通过岗到 send 时 not_in_list 空转)。已在同 URL 列表页(如刚跑完 collect)
    # 就复用,不重新导航换一批。
    if (bridge.page_url() or "") != list_url:
        print(f"→ 导航列表页(一次): {list_url}", file=sys.stderr)
        bridge.navigate(list_url, new_tab=False)
        guard.pace_sleep()
    bridge.activate()      # 激活标签:后台标签懒加载会被节流(坑 7)
    time.sleep(1.5)
    # 当前页可见的通过岗优先(2026-09-15 not_in_list 教训:推荐流换页,
    # 不可见的岗排后面,可见的先投,一轮能落袋几条是几条)
    try:
        _vis = {c.get("job_id") for c in
                wp.parse_cards(bridge.evaluate(wp.CARD_EXTRACT_JS)) if c.get("job_id")}
        if _vis:
            targets.sort(key=lambda j: 0 if _job_id_of(j) in _vis else 1)
            print(f"→ 当前页可见通过岗 {sum(1 for j in targets if _job_id_of(j) in _vis)}"
                  f"/{len(targets)}(可见优先)", file=sys.stderr)
    except SystemExit:
        pass

    def _close_detail_back():
        """关当前详情标签,切回列表标签(列表页零重载:滚动位置/卡片批次不动;
        2026-09-15 用户新口径:看完 JD/投完关详情页,回原列表继续下一张)。
        close 失败不硬来(报错冒泡由外层 finally 兜底释放锁)。"""
        bridge.call("close_tab", {})
        bridge.select_tab(list_url)   # find_tab 用完整 URL 精确切回本会话列表标签
        bridge.activate()
        time.sleep(1.0)

    results, sent, failed = [], 0, 0
    store.browser_lock_acquire(wait_sec=30)
    try:
        for job in targets[:max_n]:
            rid, title = job.get("_rid"), job.get("岗位", "?")
            jid = _job_id_of(job)
            if not jid:
                store.set_job_fields(rid, {"发送状态": "失败"})
                store.add_event(rid, "真发失败:JD链接/备注都解析不出 jobId,"
                                "无法在列表锚定")
                failed += 1
                results.append({"rid": rid, "ok": False, "why": "无jobId"})
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            # —— 列表锚定:先在当前列表定位这张卡,定位不到不盲跳详情 ——
            card = _find_card(jid)
            if card is None:
                bridge.scroll_load(max_rounds=8, stable_rounds=2, log_every=0)  # 滚一屏再找
                guard.pace_sleep()
                card = _find_card(jid)
            if card is None:
                store.add_event(rid, "真发跳过:当前列表批中未找到该岗位卡片"
                                f"(jobId={jid} 不在当前页,可能翻页/下架)")
                failed += 1
                results.append({"rid": rid, "ok": False, "why": "not_in_list"})
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            url = (job.get("JD链接") or "").strip()
            if not url:   # JD链接缺失时用 jobId 直拼(城市拼音走 config)
                try:
                    url = wp.detail_url(jid, city)
                except SystemExit:
                    url = ""
            if not url:
                store.set_job_fields(rid, {"发送状态": "失败"})
                store.add_event(rid, "真发失败:无 JD链接 且拼不了详情 URL")
                failed += 1
                results.append({"rid": rid, "ok": False, "why": "无JD链接"})
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            print(f"→ [{word}] {title}(jobId={jid}) 开详情新标签 {url}", file=sys.stderr)
            bridge.navigate(url, new_tab=True)   # 2026-09-15 用户新口径:列表页不动
            bridge.activate()   # 🔴 新标签必须 bringToFront,否则 real-click 落空
            guard.pace_sleep()  # (智联已犯过的错 15 同款;列表标签仍在后台原样)
            
            # 熔断只按 URL 判:JD 正文可能含「拖动/滑块」业务词(坑 8)
            r = guard.check_page(bridge.page_url() or "", "")
            if r["verdict"] != "ok":
                store.set_job_fields(rid, {"发送状态": "失败"})
                store.add_event(rid, f"真发中断:熔断 {r['evidence'][:60]} —— 整轮停")
                results.append({"rid": rid, "ok": False, "why": "熔断,整轮停"})
                print(json.dumps(results[-1], ensure_ascii=False))
                break                                    # 宁停勿冲,不回列表
            cur = bridge.page_url() or ""
            if jid not in cur:   # 张冠李戴保护(坑 2):详情页必须是这张卡
                store.set_job_fields(rid, {"发送状态": "失败"})
                store.add_event(rid, "真发失败:详情 URL 不含该 jobId(坑 2):"
                                + cur[:100])
                failed += 1
                results.append({"rid": rid, "ok": False, "why": "detail_url_mismatch"})
                print(json.dumps(results[-1], ensure_ascii=False))
                _close_detail_back()
                continue
            if guard.send_budget()[0] <= 0:
                store.add_event(rid, "真发跳过:日额度用完")
                results.append({"rid": rid, "ok": False, "why": "日额度用完,整轮停"})
                print(json.dumps(results[-1], ensure_ascii=False))
                break
            # —— 平台侧已投递预检(2026-09-15 用户误点事件勘测实证:已投的岗
            #    可见按钮 div.apply-btn-new.big.disabled 文本=「已投递」)。
            #    已投的岗 mark_sent 落账,绝不重复投、不耗额度。 ——
            st = bridge.evaluate(APPLY_STATE_JS)
            if isinstance(st, str):
                try:
                    st = json.loads(st)
                except ValueError:
                    st = {}
            if (st or {}).get("applied"):
                store.mark_sent(rid, time.strftime("%Y-%m-%d %H:%M:%S"))
                store.add_event(rid, "平台侧已投递(按钮态=已投递 disabled),"
                                "mark_sent 落账不重复投")
                results.append({"rid": rid, "ok": True, "skipped": "已投递"})
                print(json.dumps(results[-1], ensure_ascii=False))
                _close_detail_back()
                continue
            # —— 两步申请 + 四相回读(独立详情页;分支语义沿用旧版)——
            res = _two_step_apply(rid)
            results.append(res)
            if res.get("ok"):
                sent += 1
            else:
                failed += 1
            print(json.dumps(res, ensure_ascii=False))
            if res.get("stop"):
                break          # 熔断:整轮停,不关标签不回列表(停止一切浏览器动作)
            _close_detail_back()   # 投完/失败都关详情标签,列表页原样继续
    finally:
        store.browser_lock_release()

    # 词终态:该词已无待投岗位且队里还有下一词 → 标记投完,下一轮自动切词
    nxt = ""
    if not _pending(word):
        q = rot.get("queue") or []
        if word in q and q.index(word) + 1 < len(q):
            guard.rotation_mark_done(word)
            nxt = q[q.index(word) + 1]
    store.set_meta({"send_last": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "send_word": word, "send_sent": sent, "send_failed": failed})
    print(json.dumps({"ok": True, "mode": "real",
                      "flow": "列表页锚定/新标签往返/两步申请",
                      "word": word, "sent": sent, "failed": failed,
                      "edge_jobs": len(edges),
                      "next_word": nxt, "budget_left": guard.send_budget()[0]},
                     ensure_ascii=False, indent=1))


def main():
    p = argparse.ArgumentParser(
        description="51JOB「立即申请」:probe 侦察 / dry 干跑预演(不点)/ "
                    "send 真发(列表页锚定批量投递,双闸门)")
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("probe", help="只读打印「立即申请」按钮与选简历弹窗结构")
    pr.add_argument("--url", help="详情页 URL;不给则侦察当前标签页")
    d = sub.add_parser("dry", help="干跑预演:只读断言「立即申请」+弹窗骨架 + 拟稿落账(不点)")
    d.add_argument("--max", type=int, default=5, help="本轮最多预演几个岗位(受详情取样上限压顶)")
    sd = sub.add_parser("send", help="🔴 真发「立即申请」(列表页锚定批量投递;"
                                     "双闸门:还需 config.mode=real)")
    sd.add_argument("--max", type=int, default=1, help="本轮最多真投几个(默认 1=单岗试水)")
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
        r = guard.check_page(url, "")   # 详情页只按 URL 判:JD 正文可能含熔断词业务词
        if r["verdict"] != "ok":
            raise SystemExit(f"✗ 熔断:{r['evidence']}。{r['action']}")
        logged, why = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
        print(f"→ {why}", file=sys.stderr)
        if not logged:
            raise SystemExit(f"✗ 登录闸门:{why}")

        probe = bridge.evaluate(PROBE_JS)
        print(json.dumps({
            "ok": True, "readonly": True, "clicked": False,
            "note": "本期只侦察不点击。投递确认后行为(成功态/是否验证码)未实测;"
                    "真投需用户对 51JOB 单独授权后再开,不沿用其他平台授权。"
                    "「立即沟通」疑似跳微信,永不纳入自动化。",
            "login": logged, "probe": probe,
        }, ensure_ascii=False, indent=1))
    elif args.cmd == "dry":
        # dry 内部在首次详情页导航后做登录闸门,逐页做熔断
        dry(max_n=args.max)
    elif args.cmd == "send":
        send(max_n=args.max)


if __name__ == "__main__":
    main()
