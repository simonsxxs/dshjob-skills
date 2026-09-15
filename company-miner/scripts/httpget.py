#!/usr/bin/env python3
"""httpget.py —— company-miner 统一抓取器(2026-09-15)

纯 HTTP 公开渠道采集的唯一网络出口。纪律先于一切抓取:
- 域名白名单:只访问 config.allowed_hosts 后缀匹配的 host;careers_mail 场景
  可经 allow_host() 临时登记"来源内容中出现过的公司域名",登记前不访问;
- robots.txt 合规:urllib.robotparser 按 host 缓存解析;404/410 → 视为全允许,
  401/403 → 全拒绝,网络失败 → 保守拒绝(宁停勿冲);目标 URL 不被允许即拒请求;
- 每 host 请求间隔 ≥ per_host_min_interval_sec(不足就 sleep 等待,不打擦边球);
- 重定向逐步校验目标域名,绝不跟随到白名单外域名;
- UA 诚实标识机器人身份,不伪装浏览器、不绕任何人机验证;
- timeout / 重试退避按 config limits(重试 ≤2,只重试网络错误与 5xx);
- 编码按响应头 charset,无头时 utf-8 → gbk 逐级 fallback;
- 测试环境环境变量 CM_OFFLINE=1 关闭一切网络(所有请求直接失败,不出网)。
"""

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

UA = "Mozilla/5.0 (compatible; personal-job-research/1.0)"

DEFAULT_LIMITS = {
    "per_host_min_interval_sec": 5,
    "fetch_timeout_sec": 20,
    "fetch_retries": 2,
}

MAX_BODY_BYTES = 2 * 1024 * 1024   # 单响应最多读 2MB,防异常大响应拖垮进程


class RedirectBlocked(urllib.error.URLError):
    """重定向目标在白名单外 —— 不重试,直接失败。"""


class _RedirectGuard(urllib.request.HTTPRedirectHandler):
    """重定向护栏:每一跳都校验目标 host 在白名单内(含临时登记域名)。"""

    def __init__(self, fetcher):
        self._fetcher = fetcher

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        host = (urllib.parse.urlsplit(newurl).hostname or "").lower()
        if not self._fetcher.host_allowed(host):
            raise RedirectBlocked(f"重定向到白名单外域名 {host},已中止")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def load_config(path=None):
    """读 scripts 上一级 config.json;缺失/损坏返回 {}(模块各自用默认值)。"""
    path = path or os.path.join(SKILL_DIR, "config.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def merge_limits(limits):
    """limits 缺项用默认值补齐(spec 契约:实际文件可能缺项)。"""
    out = dict(DEFAULT_LIMITS)
    for k, v in (limits or {}).items():
        if k in out:
            try:
                out[k] = type(out[k])(v)
            except (TypeError, ValueError):
                pass
    return out


class Fetcher:
    """带白名单/robots/限速的 GET 抓取器。get(url) 返回 dict:

    {"ok": bool, "status": int, "text": str, "url": 最终URL, "reason": 失败原因}
    """

    def __init__(self, limits=None, allowed_hosts=None):
        lm = merge_limits(limits)
        self.min_interval = max(0.0, float(lm["per_host_min_interval_sec"]))
        self.timeout = max(3, int(lm["fetch_timeout_sec"]))
        self.retries = max(0, min(2, int(lm["fetch_retries"])))   # 硬顶 2 次
        self.allowed_hosts = [str(h).lower() for h in (allowed_hosts or [])]
        self.temp_hosts = set()          # careers_mail 临时登记的公司域名
        self.offline = os.environ.get("CM_OFFLINE") == "1"
        self.stats = {"requests": 0, "robots_blocked": 0, "net_errors": 0}
        self._last_req = {}              # host → 上次请求时间戳
        self._robots = {}                # host → {"ok":bool,"parser":..,"reason":..}
        self._opener = urllib.request.build_opener(_RedirectGuard(self))

    # ---------- 白名单 ----------

    def host_allowed(self, host):
        """域名后缀白名单:host == 允许项,或 host 以 .允许项 结尾(子域放行)。"""
        host = (host or "").lower().strip(".")
        if not host:
            return False
        pool = self.allowed_hosts + list(self.temp_hosts)
        return any(host == h or host.endswith("." + h) for h in pool if h)

    def allow_host(self, domain):
        """careers_mail 专用:临时登记来源内容中出现过的公司域名(本轮有效)。"""
        domain = (domain or "").lower().strip(".")
        if domain:
            self.temp_hosts.add(domain)

    # ---------- 限速 ----------

    def _pace(self, host):
        """同 host 连续请求强制间隔 ≥ min_interval(不足就 sleep)。"""
        last = self._last_req.get(host, 0.0)
        wait = self.min_interval - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)
        self._last_req[host] = time.monotonic()

    # ---------- robots ----------

    def robots_verdict(self, url, scheme_hint=None):
        """目标 URL 是否被 robots.txt 允许。返回 (ok, 原因)。

        robots.txt 的抓取也走限速/重试(对那个 host 同样是请求);
        404/410 → 全允许,401/403 → 全拒绝,网络失败 → 保守拒绝。
        """
        u = urllib.parse.urlsplit(url)
        host = (u.hostname or "").lower()
        if not host:
            return False, "URL 无 host"
        if host in self._robots:
            r = self._robots[host]
            if not r["ok"]:
                return False, r["reason"]
            if r["parser"] is None:
                return True, ""
            allowed = r["parser"].can_fetch(UA, url)
            return (allowed, "" if allowed else
                    f"robots.txt 不允许抓取 {u.path}{('?' + u.query) if u.query else ''}")
        scheme = scheme_hint or ("https" if u.scheme in ("", "https") else u.scheme)
        robots_url = f"{scheme}://{host}/robots.txt"
        status, data, _fin, err, _hdrs = self._raw_get(robots_url)
        entry = {"ok": True, "parser": None, "reason": ""}
        if status in (404, 410):
            pass                                  # 标准:robots 不存在 → 全允许
        elif status in (401, 403):
            entry = {"ok": False, "parser": None, "reason": f"robots.txt HTTP {status},按全拒绝"}
        elif status == 0:
            entry = {"ok": False, "parser": None, "reason": f"robots.txt 抓取失败({err}),保守拒绝"}
        elif 200 <= status < 300:
            rp = urllib.robotparser.RobotFileParser()
            try:
                rp.parse(self._decode(data, None).splitlines())
            except Exception as e:
                entry = {"ok": False, "parser": None, "reason": f"robots.txt 解析失败:{e}"}
                self._robots[host] = entry
                return False, entry["reason"]
            entry = {"ok": True, "parser": rp, "reason": ""}
        else:
            entry = {"ok": True, "parser": None, "reason": ""}   # 其余 4xx → 全允许
        self._robots[host] = entry
        return self.robots_verdict(url)

    # ---------- 抓取 ----------

    def _raw_get(self, url):
        """裸 GET(限速/重试/重定向护栏)。
        返回 (status, bytes, 最终URL, 错误说明, headers|None)。"""
        u = urllib.parse.urlsplit(url)
        if u.scheme not in ("http", "https"):
            return 0, b"", url, f"非 http(s) scheme: {u.scheme}", None
        if self.offline:                # robots 抓取也走这里:测试环境不出网
            return 0, b"", url, "offline(CM_OFFLINE=1,测试环境不出网)", None
        host = (u.hostname or "").lower()
        attempts = self.retries + 1
        for i in range(attempts):
            self._pace(host)
            self.stats["requests"] += 1
            req = urllib.request.Request(
                url, headers={"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"})
            try:
                with self._opener.open(req, timeout=self.timeout) as r:
                    return r.status, r.read(MAX_BODY_BYTES), r.geturl(), "", r.headers
            except RedirectBlocked as e:
                self.stats["net_errors"] += 1
                return 0, b"", url, str(e), None
            except urllib.error.HTTPError as e:
                body = b""
                try:
                    body = e.read(MAX_BODY_BYTES)
                except Exception:
                    pass
                if i < attempts - 1 and e.code >= 500:
                    time.sleep(2 * (i + 1))       # 退避 2s/4s
                    continue
                return e.code, body, url, f"HTTP {e.code}", e.headers
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                if i < attempts - 1:
                    time.sleep(2 * (i + 1))
                    continue
                self.stats["net_errors"] += 1
                return 0, b"", url, f"{type(e).__name__}: {e}", None
        return 0, b"", url, "unreachable", None

    @staticmethod
    def _decode(data, headers):
        """编码:响应头 charset → utf-8 → gbk → utf-8(replace)。"""
        charset = None
        try:
            charset = headers.get_content_charset()
        except Exception:
            pass
        for enc in [charset, "utf-8", "gbk"]:
            if not enc:
                continue
            try:
                return data.decode(enc)
            except (UnicodeDecodeError, LookupError):
                continue
        return data.decode("utf-8", errors="replace")

    def get(self, url):
        """总入口:offline → 白名单 → robots → 抓取+重试 → 解码。"""
        if self.offline:
            return {"ok": False, "status": 0, "text": "", "url": url,
                    "reason": "offline(CM_OFFLINE=1,测试环境不出网)"}
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
        if not self.host_allowed(host):
            return {"ok": False, "status": 0, "text": "", "url": url,
                    "reason": f"host {host} 不在 allowed_hosts 白名单"}
        ok, why = self.robots_verdict(url)
        if not ok:
            self.stats["robots_blocked"] += 1
            return {"ok": False, "status": 0, "text": "", "url": url, "reason": why}
        status, data, final_url, err, headers = self._raw_get(url)
        if status == 0:
            return {"ok": False, "status": 0, "text": "", "url": url,
                    "reason": f"抓取失败:{err}"}
        text = self._decode(data, headers)
        return {"ok": 200 <= status < 300, "status": status, "text": text,
                "url": final_url, "reason": "" if 200 <= status < 300 else f"HTTP {status}"}


def looks_like_captcha(text):
    """识别人机验证墙(EdgeOne/安全验证页)。渠道用它给诚实原因,绝不绕过。"""
    t = (text or "")[:4000].lower()
    return ("security verification" in t or "captcha" in t
            or ("验证" in t and ("滑块" in t or "复选框" in t or "robot" in t)))


def main():
    """CLI 快捷自检:python3 httpget.py <url>(受白名单/robots/限速约束)。"""
    if len(sys.argv) < 2:
        print("用法: httpget.py <url>")
        return
    cfg = load_config()
    http = Fetcher(cfg.get("limits"), cfg.get("allowed_hosts"))
    r = http.get(sys.argv[1])
    print(json.dumps({k: (v[:200] if k == "text" else v) for k, v in r.items()},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
