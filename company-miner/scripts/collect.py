#!/usr/bin/env python3
"""collect.py —— company-miner 编排 CLI(2026-09-15)

纯 HTTP 公开渠道采集(永不登录/永不驱动浏览器/永不绕反爬):
读人设偏好 → 多渠道采集「公司+岗位+城市+薪资」→ persona match-eval 匹配
→ 可选官网招聘邮箱补全 → 经 job-board CLI 落账(platform 统一记 "web")。

用法:
    python3 scripts/collect.py [--commit] [--channels a,b,c] [--limit N]
                               [--max-pages N] [--report 路径.md]

双闸门:默认 dry_run 只打印报告零写账;真落账需 config mode=live 且 --commit。
流程:guard 闸门(静默时段/轮间隔/日额度)→ 搜索词派生(config.search 覆盖
> 人设 keywords > 人设 expect.roles)→ 逐渠道串行采集 → 本轮去重(公司+岗位)
→ 逐条 match-eval(pass 进落账候选 / edge 待人工 / exclude 丢弃)→
careers_mail 邮箱补全(仅 pass)→ 报告 + (live 时)逐条 add_job 写后回读。
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard                     # noqa: E402
import httpget                   # noqa: E402
import persona_bridge            # noqa: E402
import board_store as store      # noqa: E402
from channels import CHANNELS, careers_mail   # noqa: E402

JD_MIN_CHARS = 30     # board 硬规则:职位描述非空必须 ≥30 字符,否则不带该键


# ---------- 搜索词派生 ----------

def split_csv(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def derive_words_cities(cfg):
    """搜索词/城市派生:config.search 非空用之;否则人设 keywords/expect。

    返回 (words, cities, 来源说明)。
    """
    search = cfg.get("search") or {}
    words = split_csv(search.get("words"))
    cities = split_csv(search.get("cities"))
    src_words = "config.search.words" if words else ""
    src_cities = "config.search.cities" if cities else ""
    summ = {}
    if not words:
        words = persona_bridge.keywords()
        if words:
            src_words = "人设 search_keywords.words"
    if not words or not cities:
        summ = persona_bridge.summary()
    if not words:
        words = [r for r in ((summ.get("expect") or {}).get("roles") or []) if r]
        if words:
            src_words = "人设 expect.roles"
    if not cities:
        cities = [c for c in ((summ.get("expect") or {}).get("cities") or []) if c]
        if cities:
            src_cities = "人设 expect.cities"
    return words, cities, f"词:{src_words or '(空,拒绝运行)'};城市:{src_cities or '(不过滤)'}"


# ---------- 去重 / 落账字段 ----------

def dedupe_jobs(jobs):
    """本轮内按 公司+岗位 去重(大小写不敏感,先到先得)。"""
    out, seen = [], set()
    for j in jobs:
        key = (j.get("公司", "").strip().lower(), j.get("岗位", "").strip().lower())
        if not key[0] or not key[1] or key in seen:
            continue
        seen.add(key)
        out.append(j)
    return out


def board_fields(job, word, reason):
    """job_dict → board add_job 中文键白名单子集。"""
    f = {
        "岗位": job.get("岗位", "").strip(),
        "公司": job.get("公司", "").strip(),
        "薪资": job.get("薪资", ""),
        "城市": job.get("城市", ""),
        "JD链接": job.get("JD链接", ""),
        "来源搜索词": word or job.get("渠道名", ""),
        "匹配状态": "通过",
        "匹配理由": reason,
        "发送状态": "未发送(干跑)",
    }
    jd = (job.get("职位描述") or "").strip()
    if len(jd) >= JD_MIN_CHARS:        # 短 JD 不带该键,board 对 <30 字符直接报错
        f["职位描述"] = jd
    mails = [m for m in (job.get("联系方式") or []) if m]
    if mails:                          # 备注是人工列:只在创建时写一次,永不覆盖
        f["备注"] = "联系方式: " + ", ".join(mails)
    return f


def _hit_word(job, words):
    """记 来源搜索词:命中本岗位的第一个搜索词(没命中用渠道名)。"""
    text = f"{job.get('岗位','')}\n{job.get('职位描述','')}".lower()
    for w in words:
        if w and w.lower() in text:
            return w
    return job.get("渠道名", "")


# ---------- 报告 ----------

def _cell(s):
    """表格单元格清洗:竖线换斜杠防 markdown 断列,换行压空格。"""
    return " ".join(str(s or "").replace("|", "/").split())


def build_report(cfg, mode_label, words, cities, derive_src, channel_stats,
                 counts, passes, edges, commit_rows, enrich_note):
    lines = []
    lines.append(f"# company-miner 采集报告 {time.strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("")
    lines.append(f"- 模式:**{mode_label}**;搜索词 {len(words)} 个,城市 {len(cities)} 个({derive_src})")
    lines.append(f"- 搜索词:{','.join(words) if words else '(无)'}")
    lines.append(f"- 城市偏好:{','.join(cities) if cities else '(不过滤)'}")
    lines.append(f"- 邮箱补全:{enrich_note}")
    lines.append("")
    lines.append("## 渠道结果")
    lines.append("")
    lines.append("| 渠道 | 请求页数 | 采集条数 | robots 拒绝 | 说明 |")
    lines.append("|---|---|---|---|---|")
    for name, st in channel_stats.items():
        lines.append(f"| {name} | {st.get('fetched', 0)} | {st.get('items', 0)} "
                     f"| {st.get('robots_blocked', 0)} | {st.get('reason', '') or 'ok'} |")
    lines.append("")
    total = counts["pass"] + counts["edge"] + counts["exclude"]
    lines.append(f"## 匹配统计(去重后 {total} 条)")
    lines.append("")
    lines.append(f"- pass(拟/已落账):**{counts['pass']}**;edge(待人工确认):**{counts['edge']}**;"
                 f"exclude(丢弃):**{counts['exclude']}**")
    lines.append("")
    title = "新增清单(live 落账)" if commit_rows is not None else "拟新增清单(dry_run,不落账)"
    lines.append(f"## {title}")
    lines.append("")
    if passes:
        lines.append("| 公司 | 岗位 | 城市 | 薪资 | 联系方式 | 匹配理由 |")
        lines.append("|---|---|---|---|---|---|")
        for row in passes:
            j = row["job"]
            mails = ",".join(m for m in (j.get("联系方式") or []) if m) or "-"
            co = _cell(j.get("公司", "")) + ("(总账已有)" if row.get("exists") else "")
            lines.append(f"| {co} | {_cell(j.get('岗位', ''))} | {_cell(j.get('城市', '')) or '-'} "
                         f"| {_cell(j.get('薪资', '')) or '-'} | {_cell(mails)} | {_cell(row['reason'])} |")
    else:
        lines.append("(无)")
    if commit_rows is not None:
        created = sum(1 for r in commit_rows if r.get("created"))
        existed = len(commit_rows) - created
        failed = len([r for r in commit_rows if r.get("error")])
        lines.append("")
        lines.append(f"落账结果:新增 {created},已存在跳过 {existed},失败 {failed}")
    lines.append("")
    lines.append("## 待人工确认(edge)")
    lines.append("")
    if edges:
        lines.append("| 公司 | 岗位 | 渠道 | 原因 |")
        lines.append("|---|---|---|---|")
        for row in edges:
            j = row["job"]
            lines.append(f"| {_cell(j.get('公司', ''))} | {_cell(j.get('岗位', ''))} "
                         f"| {_cell(j.get('渠道名', ''))} | {_cell(row['reason'])} |")
    else:
        lines.append("(无)")
    lines.append("")
    return "\n".join(lines)


# ---------- 主流程 ----------

def main():
    ap = argparse.ArgumentParser(description="company-miner 目标公司雷达采集")
    ap.add_argument("--commit", action="store_true", help="真落账(需 config mode=live,双闸门)")
    ap.add_argument("--channels", default="", help="逗号分隔渠道子集,如 tencent,weekly")
    ap.add_argument("--limit", type=int, default=0, help="每渠道最多条数(0=用 config)")
    ap.add_argument("--max-pages", type=int, default=0, help="每渠道最多页数(0=用 config)")
    ap.add_argument("--report", default="", help="报告落盘路径(.md)")
    args = ap.parse_args()

    cfg = httpget.load_config()
    mode = (cfg.get("mode") or "dry_run").strip()
    if args.commit and mode != "live":
        raise SystemExit("✗ 拒绝落账:--commit 需 config.json mode=live(当前 "
                         f"{mode!r})。双闸门:mode=live 且 --commit 才写总账。")

    ok, why = guard.check_all(commit=args.commit)
    if not ok:
        raise SystemExit(f"✗ 闸门拦截:{why}")
    guard.round_mark()

    words, cities, derive_src = derive_words_cities(cfg)
    print(f"搜索词派生 → {derive_src}")
    print(f"  词   : {words}")
    print(f"  城市 : {cities}")
    if not words:
        raise SystemExit("✗ 无可用搜索词:config.search.words 与人设关键词/期望岗位均为空。\n"
                         "  先在 config.json 填 search.words,或完成人设关键词确认。")

    # 渠道选择:--channels 覆盖 config.channels 开关
    wanted = split_csv(args.channels)
    names = []
    if wanted:
        bad = [c for c in wanted if c not in CHANNELS]
        if bad:
            raise SystemExit(f"✗ 未知渠道 {bad};候选: {sorted(CHANNELS)}(careers_mail "
                             "是邮箱补全步骤,由 contact 流程自动执行,不单选)")
        names = wanted
    else:
        flags = cfg.get("channels") or {}
        names = [n for n in CHANNELS if flags.get(n, True)]

    limits = cfg.get("limits") or {}
    per_channel_limit = args.limit or int(limits.get("max_items_per_channel") or 30)
    if args.max_pages:               # CLI 覆盖分页上限(拷贝改,不动原 dict)
        cfg = dict(cfg)
        cfg["limits"] = dict(limits, max_pages_per_channel=args.max_pages)
        limits = cfg["limits"]

    http = httpget.Fetcher(limits, cfg.get("allowed_hosts"))
    channel_stats, all_jobs = {}, []
    for name in names:
        mod = CHANNELS[name]
        print(f"[{name}] 采集中…")
        jobs = mod.fetch(cfg, http, words, cities, per_channel_limit)
        channel_stats[name] = dict(mod.STATUS)
        all_jobs.extend(jobs)
        print(f"[{name}] {len(jobs)} 条({mod.STATUS.get('reason') or 'ok'})")

    jobs = dedupe_jobs(all_jobs)

    # 逐条人设匹配
    passes, edges = [], []
    counts = {"pass": 0, "edge": 0, "exclude": 0}
    for j in jobs:
        verdict, reason = persona_bridge.match_eval(
            j.get("岗位", ""), j.get("薪资", ""), j.get("职位描述", ""), j.get("公司", ""))
        counts[verdict] = counts.get(verdict, 0) + 1
        row = {"job": j, "verdict": verdict, "reason": reason}
        if verdict == "pass":
            passes.append(row)
        elif verdict == "edge":
            edges.append(row)

    # 邮箱补全(仅 pass 候选;contact.careers_mail 开关)
    enrich_note = "关闭(config channels.careers_mail=false)"
    if (cfg.get("channels") or {}).get("careers_mail", True) and passes:
        print(f"[careers_mail] 对 {len(passes)} 条 pass 候选补全邮箱…")
        _n, enrich_note = careers_mail.enrich(cfg, http, passes)
        channel_stats["careers_mail"] = dict(careers_mail.STATUS)

    # 落账(dry_run 零写账;live 且 --commit 才写)
    commit_rows = None
    if args.commit:
        commit_rows = []
        budget = guard.daily_left()
        for row in passes:
            if budget <= 0:
                row["error"] = "日额度用尽,本轮剩余 pass 未落账"
                commit_rows.append(row)
                continue
            fields = board_fields(row["job"], _hit_word(row["job"], words), row["reason"])
            try:
                rid, created = store.add_job(fields)
                guard.daily_add(1)
                budget -= 1
                commit_rows.append({**row, "rid": rid, "created": created})
            except SystemExit as e:
                commit_rows.append({**row, "error": str(e)})
    else:
        # 干跑只读总账做「已存在」标记(board 查重键=platform+公司+岗位)
        for row in passes:
            row["exists"] = False
        if passes:
            try:
                existing = {(j.get("公司", ""), j.get("岗位", "")) for j in store.list_jobs()}
                for row in passes:
                    row["exists"] = (row["job"].get("公司", ""),
                                     row["job"].get("岗位", "")) in existing
            except SystemExit:
                pass                    # 总账暂不可读:不标已存在,不影响干跑报告

    mode_label = f"{mode} + --commit(落账)" if args.commit else f"{mode}(零写账)"
    report = build_report(cfg, mode_label, words, cities, derive_src, channel_stats,
                          counts, passes, edges, commit_rows, enrich_note)
    print()
    print(report)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"\n✓ 报告已落盘 {args.report}")
    print(f"\n网络统计:请求 {http.stats['requests']} 次,"
          f"robots 拒绝 {http.stats['robots_blocked']} 次,"
          f"网络错误 {http.stats['net_errors']} 次")
    return 0


if __name__ == "__main__":
    sys.exit(main())
