#!/usr/bin/env python3
"""greet.py —— 鱼泡「发送简历/免费聊/拨打电话」侦察 + 干跑预演 + 真发(2026-09-14)

🔴 红线(multi-platform-dryrun):probe/dry 全程不点任何按钮。
- probe:只读打印详情页三按钮的存在性与文案;
- dry:干跑预演——逐个导航岗位详情页,**只读**断言
  `#JobDetailBaseInfoBox .afif` 三按钮中「免费聊」存在,生成打招呼拟稿,
  落总账(发送状态=未发送(干跑),话术列存拟稿),
  **全程不点「发送简历」「免费聊」「拨打电话」任何一个**;
- 三按钮点击后行为均未实测(勘测红线),真发「免费聊」需用户对鱼泡单独明确
  授权 + 行为实证(不沿用其他平台授权);「拨打电话」永不自动化(任何期)。
- 真发(multi-platform-realsend):`send` 子命令,双闸门缺一不可 ——
  send 子命令本身就是真发入口 + config.json mode=real(mode=dry_run 时代码级
  拒绝)。目标只有「免费聊」;「发送简历」非目标(设计决定,不做);
  「拨打电话」永不自动化。
- 真发流程 = **列表页锚定·同页往返**(2026-09-14 用户口径,全平台统一
  「搜索出列表→看这批卡片→匹配的定位→采集→点投递按钮→回列表→下一张」):
  关键词搜索页卡内**没有**「免费聊/发送简历/拨打电话」直达动作
  (2026-09-14 勘测实证,卡内动作是 /zhaogong/ 分类列表页形态)→ 投递必须
  进详情页 → 一次导航搜索列表 → 逐岗(列表定位卡 → link_probe → same-tab
  导航详情 → 熔断+落地核对 → 免费聊断言+标记点击 → 回读 → mark_sent/失败
  → navigate 回列表 → pace → 下一岗)。点击后权威回读判据候选 = URL 含
  yupao.com/chat(勘测预判跳聊天页;首次试水实证后固化进 references/)。

侦察对象(勘测实证):
- 详情页顶部容器 #JobDetailBaseInfoBox .afif 内 3 个并列动作,按序:
  发送简历(=投递路径)/ 免费聊(=沟通路径)/ 拨打电话(蓝领特色第三路径)
- 吸顶栏 #celling-fix-top .afif 复刻同样 3 个按钮 → 去重(按文案+容器分开列,
  buttons 数组按文案去重)
- ⚠️ 鱼泡 class 日更级不稳定:#JobDetailBaseInfoBox 是 ID 锚点(稳定),
  断言按「容器内按钮文本」判,不依赖 .afif/.addfh 之外的混淆 class。

用法:
  greet.py probe                          # 侦察当前页(需已在详情页)
  greet.py probe --url <zhaogong-url>     # 导航到详情页再侦察
  greet.py dry [--max 5]                  # 干跑预演:对总账 discovered 岗位逐个预演
  greet.py send [--max 1]                 # 🔴 真发「免费聊」(列表页锚定·同页往返;
                                          #    双闸门;默认单岗试水)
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
import yp_parse as yp  # noqa: E402

EXPECTED_BUTTONS = ["发送简历", "免费聊", "拨打电话"]   # 勘测实测顺序

PROBE_JS = (
    "(()=>{"
    "const read=sel=>{const box=document.querySelector(sel);"
    "if(!box)return null;"
    "return [...box.children].map(e=>(e.textContent||'').replace(/\\s+/g,' ').trim())};"
    "const top=read('#JobDetailBaseInfoBox .afif');"
    "const ceil=read('#celling-fix-top .afif');"
    "const all=(top||[]).concat(ceil||[]);"
    "const dedup=[...new Set(all)];"
    "return JSON.stringify({url:location.href,"
    "top_box:top,ceiling_box:ceil,buttons:dedup})})()"
)

# 干跑只读断言:#JobDetailBaseInfoBox(ID 锚点,稳定)内按文本找「免费聊」。
# 不依赖混淆 class 的存在性做通过判据(.afif 仅作首选容器,文本锚点兜底),
# 不点任何元素,纯 querySelector。
DRY_ASSERT_JS = (
    "(()=>{"
    "const box=document.querySelector('#JobDetailBaseInfoBox');"
    "if(!box)return JSON.stringify({url:location.href,freechat:null,where:null,"
    "buttons:null});"
    "const t=e=>(e.textContent||'').replace(/\\s+/g,' ').trim();"
    "const afif=box.querySelector('.afif');"
    "const scope=afif||box;"
    "const texts=[...scope.querySelectorAll('span,a,button,div')]"
    ".map(t).filter(x=>x&&x.length<=6);"
    "const dedup=[...new Set(texts)];"
    "const fc=dedup.find(x=>x.includes('免费聊'))||null;"
    "return JSON.stringify({url:location.href,freechat:fc,"
    "where:afif?'.afif':'box-fallback',buttons:dedup})})()"
)


def _greeting_draft(job):
    """打招呼拟稿(模板兜底;真发版按「免费聊」打开会话后再发,本期只拟稿)。"""
    title = (job.get("岗位") or "这个岗位").strip()
    company = (job.get("公司") or "").strip()
    salary = (job.get("薪资") or "").strip()
    draft = f"您好,我对{company or '贵司'}的「{title}」岗位很感兴趣"
    if salary:
        draft += f",看到薪资{salary}与我的期望相符"
    return draft + ",方便的话想免费聊聊岗位详情,期待您的回复,谢谢!"


def dry(max_n=5):
    """干跑预演:对总账 yupao discovered 岗位逐个导航详情页,只读断言
    「免费聊」按钮存在 → 拟稿 → 落账(发送状态=未发送(干跑),话术列存拟稿)。

    目标筛选:stage=discovered 且话术为空。
    注:collect 在 dry_run 下落账时已把发送状态写成「未发送(干跑)」,
    所以不能用「发送状态为空」筛;话术为空才是「还没预演过」的可靠信号。
    断言失败或熔断 → 发送状态记「失败」+ 事件,继续下一个。全程不点按钮。
    单轮详情导航数走 guard.detail_sample_cap 硬上限(鱼泡默认 ≤3)。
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
        if not login_checked:
            logged, why_l = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
            print(f"→ {why_l}", file=sys.stderr)
            if not logged:
                raise SystemExit(f"✗ 登录闸门:{why_l}")
            login_checked = True
        a = bridge.evaluate(DRY_ASSERT_JS)
        if isinstance(a, str):
            a = json.loads(a)
        if not a.get("freechat"):
            store.set_job_fields(rid, {"发送状态": "失败"})
            store.add_event(rid, "干跑预演失败:「免费聊」按钮未找到(只读断言)")
            results.append({"rid": rid, "title": title, "ok": False,
                            "why": "免费聊按钮未找到", "url": a.get("url"),
                            "buttons": a.get("buttons")})
            print(json.dumps(results[-1], ensure_ascii=False))
            continue
        draft = _greeting_draft(job)
        store.set_job_fields(rid, {"发送状态": "未发送(干跑)", "话术": draft})
        store.add_event(rid, f"干跑预演:「免费聊」存在({a.get('where')}),拟稿已落话术列,未点击")
        results.append({"rid": rid, "title": title, "ok": True,
                        "freechat": a["freechat"], "where": a.get("where"),
                        "buttons": a.get("buttons"), "draft": draft})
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


# ---------- 真发「免费聊」(multi-platform-realsend;列表页锚定·同页往返,2026-09-14 用户口径) ----------
# 🔴 流程口径(用户 2026-09-14 指定,全平台统一):搜索出列表 → 看这一批卡片 →
# 匹配的定位 → 采集 → 点投递按钮 → 回列表 → 下一张。鱼泡形态 = **同页往返**:
# 关键词搜索页(/topic/{码}c0/?keywords=)卡内没有「免费聊」等直达动作
# (2026-09-14 勘测实证,卡内动作是 /zhaogong/ 分类列表页形态)→ 投递必须进
# 详情页。逐岗:列表定位卡(href 岗位 ID 匹配总账)→ link_probe 防掉 404 坑 →
# same-tab 导航详情 → 熔断 + 落地核对 → 「免费聊」断言+标记点击 → 回读 →
# mark_sent/失败 → navigate 回列表 URL → pace → 下一岗。
# ❌ 不点整卡(target=_blank 会开新标签,一律取 href 后 nav --same-tab);
#    卡内直达(分类页形态)列为未启用路径,记录在 references,不实现;
#    「拨打电话」永不自动化;「发送简历」非目标(设计决定,不做)。

SEND_MARK = "[data-send-target]"   # 真发点击唯一入口:先给按钮打标记再 real-click(白名单)

# 定位与 DRY_ASSERT_JS 同一兜底策略:🔴 鱼泡 class 日更,只信 ID 锚点+文本。
# #JobDetailBaseInfoBox(ID,稳定)内首选 .afif 容器,取不到退回整个 box;
# 在容器内按文本找「免费聊」(span/a/button/div,≤6 字,与 dry 断言同参),
# 找到的元素打 [data-send-target] 标记后交给 real_click。
MARK_BTN_JS = (
    "(()=>{"
    "const box=document.querySelector('#JobDetailBaseInfoBox');"
    "if(!box)return JSON.stringify({ok:false,reason:'no-box'});"
    "const t=e=>(e.textContent||'').replace(/\\s+/g,' ').trim();"
    "const afif=box.querySelector('.afif');"
    "const scope=afif||box;"
    "const el=[...scope.querySelectorAll('span,a,button,div')]"
    ".find(e=>{const x=t(e);return x&&x.length<=6&&x.includes('免费聊');});"
    "if(!el)return JSON.stringify({ok:false,reason:'no-btn',"
    "buttons:[...new Set([...scope.querySelectorAll('span,a,button,div')]"
    ".map(t).filter(x=>x&&x.length<=6))]});"
    "el.setAttribute('data-send-target','1');"
    "return JSON.stringify({ok:true,text:t(el),where:afif?'.afif':'box-fallback'})})()"
)
UNMARK_JS = ("(()=>{const e=document.querySelector('[data-send-target]');"
             "if(e)e.removeAttribute('data-send-target');return 'ok'})()")

# 点击后权威回读(2026-09-15 首次试水实证固化,见 references 补勘测):
# 🔴 「免费聊」点击即发平台预设招呼语(与 BOSS「立即沟通」同款行为),
# **不跳 /chat/ URL、不开新标签** —— 原 URL 判据是错的,会把已发送记成失败。
# 强判据 = 详情页按钮态迁移:「免费聊」→「继续聊」(点击落地且平台已建档)。
# 兜底判据 = URL 含 yupao.com/chat/(若某天前端改回跳转形态仍能接住)。
# 双判据都不中才记失败(宁停勿冲,不凭点击返回 ok 记账)。
READBACK_URL_MARK = "yupao.com/chat"

# 点击后按钮态回读:扫 #JobDetailBaseInfoBox 内短文本,报告「继续聊/免费聊」
# 哪个在(与 MARK_BTN_JS 同锚点口径,ID + 结构,零混淆 class 依赖)。
READBACK_BTN_JS = (
    "(()=>{"
    "const box=document.querySelector('#JobDetailBaseInfoBox');"
    "if(!box)return JSON.stringify({btn:'no-box'});"
    "const t=e=>(e.textContent||'').replace(/\\s+/g,' ').trim();"
    "const scope=(box.querySelector('.afif')||box);"
    "const texts=[...scope.querySelectorAll('span,a,button,div')]"
    ".map(t).filter(x=>x&&x.length<=6);"
    "const has=w=>texts.some(x=>x.includes(w));"
    "return JSON.stringify({btn:has('继续聊')?'继续聊':(has('免费聊')?'免费聊':'none')})"
    "})()"
)


def _btn_state_after():
    """回读按钮态,归一成 '继续聊'/'免费聊'/'none'/'?';读不到按 '?' 保守处理。"""
    try:
        raw = bridge.evaluate(READBACK_BTN_JS)
    except SystemExit:
        return "?"
    try:
        d = json.loads(raw) if isinstance(raw, str) else raw
        return (d or {}).get("btn") or "?"
    except (ValueError, AttributeError):
        return "?"


def _word_of(job):
    """岗位来源词:新字段「来源搜索词」优先;老记录回退解析匹配理由里的 kw=...。"""
    w = (job.get("来源搜索词") or "").strip()
    if w:
        return w
    m = re.search(r"kw=([^;]+)", job.get("匹配理由") or "")
    return m.group(1).strip() if m else ""


def _find_card(job):
    """列表锚定核心:在**当前列表页**按 href 岗位 ID 定位总账岗位对应的卡片。

    用 collect 现行 CARD_EXTRACT_JS(薪资叶子→closest('a') 锚,零 class)取卡,
    以 href /zhaogong/{数字ID} 匹配总账岗位的 JD链接(稳定 ID 锚,新旧 URL
    形态通吃);标题 same_job 兜底(2026-09-14 实测 h3 偶发慢渲染,不作主判据)。
    返回规范卡片 dict(**含列表页当下的新鲜 href token**,详情导航必须用它,
    不用总账里可能过期的 JD链接);找不到返回 None。
    """
    jid = yp.job_id_from_href(job.get("JD链接") or "")
    title = (job.get("岗位") or "").strip()
    cards = yp.normalize_cards(bridge.evaluate(yp.CARD_EXTRACT_JS))
    if jid:
        for c in cards:
            if c.get("job_id") == jid:
                return c
    for c in cards:   # ID 取不到(老记录 JD链接 缺失/异形)时标题兜底
        if title and yp.same_job(title, c.get("title") or ""):
            return c
    return None


def _back_to_list(list_url):
    """同页往返收尾:每岗处理完(成功/失败)导航回列表 URL 并 pace(20~40s),
    下一岗仍在列表上下文。熔断整轮停时**不调用**(宁停勿冲,不再动浏览器)。"""
    bridge.navigate(list_url, new_tab=False)
    guard.pace_sleep()


def send(max_n=1):
    """🔴 真发「免费聊」(列表页锚定·同页往返)。双闸门:send 子命令本身 +
    config.mode=real(缺一拒绝)。序列(对齐智联模板):时段闸门→mode 联锁→
    轮换词(队列与词绑定,防串词)→额度预检→登录闸门→**一次**导航搜索列表→
    持锁→逐岗(href ID 定位卡→link_probe→same-tab 导航详情→pace→熔断复检→
    落地核对→「免费聊」断言→额度复检→标记→real_click→sleep 3→回读 URL 判据
    →mark_sent/失败→navigate 回列表→pace)→释放锁→词终态判定+set_meta。
    每岗 1 次详情导航,单轮详情数走 detail_sample_cap(≤3/轮)。
    回读判据不命中一律记失败;熔断/额度尽 → 整轮停,不回列表不再动浏览器
    (宁停勿冲)。去重走总账(已发送/已不在待发集合的岗位不进队列);
    「已沟通后按钮文案变化」的跳过判据未勘测,不臆造,试水实证后补。"""
    guard.require_real_mode()
    ok, why = guard.check_hours()
    if not ok:
        raise SystemExit(f"✗ 时段闸门:{why}")
    word, rot = guard.rotation_word()          # 队列与词绑定,防串词
    left, cap = guard.send_budget()
    if left <= 0:
        raise SystemExit(f"✗ 日发送额度已用完({cap});明日再战。")
    max_n = guard.detail_sample_cap(max_n)     # 每岗 1 次详情导航,压到 ≤3/轮
    if max_n <= 0:
        raise SystemExit("✗ 详情取样上限为 0,本轮不跑")
    logged, why = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
    print(f"→ {why}", file=sys.stderr)
    if not logged:
        raise SystemExit(f"✗ 登录闸门:{why}")
    try:
        cfg = json.load(open(os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "config.json"), encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        cfg = {}
    raw_city = (cfg.get("search") or {}).get("cities") or "徐州"
    city = raw_city[0] if isinstance(raw_city, list) and raw_city else (raw_city or "徐州")

    list_url = yp.search_url(word, city)
    print(f"→ 导航列表页(一次,同页往返锚点): {list_url}", file=sys.stderr)
    bridge.navigate(list_url, new_tab=False)
    guard.pace_sleep()
    bridge.activate()    # 后台标签懒加载/CDP 事件被节流(SKILL 教训 8)
    time.sleep(1.5)
    r = guard.check_page(bridge.page_url() or "", bridge.page_text() or "")
    if r["verdict"] != "ok":
        raise SystemExit(f"✗ 列表页熔断:{r['evidence']}。{r['action']}(整轮停)")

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
    results, sent, failed = [], 0, 0
    store.browser_lock_acquire(wait_sec=30)
    try:
        for job in targets[:max_n]:
            rid, title = job.get("_rid"), job.get("岗位", "?")
            # 1. 列表页定位卡:href 岗位 ID 匹配总账 JD链接(标题 same_job 兜底)。
            #    找不到 = 不在本批列表里(列表可能已翻新一批),记事件跳过,不导航。
            card = _find_card(job)
            if card is None:
                store.add_event(rid, "真发跳过:当前列表批中未找到该岗位卡片"
                                "(href ID 与标题兜底都没匹配上,可能已翻新一批)")
                results.append({"rid": rid, "ok": False, "why": "not_in_list"})
                failed += 1
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            # 2. link_probe:导航前确认锚点还在(404 陷阱防线一,岗位可能刚下架)
            probe = bridge.evaluate(yp.link_probe_js(card["href"]))
            if not (isinstance(probe, dict) and probe.get("exists")):
                store.add_event(rid, "真发跳过:详情链接已不在列表页(岗位可能刚下架),不导航")
                results.append({"rid": rid, "ok": False, "why": "link_gone"})
                failed += 1
                print(json.dumps(results[-1], ensure_ascii=False))
                continue
            # 3. 额度预检(导航前查,不白烧详情导航预算)
            if guard.send_budget()[0] <= 0:
                store.add_event(rid, "真发跳过:日额度用完")
                results.append({"rid": rid, "ok": False, "why": "日额度用完,整轮停"})
                print(json.dumps(results[-1], ensure_ascii=False))
                break
            jid = card["job_id"]
            # 4. same-tab 导航详情:用列表页新鲜 href token(总账 JD链接 可能已过期)
            print(f"→ [{word}] {title} 导航详情 {card['url']}", file=sys.stderr)
            bridge.navigate(yp.abs_url(card["href"]), new_tab=False)
            guard.pace_sleep()   # 导航间隔 ≥20s(兼页面加载等待)
            # 5. 熔断复检(每个详情页都查)
            r = guard.check_page(bridge.page_url() or "", bridge.page_text() or "")
            if r["verdict"] != "ok":
                store.set_job_fields(rid, {"发送状态": "失败"})
                store.add_event(rid, f"真发中断:熔断 {r['evidence'][:60]} —— 整轮停")
                results.append({"rid": rid, "ok": False, "why": "熔断,整轮停"})
                print(json.dumps(results[-1], ensure_ascii=False))
                break   # 宁停勿冲:不回列表,不再做任何浏览器动作
            # 6. 落地核对(404 陷阱防线二:URL 仍含岗位 ID,没被 404 弹回首页)
            landed, why_l = yp.detail_landed(bridge.page_url() or "", jid)
            if not landed:
                store.set_job_fields(rid, {"发送状态": "失败"})
                store.add_event(rid, f"真发失败:{why_l}")
                failed += 1
                results.append({"rid": rid, "ok": False, "why": "详情落地异常"})
                print(json.dumps(results[-1], ensure_ascii=False))
                _back_to_list(list_url)
                continue
            # 7. 「免费聊」只读断言(ID 锚点 + 文本兜底,与 dry 同参)
            a = bridge.evaluate(DRY_ASSERT_JS)
            if isinstance(a, str):
                a = json.loads(a)
            if not a.get("freechat"):
                store.set_job_fields(rid, {"发送状态": "失败"})
                store.add_event(rid, "真发失败:「免费聊」按钮未找到(ID+文本兜底都没找到)")
                failed += 1
                results.append({"rid": rid, "ok": False, "why": "按钮未找到",
                                "buttons": a.get("buttons")})
                print(json.dumps(results[-1], ensure_ascii=False))
                _back_to_list(list_url)
                continue
            # 8. 额度复检(点之前,对齐智联模板)→ 标记 → 真发点击 → 权威回读
            if guard.send_budget()[0] <= 0:
                store.add_event(rid, "真发跳过:日额度用完")
                results.append({"rid": rid, "ok": False, "why": "日额度用完,整轮停"})
                print(json.dumps(results[-1], ensure_ascii=False))
                _back_to_list(list_url)
                break
            m = bridge.evaluate(MARK_BTN_JS)
            if isinstance(m, str):
                m = json.loads(m)
            if not m.get("ok"):
                store.set_job_fields(rid, {"发送状态": "失败"})
                store.add_event(rid, f"真发失败:标记按钮失败 {m.get('reason')}")
                failed += 1
                results.append({"rid": rid, "ok": False, "why": "标记按钮失败"})
                print(json.dumps(results[-1], ensure_ascii=False))
                _back_to_list(list_url)
                continue
            try:
                guard.send_count(1)
                bridge.real_click(SEND_MARK)
                time.sleep(3)
                url_after = bridge.page_url() or ""
                btn_after = _btn_state_after()
                if btn_after == "继续聊":
                    evidence = "按钮态迁移:免费聊→继续聊(点击即发平台预设语,不跳URL)"
                    store.mark_sent(rid, time.strftime("%Y-%m-%d %H:%M:%S"))
                    store.add_event(rid, f"真发成功:免费聊({evidence})")
                    sent += 1
                    results.append({"rid": rid, "ok": True, "evidence": evidence})
                elif READBACK_URL_MARK in url_after:
                    evidence = "跳转聊天页:" + url_after[:80]
                    store.mark_sent(rid, time.strftime("%Y-%m-%d %H:%M:%S"))
                    store.add_event(rid, f"真发成功:免费聊({evidence})")
                    sent += 1
                    results.append({"rid": rid, "ok": True, "evidence": evidence})
                else:
                    snap = {"url": url_after, "btn": btn_after,
                            "text_head": (bridge.page_text(limit=300) or "")}
                    store.set_job_fields(rid, {"发送状态": "失败"})
                    store.add_event(rid, "真发失败:按钮未迁移到「继续聊」且未跳 /chat/"
                                    "(双判据不中;人工到聊天页核验):"
                                    + json.dumps(snap, ensure_ascii=False)[:200])
                    failed += 1
                    results.append({"rid": rid, "ok": False,
                                    "why": "回读无强判据(按钮态+URL 双不中)",
                                    "readback": snap})
            finally:
                try:
                    bridge.evaluate(UNMARK_JS)
                except SystemExit:
                    pass
            print(json.dumps(results[-1], ensure_ascii=False))
            # 9. 回列表 + pace(下一岗仍在列表上下文,同页往返)
            _back_to_list(list_url)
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
    print(json.dumps({"ok": True, "mode": "real", "flow": "列表页锚定/同页往返/免费聊",
                      "word": word, "sent": sent, "failed": failed,
                      "edge_jobs": len(edges), "next_word": nxt,
                      "budget_left": guard.send_budget()[0]},
                     ensure_ascii=False, indent=1))


def main():
    p = argparse.ArgumentParser(
        description="鱼泡三按钮:probe 侦察 / dry 干跑预演(不点)/ send 真发免费聊")
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("probe", help="只读打印三按钮存在性与文案")
    pr.add_argument("--url", help="详情页 URL;不给则侦察当前标签页")
    d = sub.add_parser("dry", help="干跑预演:只读断言「免费聊」+ 拟稿落账(不点)")
    d.add_argument("--max", type=int, default=5, help="本轮最多预演几个岗位(受详情取样上限压顶)")
    sd = sub.add_parser("send", help="🔴 真发「免费聊」(列表页锚定·同页往返;"
                                     "双闸门:还需 config.mode=real)")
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

        probe = bridge.evaluate(PROBE_JS) or {}
        found = probe.get("buttons") or []
        missing = [b for b in EXPECTED_BUTTONS if b not in found]
        print(json.dumps({
            "ok": True, "readonly": True, "clicked": False,
            "note": "本期只侦察不点击。三按钮点击后行为均未实测;"
                    "真发「免费聊」需用户对鱼泡单独授权 + 行为实证;"
                    "「拨打电话」永不自动化。",
            "expected_order": EXPECTED_BUTTONS,
            "missing": missing,
            "login": logged, "probe": probe,
        }, ensure_ascii=False, indent=1))
    elif args.cmd == "dry":
        # dry 内部在首次详情页导航后做登录闸门,逐页做熔断
        dry(max_n=args.max)
    elif args.cmd == "send":
        send(max_n=args.max)


if __name__ == "__main__":
    main()
