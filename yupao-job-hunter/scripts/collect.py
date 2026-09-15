#!/usr/bin/env python3
"""collect.py —— 鱼泡搜索采集(2026-09-14,yupao-hunter-v1)

链路(全部为勘测实证结构,见 references/yupao-survey-2026-09-13.md):
  搜索 URL /topic/{城市码}c0/?keywords=<编码>(城市码表在 yp_parse.CITY_CODES)
  → nav --same-tab(单标签复用)→ 熔断检查 + 登录闸门
  → 零 class 卡片提取(yp_parse.CARD_EXTRACT_JS:薪资叶子节点向上找 <a>)
  → 详情取样:nav 前先 eval 探链接存在性(404 陷阱防线:404 页 1~3s 自动
    跳首页,白烧导航预算),再 nav --same-tab 详情页读 JD
    (核对:URL 含岗位 ID + 页面文本含卡片标题,防张冠李戴)
  → store 入总账(platform=yupao,stage=discovered;查重 platform+公司+岗位)

dry_run 也入账(与其他平台一致):采集不是发送,dry_run 只约束「发消息」,
本期本来也没有任何发送能力。

🔴 红线:全程零点击。卡片 target=_blank(勘测实证),点卡必开新标签,
所以取 href 后 nav --same-tab;绝不点「发送简历」「免费聊」「拨打电话」。
写屏幕阶段(详情页导航)持有 ~/.job-board/browser.lock。

用法:
  collect.py --kw 猎头顾问 [--city 徐州] [--details 2]
  collect.py [--city 徐州]        # 不给 --kw 走多关键词轮换(config 覆盖 > 人设
                                  # keywords;词1投完自动切词2,采集 0 新卡×2 轮切词)
"""

import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge  # noqa: E402
import guard  # noqa: E402
import store  # noqa: E402
import yp_parse as yp  # noqa: E402


def _cfg():
    try:
        with open(bridge.CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _persona_script():
    cfg = _cfg()
    return os.path.normpath(os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        (cfg.get("persona") or {}).get("path") or "../job-persona",
        "scripts", "persona.py"))


_MATCH_VMAP = {"pass": "通过", "edge": "边缘", "exclude": "排除"}


def _meval(card):
    """人设 match-eval 判定(match-rules:人设定规则、平台只执行)。
    调用失败按边缘(安全默认,不乱投)。"""
    try:
        p = subprocess.run([sys.executable, _persona_script(), "match-eval"],
                           input=json.dumps({"title": card.get("title", ""),
                                             "salary": card.get("salary", ""),
                                             "jd": card.get("jd", "") or "",
                                             "company": card.get("company", "")},
                                            ensure_ascii=False),
                           capture_output=True, text=True, timeout=15)
        return json.loads(p.stdout)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        return {"verdict": "edge", "reason": "match-eval 调用失败(按边缘)"}


def fail(msg, shot_path=None):
    if shot_path:
        try:
            bridge.call("screenshot", {"format": "jpeg", "quality": 70, "path": shot_path})
        except SystemExit:
            pass
    raise SystemExit(f"✗ {msg}" + (f"(截图 {shot_path})" if shot_path else ""))


def circuit_check(where):
    """每次写屏幕阶段前后必跑:URL/文本命中熔断词 → 截图留证,立即停止。"""
    url = bridge.page_url() or ""
    text = bridge.page_text() or ""
    r = guard.check_page(url, text)
    if r["verdict"] != "ok":
        fail(f"熔断@{where}:{r['evidence']}。{r['action']}",
             shot_path=f"/tmp/yupao-circuit-{int(time.time())}.jpg")
    return url


def main():
    p = argparse.ArgumentParser(description="鱼泡搜索采集(零 class 结构解析)")
    p.add_argument("--kw", help="搜索关键词;不给则走多关键词轮换(config 覆盖 > 人设)")
    p.add_argument("--city", default="徐州", help="城市名(必须在 yp_parse.CITY_CODES)")
    p.add_argument("--details", type=int, default=2,
                   help="详情取样数(硬顶见 config limits.detail_samples_per_round=3)")
    p.add_argument("--no-nav", action="store_true",
                   help="不导航,直接用当前标签页(已在搜索结果页时用)")
    p.add_argument("--relabel", action="store_true",
                   help="不碰浏览器:对本平台已有记录重跑匹配判定,补「匹配状态」")
    args = p.parse_args()

    if args.relabel:
        n = {"通过": 0, "边缘": 0, "排除": 0}
        for j in store.list_jobs():
            base = (j.get("匹配理由") or "").split(";匹配:")[0]
            me = _meval({"title": j.get("岗位", ""), "salary": j.get("薪资", ""),
                         "jd": j.get("职位描述", "") or "", "company": j.get("公司", "")})
            st = _MATCH_VMAP.get(me["verdict"], "边缘")
            store.set_job_fields(j["_rid"],
                                 {"匹配状态": st, "匹配理由": base + f";匹配:{me['reason']}"})
            n[st] += 1
        print(json.dumps({"ok": True, "relabel": n}, ensure_ascii=False, indent=1))
        return

    cfg = _cfg()
    if args.kw:
        kw, kw_source = args.kw, "arg"
    else:
        # 多关键词轮换(multi-platform-realsend):config 覆盖 > 人设 keywords;
        # 词1投完自动切词2;无可用关键词直接拒跑。
        kw, rot = guard.rotation_word()
        kw_source = rot.get("source") or "persona"
    mode = cfg.get("mode", "dry_run")

    # 1. 节奏闸门:quiet hours
    ok, why = guard.check_hours()
    if not ok:
        raise SystemExit(f"✗ 时段闸门:{why}")

    # 2. 导航(单标签复用)
    if not args.no_nav:
        url = yp.search_url(kw, args.city)
        print(f"→ 导航 {url}", file=sys.stderr)
        bridge.navigate(url, new_tab=False)
        bridge.activate()    # 激活标签,后台标签事件会被节流
        guard.pace_sleep()   # 导航后 ≥20s,勘测纪律水位
    else:
        url = bridge.page_url() or ""

    # 3. 熔断 + 登录闸门(写屏幕阶段前)
    circuit_check("导航后")
    logged, why = guard.check_login(bridge.evaluate(guard.LOGIN_CHECK_JS))
    if not logged:
        fail(f"登录闸门:{why}")
    print(f"→ {why}", file=sys.stderr)

    detail_n = guard.detail_sample_cap(args.details)

    # 4. 写屏幕阶段:持锁(详情页导航)
    store.browser_lock_acquire(wait_sec=0)
    sampled = 0
    try:
        # 5. 零 class 卡片提取(不滚动:鱼泡列表固定 23 卡,无翻页/无限滚动)
        raw_dom = bridge.evaluate(yp.CARD_EXTRACT_JS)
        cards = yp.normalize_cards(raw_dom)
        cap = guard.LIMITS["cards_per_round"]
        if len(cards) > cap:
            print(f"⚠ 卡片 {len(cards)} 张超过单轮上限 {cap},截断入账", file=sys.stderr)
            cards = cards[:cap]
        if not cards:
            # 🔴 2026-09-15 实测:空态判定必须用可见文本(visible_text/innerText)。
            # page_text 是 textContent+截6000字,隐藏筛选面板/工种目录占满额度,
            # 可见的空态文案被截掉 → 真空态误报「非空态」停轮(AI产品经理词踩坑)。
            text = bridge.visible_text() or ""
            if yp.EMPTY_RESULT_MARK in text:
                print(f"→ 0 结果(「{yp.EMPTY_RESULT_MARK}」,正常空态;"
                      "鱼泡是蓝领站,换个词再试)", file=sys.stderr)
            elif yp.promo_only(bridge.evaluate(yp.PROMO_ONLY_JS)):
                # 🔴 2026-09-15 实测:「产品运营」词整页只有一张「品牌推荐官」
                # 推广卡(DIV 结构无锚点,不可导航不采集)——良性空态不停轮。
                print("→ 0 可投卡:仅推广位(无 /zhaogong/ 锚点,不可导航不采集)",
                      file=sys.stderr)
            else:
                fail("列表 0 张卡且非空态文案:先怀疑选错标签页/被风控/前端又改版"
                     "(截图 /tmp/yupao-collect-0cards.jpg)",
                     shot_path="/tmp/yupao-collect-0cards.jpg")

        # 6. 详情取样:nav 前探链接(404 陷阱防线一)→ nav --same-tab →
        #    落地核对(防线二:URL 含岗位 ID,防被弹回首页)→ 标题核对(防张冠李戴)
        # 🔴 尝试次数封顶:每张卡最多试 1 次,匹配与否都推进(智联 2026-09-14
        #    教训:不匹配不计次会把整个列表点一遍,烧导航预算还刷风控画像)。
        list_url = bridge.page_url() or ""
        for i, card in enumerate(cards):
            if sampled >= detail_n:
                break
            jid = card.get("job_id")
            if not jid:
                continue
            probe = bridge.evaluate(yp.link_probe_js(card["href"]))
            if not (probe and probe.get("exists")):
                print(f"⚠ 详情[{i}] 链接已不在列表页(岗位可能刚下架),跳过不导航",
                      file=sys.stderr)
                card["detail_verified"] = False
                continue
            bridge.navigate(card["url"], new_tab=False)
            guard.pace_sleep()   # 导航间隔 ≥20s
            circuit_check(f"详情页[{i}]")
            cur = bridge.page_url() or ""
            landed, why2 = yp.detail_landed(cur, jid)
            if not landed:
                print(f"⚠ 详情[{i}] {why2}", file=sys.stderr)
                card["detail_verified"] = False
            else:
                text = bridge.evaluate(yp.DETAIL_TEXT_JS) or ""
                if yp.same_job(card["title"], text):
                    card["jd"] = text
                    card["detail_verified"] = True
                    sampled += 1
                    print(f"→ 详情[{i}] {card['title'][:20]} 核对一致(URL+标题),"
                          f"JD {len(text)} 字", file=sys.stderr)
                else:
                    card["detail_verified"] = False
                    print(f"⚠ 详情[{i}] 张冠李戴保护:标题不符,本条不取 JD", file=sys.stderr)
            # 回列表页(下一张取样/收尾都在列表上下文)
            if list_url:
                bridge.navigate(list_url, new_tab=False)
                guard.pace_sleep()

        circuit_check("采集结束")
    finally:
        store.browser_lock_release()

    # 7. 入总账(查重 platform+公司+岗位,board 自动重渲染看板)
    status = "未发送(干跑)" if mode == "dry_run" else "待发送"
    created = deduped = 0
    rids = []
    for card in cards:
        if not card.get("title"):
            continue
        sal_note = {"monthly": "月结", "daily": "日结"}.get(card.get("salary_period"), "")
        # 鱼泡同公司常发多个同名岗(不同区/不同招聘方),查重键 platform+公司+岗位
        # 会塌陷(2026-09-14 实测:锐仕方达 3 张同名卡只剩 1 条)——岗位带区名区分;
        # 同区同名同公司的重复发帖仍会被合并(SKILL.md 已知限制)。
        district = card.get("district", "")
        dist_city = district.split("·")[1] if district.count("·") >= 1 else ""
        title_key = f"{card['title']}·{dist_city}" if dist_city else card["title"]
        me = _meval(card)
        fields = {
            "岗位": title_key,
            "公司": card.get("company", ""),
            "薪资": card.get("salary", ""),
            "城市": args.city,
            "地址": card.get("district", ""),
            "匹配状态": _MATCH_VMAP.get(me["verdict"], "边缘"),
            "匹配理由": f"kw={kw};{sal_note}".rstrip(";")
                        + f";匹配:{me['reason']}",
            "来源搜索词": kw,
            "JD链接": card.get("url", ""),
            "职位描述": card.get("jd", "") if card.get("detail_verified") else "",
            "发送状态": status,
        }
        rid, is_new = store.add_job(fields)
        rids.append(rid)
        created, deduped = created + is_new, deduped + (not is_new)

    # 8. 采集回执喂轮换(连续 2 轮 0 新卡 → 该词终态,下轮切词)+ 运行仪表推看板
    rot = guard.rotation_note_collect(kw, created)
    store.set_meta({
        "last_run": time.strftime("%Y-%m-%d %H:%M:%S"), "mode": mode, "kw": kw,
        "kw_source": kw_source, "city": args.city, "source": "dom-structure(零class)",
        "cards": len(cards), "created": created, "deduped": deduped,
        "details_sampled": sampled, "rotation_done": rot.get("done", []),
    })

    print(json.dumps({
        "ok": True, "mode": mode, "kw": kw, "kw_source": kw_source,
        "city": args.city,
        "cards": len(cards), "created": created, "deduped": deduped,
        "details_sampled": sampled, "rids": rids[:5],
        "rotation_done": rot.get("done", []),
    }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
