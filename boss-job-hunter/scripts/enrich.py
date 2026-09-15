#!/usr/bin/env python3
"""enrich.py —— 给预筛命中的岗位补上**详情面板**里的 JD 正文与工作地址。

## 为什么需要这一步

列表卡片上只有「区域」(`.company-location`,如「徐州·鼓楼区·和信广场」),
**拿不到街道/楼栋**,也**没有 JD 正文**。完整信息都在右侧详情面板里:

    .job-detail-header .job-name     岗位名(用于核对面板切没切过去)
    .job-detail-body   p.desc        JD 正文
    .job-detail-body   .job-address-desc   工作地址

而详情面板读的是"**当前选中**"那条 —— 不点开就不对,点错了就是别人的 JD。
所以每次都要 `card-click <DOM 序号>` → 读 `detail` → 核对标题一致,三件套缺一不可。

## 🔴 点卡片为什么必须用 card_click 而不是 real_click

卡片正中心压在标题链接 `a.job-name` 上,点它是**整页跳到职位详情**——
列表页连同已加载的几百张卡一起没了。`card_click` 取 footer 空白中段
(fx=0.55 / fy=0.85),避开标题链接和 tag-list(点标签会触发"按标签筛选")。

## 用法

    python3 scripts/enrich.py --jobs /tmp/jobs.json \
        --match "AI|人工智能,产品" --exclude "兼职,实习" \
        --out /tmp/enriched.json

    # 也可以直接喂一个已经筛好的数组
    python3 scripts/enrich.py --picked /tmp/matches.json --out /tmp/enriched.json

输出 = 原卡片字段 + `jd` / `address` / `detail_title` / `detail_salary` / `verified`。

⚠️ 每条命中都要点一次卡片 = **一次额外的浏览额度**,脚本会自动 `guard.count("cards")`
   并套用 `guard.human_delay("card")` 长尾间隔。额度超了会停下来报错,不会硬冲。
⚠️ `verified:false` 表示详情面板标题和卡片标题对不上(没切过去 / 点了没反应)。
   这种记录**不要**当成采集成功——它的 JD 可能是别人的。
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boss_parse  # noqa: E402
import bridge  # noqa: E402
import filter as flt  # noqa: E402
import guard  # noqa: E402
import hunter_state as hs  # noqa: E402

VERIFY_RETRY = 2          # 面板没切过去时,重读几次
VERIFY_WAIT = (1.2, 2.2)  # 点完卡片等面板渲染


def _index_of(jobs, row):
    """找这条命中在原始卡片数组里的 DOM 序号(点击要用它)。"""
    for i, r in enumerate(jobs):
        if (r.get("company"), r.get("title")) == (row.get("company"), row.get("title")):
            return i
    return -1


def enrich(rows, jobs, limit=None, dry_log=True, force=False):
    """逐条点开卡片 → 读详情 → 核对标题。返回补全后的数组。

    `force=False`(默认)时跳过 `hunter_state.seen` 里已有的「公司|岗位」——
    ⚠️ 2026-09-11 补的缺口:旧版不读也不写 `seen`,导致跨轮/跨会话重跑会把
    同一批岗位**重复点开一遍**。点卡片 = 一次浏览额度,重复点就是白烧额度。
    跳过的记录会被标 `skipped_seen=True`,调用方写飞书前应把它滤掉。
    """
    todo, skipped = [], []
    for r in rows:
        if not force and hs.is_seen(r.get("company", ""), r.get("title", "")):
            skipped.append(dict(r, skipped_seen=True, jd="", address="",
                                verified=False,
                                error="已处理过(公司|岗位 在 seen 里)"))
            continue
        idx = _index_of(jobs, r)
        if idx < 0:
            skipped.append(dict(r, jd="", address="", verified=False,
                                error="卡片序号找不到(列表可能已经刷新)"))
            continue
        todo.append(dict(r, _idx=idx))

    if skipped:
        n_seen = sum(1 for r in skipped if r.get("skipped_seen"))
        print(f"跳过 {len(skipped)} 条(已处理过 {n_seen} 条 / 序号失效 "
              f"{len(skipped) - n_seen} 条),不消耗浏览额度;要重采加 --force",
              file=sys.stderr)
    todo.sort(key=lambda x: x["_idx"])
    if limit:
        todo = todo[:limit]

    out = []
    for n, r in enumerate(todo, 1):
        idx = r.pop("_idx")
        c = guard.count("cards")
        if c["exceeded"]:
            raise SystemExit(
                f"✗ 今日浏览额度已到 {c['count']}/{c['limit']},停止。"
                f"账号安全比多采几条重要,剩下的明天再来。")
        if dry_log:
            print(f"[{n}/{len(todo)}] 卡片#{idx} {r.get('title','')[:34]} "
                  f"(额度 {c['count']}/{c['limit']})", file=sys.stderr)
        try:
            bridge.real_click(
                js="document.querySelectorAll(%s)[%d]" % (json.dumps(bridge.CARD_SEL), idx),
                fx=0.55, fy=0.85)
        except SystemExit as e:
            out.append(dict(r, jd="", address="", verified=False, error=str(e)))
            continue

        det, verified = None, False
        for attempt in range(VERIFY_RETRY + 1):
            time.sleep(guard.human_delay("card") / 1000.0
                       if attempt == 0 else
                       guard.human_delay("nav") / 1000.0)
            det = bridge.fetch_detail()
            if det.get("ok") and boss_parse.same_job(det.get("title"), r.get("title")):
                verified = True
                break
        if not det or not det.get("ok"):
            out.append(dict(r, jd="", address="", verified=False,
                            error=(det or {}).get("reason", "读详情失败")))
            continue
        rec = dict(r)
        rec.update({
            "jd": det.get("jd", ""),
            "address": det.get("address", ""),
            "detail_title": det.get("title", ""),
            "detail_salary": det.get("salary", ""),
            "verified": verified,
        })
        if verified:
            # 只有核对通过才记账 —— 存疑记录的 JD 可能是别人的,记了会挡住重采
            hs.mark_seen(r.get("company", ""), r.get("title", ""))
        else:
            # 明确报出来,不要静默——这种记录的 JD 可能是别人的
            rec["error"] = (f"详情面板标题「{det.get('title')}」与卡片标题"
                            f"「{r.get('title')}」不一致,JD 可能张冠李戴")
            print(f"    ⚠ {rec['error']}", file=sys.stderr)
        out.append(rec)
    return out + skipped


def main():
    p = argparse.ArgumentParser(description="补采详情面板的 JD 正文与工作地址")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--jobs", help="bridge.py jobs --json 的输出(全量卡片)")
    src.add_argument("--picked", help="已筛好的数组(内部会再按 DOM 序号定位)")
    p.add_argument("--match", default="", help="命中规则,A|B,C(逗号=且,竖线=或)")
    p.add_argument("--exclude", default="", help="排除词,逗号分隔")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--force", action="store_true",
                   help="连已处理过的也重采(默认跳过 seen 里有的,省浏览额度)")
    p.add_argument("--out", help="写到文件;不给则打到 stdout")
    p.add_argument("--with-resume", action="store_true",
                   help="输出改为 {resume_text, jobs} 对象:附上 profile.json 的简历全文,"
                        "供 Agent 逐条做人岗匹配复核(写「匹配理由」)")
    args = p.parse_args()

    if args.jobs:
        jobs = json.load(open(args.jobs, encoding="utf-8"))
        groups = flt.parse_match(args.match)
        excludes = [w.strip() for w in args.exclude.split(",") if w.strip()]
        rows = [r for r in jobs
                if flt.match_title(r.get("title"), groups, excludes, r.get("salary", ""))[0]]
        rows = flt.dedup(rows)
        print(f"输入 {len(jobs)} 条 → 命中去重后 {len(rows)} 条", file=sys.stderr)
    else:
        rows = json.load(open(args.picked, encoding="utf-8"))
        jobs = rows

    # 自己把标签页选到列表页,不依赖调用方。
    # 🔴 2026-09-11:同时开着聊天页时,`find_tab "zhipin.com"` 会在两个页之间交替,
    #    有一半概率选中聊天页 —— 那样点卡片、读详情全会打到聊天页上。
    #    详见 bridge.select_known_tab 的注释。
    bridge.select_known_tab(bridge.JOBS_TAB, "职位列表页")

    out = enrich(rows, jobs, limit=args.limit or None, force=args.force)

    ok = sum(1 for r in out if r.get("verified"))
    bad = [r for r in out if not r.get("verified") and not r.get("skipped_seen")]
    skip = [r for r in out if r.get("skipped_seen")]
    print(f"\n补全 {len(out)} 条:标题核对通过 {ok} 条,存疑 {len(bad)} 条,"
          f"跳过 {len(skip)} 条", file=sys.stderr)
    if skip:
        print("ℹ 以下已在 seen 里,本次未重复点开(写飞书前请滤掉):", file=sys.stderr)
        for r in skip[:10]:
            print(f"   · {r.get('company','')} | {r.get('title','')}", file=sys.stderr)
    if bad:
        print("⚠ 存疑记录(JD 可能是别人的,别当成采集成功):", file=sys.stderr)
        for r in bad:
            print(f"   · {r.get('title','')[:30]} ← {r.get('error','')}", file=sys.stderr)

    if args.with_resume:
        import profile as prof
        rt = prof.load().get("resume_text", "")
        if not rt:
            print("⚠ --with-resume 但 profile.json 没有 resume_text"
                  "(先 setup.py init --resume-file 或 resume.py fetch)", file=sys.stderr)
        payload = json.dumps({"resume_text": rt, "jobs": out},
                             ensure_ascii=False, indent=1)
    else:
        payload = json.dumps(out, ensure_ascii=False, indent=1)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(payload)
        print(f"已写入 {args.out}", file=sys.stderr)
    else:
        print(payload)


if __name__ == "__main__":
    main()
