#!/usr/bin/env python3
"""guard.py —— 智联风控闸门:登录判据 / 熔断词 / 节奏闸门(2026-09-14)

事实依据:references/zhilian-survey-2026-09-13.md。
- 已登录主判据 = 右上角用户名 span.c-login__top__name(勘测实测);
  i.zhaopin.com 系页面头部「欢迎回来 <姓名>」作辅助判据。
- 熔断词 = 勘测期全程检查的清单:URL 侧 safe. / verify / intercept,
  文本侧 安全验证 / 滑块 / 拖动。命中任一 → 立即停止并报告(宁停勿冲)。
- 智联风控画像基本未实测(6 次导航零风控不代表没有),节奏一律从严:
  动作间隔 ≥20s 随机化、quiet hours 0:00~7:00 禁跑、单轮详情取样 ≤3。
  数值唯一真源 = config.json 的 limits 段,改大前先读 SKILL.md「硬闸门」。
"""

import argparse
import json
import os
import random
import sys
import time
from datetime import datetime

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(SKILL_DIR, "config.json")

# ---------- 登录判据(勘测实证) ----------

LOGIN_SELECTOR = "span.c-login__top__name"   # 主判据:右上角用户名
LOGIN_CHECK_JS = (
    "(()=>{const el=document.querySelector('%s');"
    "const txt=(el&&el.textContent||'').trim();"
    "const welcome=(document.body.textContent||'').includes('欢迎回来');"
    "return JSON.stringify({loggedIn:!!(txt||welcome),userName:txt,"
    "welcome:welcome,url:location.href})})()" % LOGIN_SELECTOR
)

# ---------- 熔断词(勘测期检查清单,一字不改) ----------

CIRCUIT_URL = ["safe.", "verify", "intercept"]
CIRCUIT_TEXT = ["安全验证", "滑块", "拖动"]


def _load_cfg_limits():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f).get("limits") or {}
    except (OSError, json.JSONDecodeError, ValueError):
        return {}


_CFG_LIMITS = _load_cfg_limits()

LIMITS = {
    # 动作间隔(秒):导航/滚动屏/点卡片之间,随机化在这个区间取
    "interval_min": int(_CFG_LIMITS.get("action_interval_sec_min") or 20),
    "interval_max": int(_CFG_LIMITS.get("action_interval_sec_max") or 40),
    # 单轮详情取样上限(点卡片读 JD 的次数,点击是写屏幕动作,从严)
    "detail_samples": int(_CFG_LIMITS.get("detail_samples_per_round") or 3),
    # 单轮滚动屏数上限(一屏 20 卡)
    "scroll_screens": int(_CFG_LIMITS.get("scroll_screens_per_round") or 10),
}

# quiet hours:这个点跑 = 自报机器人
QUIET_HOURS = (int(_CFG_LIMITS.get("quiet_hours_start") or 0),
               int(_CFG_LIMITS.get("quiet_hours_end") or 7))


# ---------- 判定 ----------

def check_hours(now=None):
    """返回 (是否允许启动, 原因)。quiet hours 默认 0:00~7:00 禁跑。

    🔴 覆盖开关 ZL_HOURS_OVERRIDE=1:只有用户当场明确说「不要定时,直接执行」
    才允许设置;自动化任务、无人值守场景一律禁止。
    """
    h = (now or datetime.now()).hour
    lo, hi = QUIET_HOURS
    if lo <= h < hi:
        if os.environ.get("ZL_HOURS_OVERRIDE") == "1":
            return True, f"user_override:{lo}:00~{hi}:00 时段被用户明确指令覆盖"
        return False, f"{lo}:00~{hi}:00 不运行,正常人在睡觉"
    return True, "ok"


def check_page(url="", text=""):
    """熔断检查:URL/文本命中熔断词任一 → circuit。返回 dict:verdict = ok | circuit。"""
    url = url or ""
    text = text or ""
    for m in CIRCUIT_URL:
        if m in url:
            return {"verdict": "circuit", "evidence": f"URL 命中熔断词「{m}」: {url}",
                    "action": "立即停止一切浏览器动作,截图留证,报告用户,人工完成验证后再继续"}
    for m in CIRCUIT_TEXT:
        if m in text:
            return {"verdict": "circuit", "evidence": f"页面文本命中熔断词「{m}」",
                    "action": "立即停止一切浏览器动作,截图留证,报告用户,人工完成验证后再继续"}
    return {"verdict": "ok", "evidence": "", "action": "可以继续"}


def check_login(state):
    """登录判定。state = bridge.evaluate(LOGIN_CHECK_JS) 的返回。

    读不到页面(导航失败/标签丢了)保守判未登录 —— 宁可误停,不在掉线状态硬跑。
    """
    if not state or not isinstance(state, dict):
        return False, "读不到页面状态,保守按未登录处理"
    if state.get("loggedIn"):
        who = state.get("userName") or "(i.zhaopin.com 欢迎语)"
        return True, f"已登录:{who}"
    return False, (f"未找到登录标记({LOGIN_SELECTOR} 不存在且无「欢迎回来」)。"
                   "停下等用户人工登录,不自动登录、不绕验证码。"
                   "注意:智联登录页 URL 未勘测(推测 passport.zhaopin.com 系),"
                   "登录流程请人工完成。")


def pace_interval(rng=None):
    """取一个动作间隔(秒),[interval_min, interval_max] 均匀随机。

    为什么 ≥20s:智联风控画像未实测,勘测纪律就是 20~40s,这是已被验证安全的水位;
    随机化防定时器指纹。
    """
    rng = rng or random
    lo, hi = LIMITS["interval_min"], LIMITS["interval_max"]
    return round(rng.uniform(lo, hi), 1)


def pace_sleep(rng=None):
    """睡一个节奏间隔,返回实际睡的秒数(记账用)。"""
    sec = pace_interval(rng)
    time.sleep(sec)
    return sec


def detail_sample_cap(requested):
    """单轮详情取样数压到上限以内。硬闸门,请求 0/负数也压到 0。"""
    return max(0, min(int(requested), LIMITS["detail_samples"]))


# ---------- 真发联锁 + 多关键词轮换 + 日发送额度(multi-platform-realsend,2026-09-14) ----------

def require_real_mode():
    """真发双闸门之一(另一道是 CLI --send):config.mode 必须 = real。
    🔴 先于一切浏览器动作执行;mode=dry_run(默认)时一律拒绝。
    切 real 的唯一前提 = 用户对智联单独明确说「可以真发」,由 Agent 改 config
    并追加 进度记录.md;改回 dry_run 随时可整体停发。"""
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            mode = (json.load(f).get("mode") or "dry_run").strip()
    except (OSError, json.JSONDecodeError):
        mode = "dry_run"
    if mode != "real":
        raise SystemExit(
            "✗ 拒绝真发:config.json mode=%r(默认 dry_run)。\n"
            "  真发需用户对智联单独明确说「可以真发」,由 Agent 把 mode 改为 real\n"
            "  (切换动作记入 进度记录.md);改回 dry_run 随时可整体停发。" % mode)
    return True


def _persona_keywords():
    """人设档案搜索关键词(各平台共享唯一真源,默认词表);取不到返回 []。"""
    import subprocess
    cfg = {}
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, json.JSONDecodeError):
        pass
    script = os.path.normpath(os.path.join(
        SKILL_DIR, (cfg.get("persona") or {}).get("path") or "../job-persona",
        "scripts", "persona.py"))
    try:
        p = subprocess.run([sys.executable, script, "keywords"],
                           capture_output=True, text=True, timeout=15)
        return [w for w in (json.loads(p.stdout).get("words") or []) if w]
    except Exception:
        return []


def resolve_words(cfg_words=None):
    """词表解析:config.search.words 手动覆盖 > 人设关键词(默认)。
    支持逗号分隔字符串或列表;返回 (有序去重词表, 来源)。"""
    raw = cfg_words
    if raw is None:
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                raw = (json.load(f).get("search") or {}).get("words")
        except (OSError, json.JSONDecodeError):
            raw = None
    if isinstance(raw, str):
        raw = [w.strip() for w in raw.split(",") if w.strip()]
    words = [w for w in (raw or []) if w]
    source = "config" if words else "persona"
    if not words:
        words = _persona_keywords()
    out, seen = [], set()
    for w in words:
        if w not in seen:
            seen.add(w)
            out.append(w)
    return out, source


def _meta():
    import store as _store   # 延迟导入:guard CLI 独立跑时不碰 board
    return _store.get_meta() or {}


def _rot_log(msg):
    """轮换事件日志(切词/终态落 event,spec multi-platform-realsend;存 meta 最近20条)。"""
    import store as _store
    m = _meta()
    ev = m.get("rot_events") or []
    ev.append({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "x": msg})
    _store.set_meta({"rot_events": ev[-20:]})


def rotation_word(force_next=False):
    """当前轮换词(词1投完自动切词2)。返回 (word, state)。无词 → SystemExit 拒跑。
    state 存 board meta 的 rotation 键:{queue,cur,done,no_new_streak};
    done=已终态词;no_new_streak=当前词连续几轮采集 0 新卡(≥2 即终态切词)。"""
    words, source = resolve_words()
    if not words:
        raise SystemExit("✗ 无可用搜索关键词:config search.words 与人设 search_keywords 均为空。\n"
                         "  先做人设关键词分析(job-persona 的 keywords 流程),或手填 config。")
    import store as _store
    st = _meta().get("rotation") or {}
    if st.get("queue") != words:   # 词表变更:以新表为准,done 只保留仍在表内的词
        st["done"] = [w for w in (st.get("done") or []) if w in words]
        st["no_new_streak"] = 0
    queue, done = words, (st.get("done") or [])
    cur = int(st.get("cur") or 0)
    if force_next:
        cur += 1
        st["no_new_streak"] = 0
    cur = max(0, min(cur, len(queue) - 1))
    for i in range(cur, len(queue)):   # 从 cur 起找第一个未终态的词
        if queue[i] not in done:
            cur = i
            break
    else:
        cur = len(queue) - 1           # 全部投完:停在最后一词,采集判无新卡自然空转
    st.update({"queue": queue, "cur": cur, "source": source})
    _store.set_meta({"rotation": st})
    return queue[cur], st


def rotation_mark_done(word):
    """词终态:显式标记投完(全部到达终态/额度尽),下一轮自动切下一词。"""
    import store as _store
    st = _meta().get("rotation") or {}
    done = st.get("done") or []
    if word and word not in done:
        done.append(word)
    st["done"] = done
    st["no_new_streak"] = 0
    _rot_log(f"关键词轮换:{word} 终态(显式标记,下一词自动接管)")
    _store.set_meta({"rotation": st})
    return st


def rotation_note_collect(word, created_n):
    """采集回执:连续 2 轮 0 新卡 → 该词终态;有新卡清零。返回更新后的 state。"""
    import store as _store
    st = _meta().get("rotation") or {}
    if created_n > 0:
        st["no_new_streak"] = 0
    else:
        st["no_new_streak"] = int(st.get("no_new_streak") or 0) + 1
        if st["no_new_streak"] >= 2 and word:
            done = st.get("done") or []
            if word not in done:
                done.append(word)
            st["done"] = done
            st["no_new_streak"] = 0
            _rot_log(f"关键词轮换:{word} 终态(连续2轮0新卡)")
    _store.set_meta({"rotation": st})
    return st


def send_budget():
    """日发送额度(真发专用):返回 (剩余, 上限)。计数存 board meta send_daily。
    上限唯一真源 config limits.daily_greeting,缺省 10(安全默认,勿随意改大)。"""
    cap = int(_load_cfg_limits().get("daily_greeting") or 10)
    c = _meta().get("send_daily") or {}
    today = time.strftime("%Y-%m-%d")
    used = int(c.get("n") or 0) if c.get("date") == today else 0
    return cap - used, cap


def send_count(n=1):
    """发送计数(n 可为负:点击失败/误计数回退)。跨天自动清零。"""
    import store as _store
    today = time.strftime("%Y-%m-%d")
    c = _meta().get("send_daily") or {}
    if c.get("date") != today:
        c = {"date": today, "n": 0}
    c["n"] = int(c.get("n") or 0) + int(n)
    _store.set_meta({"send_daily": c})
    return c["n"]


# ---------- CLI ----------

def main():
    p = argparse.ArgumentParser(description="zhilian-job-hunter 风控闸门")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("gate", help="启动前总闸门:quiet hours")

    c = sub.add_parser("check-page", help="熔断检查(URL/文本命中熔断词即停)")
    c.add_argument("--url", default="")
    c.add_argument("--text-file", help="页面文本文件;不给则只按 URL 判")
    c.add_argument("--text", default="")

    sub.add_parser("check-login-js", help="打印登录判据 JS(喂 bridge.py eval)")
    sub.add_parser("pace", help="取一个动作间隔(秒)")
    sub.add_parser("config", help="打印全部闸门参数,便于审查")

    args = p.parse_args()

    if args.cmd == "gate":
        ok, reason = check_hours()
        print(json.dumps({"ok": ok, "reason": reason,
                          "quiet_hours": list(QUIET_HOURS)}, ensure_ascii=False))
    elif args.cmd == "check-page":
        text = args.text
        if args.text_file:
            with open(args.text_file, encoding="utf-8") as f:
                text = f.read()
        print(json.dumps(check_page(args.url, text), ensure_ascii=False))
    elif args.cmd == "check-login-js":
        print(LOGIN_CHECK_JS)
    elif args.cmd == "pace":
        print(pace_interval())
    elif args.cmd == "config":
        print(json.dumps({
            "limits": LIMITS, "quiet_hours": list(QUIET_HOURS),
            "login_selector": LOGIN_SELECTOR,
            "circuit_url": CIRCUIT_URL, "circuit_text": CIRCUIT_TEXT,
        }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
