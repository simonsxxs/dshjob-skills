#!/usr/bin/env python3
"""岗位筛选 —— 把「判命中」从 agent 的临场判断固化成可复现的规则。

为什么需要它:
    SKILL.md 第 3 步原来只写「判命中:详情文本里是否含 --match 词」,
    但"含哪些词、是且还是或"没有定义 —— 换个会话跑同一批数据会得到不同结果,
    也就无法验证筛选准不准。这个脚本把规则写死成参数。

用法:
    python3 scripts/filter.py --jobs /tmp/jobs.json \
        --match "AI|人工智能|大模型|智能体,产品经理|产品运营|产品助理" \
        --exclude "兼职,实习,数据标注,训练师"

--match 语法:
    ,  分隔"组",组之间是 **且**(每组都要命中)
    |  分隔组内的"同义词",组内是 **或**(命中任一即可)
    例:"AI|大模型,产品经理" = (含 AI 或 大模型) 且 (含 产品经理)

--exclude: 命中任一即剔除(标题层面)。时薪/日薪岗(元/时、元/天)**无条件剔除**,
    因为这类岗位标题里常常不写"兼职",但计薪方式本身就说明是非全职。

⚠️ 匹配**不分大小写**。BOSS 标题里「AI」「ai」「Ai」三种写法同时存在,
   只按大写匹配会静默漏掉约三成目标岗位(2026-09-11 实测)。

⚠️ 默认只匹配**标题**。标题匹配是廉价预筛,不是终判。
   完整流程要再对预筛出来的岗位读 JD 详情做二次确认(见 SKILL.md 第 3 步)。
   这里之所以不做详情匹配:150 条逐条点详情 = 150 次额外浏览额度,
   而标题预筛通常已能砍掉 80%+ 的噪声。
"""

import argparse
import json
import sys

# 时薪/日薪一律视为非全职。这些岗位标题里往往不写"兼职",
# 但「20-30元/时」这种计薪方式本身就说明不是全职岗(实测踩到过)。
EXCLUDE_SALARY_UNITS = ["元/时", "元/天", "元/周"]


def parse_match(spec):
    """'A|B,C' → [['A','B'], ['C']] —— 外层且,内层或。"""
    groups = []
    for raw in (spec or "").split(","):
        alts = [w.strip() for w in raw.split("|") if w.strip()]
        if alts:
            groups.append(alts)
    return groups


def norm(s):
    """大小写归一。

    ⚠️ 2026-09-11 实测 bug:BOSS 标题里 AI 的大小写不统一 ——
    「AI产品经理」「ai产品经理」「Ai产品运营」三种写法同时存在。
    只按大写匹配会**静默漏掉约 3 成**目标岗位。
    """
    return (s or "").lower()


def match_title(title, groups, excludes, salary=""):
    """返回 (是否命中, 命中的证据词列表)。"""
    t, s = norm(title), norm(salary)
    hits = []
    for alts in groups:
        got = next((w for w in alts if norm(w) in t), None)
        if not got:
            return False, []
        hits.append(got)
    for w in excludes:
        if norm(w) in t:
            return False, []
    for w in EXCLUDE_SALARY_UNITS:
        if norm(w) in s:
            return False, []
    return True, hits


def dedup(rows):
    """同一「公司+岗位」只留第一条(列表可能因滚动重复渲染)。"""
    seen, out = set(), []
    for r in rows:
        k = (r.get("company", ""), r.get("title", ""))
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out


def main():
    p = argparse.ArgumentParser(description="按标题规则筛选岗位卡片")
    p.add_argument("--jobs", required=True, help="bridge.py jobs --json 的输出文件")
    p.add_argument("--match", default="", help="命中规则,A|B,C (逗号=且, 竖线=或)")
    p.add_argument("--exclude", default="", help="排除词,逗号分隔,命中任一即剔除")
    p.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON")
    args = p.parse_args()

    rows = json.load(open(args.jobs, encoding="utf-8"))
    groups = parse_match(args.match)
    excludes = [w.strip() for w in args.exclude.split(",") if w.strip()]

    kept = []
    for r in rows:
        ok, hits = match_title(r.get("title"), groups, excludes, r.get("salary", ""))
        if ok:
            r = dict(r)
            r["match_hits"] = hits
            kept.append(r)

    before_dedup = len(kept)
    kept = dedup(kept)

    if args.as_json:
        json.dump(kept, sys.stdout, ensure_ascii=False, indent=1)
        return

    print(f"输入 {len(rows)} 条 → 命中 {before_dedup} 条 → 去重后 {len(kept)} 条")
    print("规则:" + (" 且 ".join("/".join(g) for g in groups) or "(未设,全通过)"))
    if excludes:
        print("排除:" + ",".join(excludes))
    print()
    for i, r in enumerate(kept, 1):
        print("%3d  %-38s %-12s %-22s [%s]" % (
            i, r["title"][:36], r.get("salary", "")[:11],
            r.get("company", "")[:20], "+".join(r["match_hits"])))
    print()
    print(f"共 {len(kept)} 条")


if __name__ == "__main__":
    main()
