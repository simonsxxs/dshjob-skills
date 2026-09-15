#!/usr/bin/env python3
"""bridge.py —— 浏览器桥接封装(51JOB 版,2026-09-15 双后端)

双后端(openspec: mcp-chrome-backend,路线 B'):
  kimi(默认)      → kimi-webbridge daemon 127.0.0.1:10086(原路径,零改动)
  mcp-chrome      → fork 扩展 + npm mcp-chrome-bridge,HTTP 127.0.0.1:12306/mcp
                    (全部调用带 own tabId,串页风险从协议层消除;
                     真实点击走 fork 的 chrome_cdp_send,isTrusted=true)
config webbridge.backend 切换;环境变量 DSHJOB_WB_BACKEND / DSHJOB_WB_MCP_URL
可临时覆盖(建设期验证用)。

结构对标 boss-job-hunter / zhilian-job-hunter 的 bridge.py,只保留通用命令,
51JOB 专属解析全部在 wj_parse.py,本文件不做平台解析。

用 Python 而不是 shell 包一层:JS 代码片段和中文在 shell 里会被引号/编码搞坏。
所有请求都走 JSON body,不拼命令行参数。

session 从 config.json 的 webbridge.session 读(默认 job51-job-hunter);
环境变量 WJ_WB_SESSION 可临时覆盖(建设期验证用 job51-survey 复用勘测登录态)。

用法示例:
    bridge.py status
    bridge.py tabs
    bridge.py nav "https://we.51job.com/pc/search?keyword=AI&searchType=2" --same-tab
    bridge.py url / text / eval "document.title"
    bridge.py snap --find "立即申请"
    bridge.py real-click "[data-send-target]"   # 🔴 白名单:只许真发入口标记(见 real_click 注释)
    bridge.py click-css "selector"          # 合成点击(isTrusted=false)
    bridge.py type-text "input" --text "..."
    bridge.py clear-input --selector "input"
    bridge.py scroll-load --target 30
    bridge.py shot --path /tmp/wj.jpg
"""

import argparse
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(SKILL_DIR, "config.json")

DEFAULT_PORT = 10086
CARD_SEL = ".joblist-item"   # 51JOB 列表卡片(勘测实证,.joblist 直接子元素)


def _load_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


_CFG = _load_config()
SESSION = os.environ.get("WJ_WB_SESSION") or (_CFG.get("webbridge") or {}).get(
    "session") or "job51-job-hunter"

# ---- 双后端开关(mcp-chrome-backend) ----
# backend 取值:kimi(默认,daemon 不可达时允许兜底切 mcp-chrome)/
# mcp-chrome(强制 MCP)/ kimi-only(kimi,禁兜底)。非法值启动即停。
_WEBBRIDGE_CFG = _CFG.get("webbridge") or {}
_BACKEND = (os.environ.get("DSHJOB_WB_BACKEND") or _WEBBRIDGE_CFG.get("backend")
            or "kimi").strip()
_MCP_URL = (os.environ.get("DSHJOB_WB_MCP_URL") or _WEBBRIDGE_CFG.get("mcp_url")
            or "http://127.0.0.1:12306/mcp").rstrip("/")
if _BACKEND not in ("kimi", "mcp-chrome", "kimi-only"):
    raise SystemExit(
        f"✗ config webbridge.backend 非法:{_BACKEND!r}(合法:kimi | mcp-chrome | kimi-only)")


# ---------- 连接 ----------

def daemon_url():
    """优先读 daemon 自己写的 addr 文件,端口可能不是默认值。"""
    addr_file = os.path.expanduser("~/.kimi-webbridge/daemon.addr")
    try:
        with open(addr_file, encoding="utf-8") as f:
            raw = f.read().strip()
    except OSError:
        raw = ""
    if raw.startswith("http"):
        return raw.rstrip("/")
    if raw:
        host, _, port = raw.rpartition(":")
        if host and port.isdigit():
            return f"http://{host}:{port}"
    return f"http://127.0.0.1:{DEFAULT_PORT}"


# ---- 防串页闸门(2026-09-15 用户指令:自动化不抢屏 + 绝不动用户自己的标签) ----
# 共享浏览器做自动化的两个硬风险:① 会话"当前标签"会跟着用户点击走,用户切到
# 自己的页面后,我们的导航/evaluate/CDP 点击会打在用户页面上(实测:用户切到
# 工作站页面后,登录判据读错页、navigate 可能顶掉用户页面);② 无校验的
# same-tab 导航会劫持用户当前标签。闸门:所有读写/点击前确认当前标签属于
# 本平台域名(allowed_hosts,config 唯一真源),不是就 find_tab 拉回自家
# 会话标签;拉不回 → 整轮停(宁停勿冲,防误点用户页面)。
_ALLOWED_HOSTS = tuple((_CFG.get("allowed_hosts") or [])
                       if isinstance(_CFG, dict) else ())


def _tab_ok():
    """当前会话标签是否自家平台域名(裸 call 探 location.href,不走 evaluate 防递归)。"""
    if not _ALLOWED_HOSTS:
        return True   # 未配置 allowed_hosts 的旧配置:不拦(保守兼容)
    if _BACKEND == "mcp-chrome":
        # MCP 后端:own_tab_id 即"会话当前页"(协议级定位,不跟用户焦点走)。
        # 探不到 = 标签被关/服务端断,按不在自家页处理 → ensure_own_tab 找回。
        # 探针走 chrome_cdp_send(与 evaluate 主路一致):kimi 扩展占着某标签
        # 的 debugger 时 chrome_javascript 会撞 busy 且其 scripting 降级不可靠
        # (2026-09-15 PoC 实测);CDP 直发要么成功要么响亮失败,失败落入
        # ensure_own_tab 找回流程,最终宁停勿冲。
        if _MCP_OWN_TAB_ID is None:
            return False
        try:
            d = _mcp_tool("chrome_cdp_send",
                          {"tabId": _MCP_OWN_TAB_ID, "method": "Runtime.evaluate",
                           "params": {"expression": "location.href",
                                      "returnByValue": True}})
            inner = ((d or {}).get("result") or {}).get("result") or {}
            u = inner.get("value") or ""
            return any(h in str(u) for h in _ALLOWED_HOSTS)
        except SystemExit:
            return False
    try:
        d = call("evaluate", {"code": "location.href"})
        u = (d.get("value") if isinstance(d, dict) else d) or ""
        return any(h in str(u) for h in _ALLOWED_HOSTS)
    except SystemExit:
        return False   # 探不到(如当前是 chrome:// 页,扩展无法访问)按不在自家页
                       # 处理 → 触发 find_tab 拉回;拉不回整轮停(宁停勿冲)


def ensure_own_tab():
    """读写/点击前置闸:标签被用户切走时拉回自家会话标签,失败整轮停。"""
    if _tab_ok():
        return
    for h in _ALLOWED_HOSTS:
        try:
            call("find_tab", {"url": h})
        except SystemExit:
            pass
        if _tab_ok():
            return
    # find_tab 救不动(如当前是 chrome:// 页,扩展无法访问):开新标签到平台
    # 首页兜底 —— 会话得到一个干净的自家标签,当前页(用户的)绝不动。
    for h in _ALLOWED_HOSTS:
        try:
            call("navigate", {"url": f"https://{h}/", "newTab": True})
        except SystemExit:
            pass
        if _tab_ok():
            return
    raise SystemExit(
        "✗ 会话标签被切到非本平台页面且拉回失败 —— 整轮停(防串页/防误点用户标签;"
        "用户此刻正在用浏览器的话,等这轮跑完或再开一轮;"
        "若当前是 chrome:// 设置等系统页,扩展无法执行,切到任意普通网页后再跑)")


def call(action, args=None, timeout=120):
    if _BACKEND == "mcp-chrome":
        return _mcp_call(action, args or {}, timeout)
    body = json.dumps({"action": action, "args": args or {}, "session": SESSION}).encode("utf-8")
    req = urllib.request.Request(
        daemon_url() + "/command", data=body,
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            env = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as e:
        # 路线 B' 兜底(仅 backend=kimi):只有**连接被拒**(daemon 没起来=它什么
        # 都做,零双写风险)才切;读超时可能"已执行未应答",重发有双写窗口,
        # 不切(验收毛病F)。kimi 业务报错(ok:false)同样不切。
        if _mcp_fallback_ok() and _is_conn_down(e) and _mcp_probe():
            print(f"⚠ kimi-webbridge({daemon_url()})不可达({e});自动切 mcp-chrome 后端继续",
                  file=sys.stderr)
            _switch_backend_mcp()
            return _mcp_call(action, args or {}, timeout)
        raise SystemExit(
            f"✗ 连不上 webbridge daemon ({daemon_url()}):{e}\n"
            f"  先跑一次 ~/.kimi-webbridge/bin/kimi-webbridge start(已在跑的话它是空操作)")
    if not env.get("ok"):
        err = env.get("error") or {}
        raise SystemExit(f"✗ webbridge 报错 [{err.get('code')}] {err.get('message')}")
    return env.get("data")


# ---------- MCP 后端(mcp-chrome fork,2026-09-15 mcp-chrome-backend) ----------
#
# 链路:fork 扩展(chrome_cdp_send 在内)⇄ Native Messaging 宿主(npm 原版
# mcp-chrome-bridge)⇄ HTTP 12306/mcp(JSON-RPC,MCP Streamable HTTP)。
# 与 kimi 后端的关键差异:**没有"会话当前标签"概念** —— 每个工具调用都带
# tabId,本模块用 _MCP_OWN_TAB_ID 记住自己开的标签页,用户的标签页从协议层
# 就摸不到(串页事故的根因消除)。

_MCP_SESSION_FILE = os.path.expanduser("~/.dshjob-mcp-session")   # 长寿命共享会话

_MCP = None                 # 懒建 _McpClient(_switch_backend_mcp / 首次使用)
_MCP_OWN_TAB_ID = None      # 本会话自有标签页 tabId(None=还没有)
_MCP_OWN_CREATED = False    # 自有页是否本进程新建(chrome_navigate 同 URL 会
                            # "收养"既有标签——可能是用户开的,收养页绝不关闭)
_MCP_AGENT_WINDOW_ID = None  # 自动化专用后台窗口(不抢焦点)。🔴 2026-09-15 PoC
                             # 实证:「窗口内未激活」的标签整段丢弃 CDP 输入(连
                             # mousedown 都不进页面);kimi 能后台点击正是因为其
                             # 标签"窗口内激活、窗口不聚焦"。专用窗口内的标签
                             # 用 chrome_switch_tab 激活(不带 windowId,不聚焦)。


class _McpClient:
    """MCP Streamable HTTP 客户端(纯标准库)。会话懒握手,失效重握手一次。"""

    def __init__(self, url):
        self.url, self.session_id, self._id = url, None, 0

    def _post(self, body, timeout):
        """POST 一个 JSON-RPC 消息;SSE 响应取首个 data: 行。异常原样上抛。"""
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        req = urllib.request.Request(
            self.url, data=json.dumps(body).encode("utf-8"),
            headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            sid = resp.headers.get("Mcp-Session-Id")
            if sid:
                self.session_id = sid
            ctype = resp.headers.get("Content-Type") or ""
            raw = resp.read().decode("utf-8", "replace")
        if not raw:
            return None                      # 204/202(通知类)无体
        if "text/event-stream" in ctype:
            for line in raw.splitlines():
                if line.startswith("data:"):
                    t = line[5:].strip()
                    if t:
                        try:
                            return json.loads(t)
                        except json.JSONDecodeError:
                            continue
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    def _ensure(self, timeout=30):
        if self.session_id:
            return
        # 🔴 会话跨进程复用(上游服务端 bug 的根治性绕开):其 Server 是单例,
        # 绑定 transport 后 DELETE 也不解绑(实测 500 Already connected)→
        # 本机所有进程共用一个长寿命会话,持久化在 ~/.dshjob-mcp-session;
        # 进程只读取复用,不新建(除非没有)也永不关闭。
        try:
            with open(_MCP_SESSION_FILE, encoding="utf-8") as f:
                sid = f.read().strip()
            if sid:
                self.session_id = sid
                return
        except OSError:
            pass
        self._id += 1
        try:
            r = self._post({"jsonrpc": "2.0", "id": self._id, "method": "initialize",
                            "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                                       "clientInfo": {"name": "dshjob-bridge",
                                                      "version": "1.0"}}}, timeout)
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")
            except Exception:
                pass
            # 服务端 Server 是单例:上一个会话没正常关闭就把新 initialize 全卡 500
            # (PoC 实测踩中)→ 复位宿主(扩展自动重连拉起新进程)后重试一次
            if "Already connected to a transport" in body and _mcp_reset_host():
                return self._ensure(timeout)
            raise SystemExit(f"✗ MCP initialize HTTP {e.code}:{body[:200]}")
        if not isinstance(r, dict) or r.get("error") or not r.get("result"):
            raise SystemExit("✗ MCP initialize 失败:"
                             + json.dumps(r, ensure_ascii=False)[:300])
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, timeout)
        try:
            with open(_MCP_SESSION_FILE, "w", encoding="utf-8") as f:
                f.write(self.session_id or "")
        except OSError:
            pass

    def close(self):
        """本地释放会话引用。🔴 故意不发 DELETE:上游单例收到 DELETE 并不解绑
        (实测),会话长存给下一个进程复用才是正解;此处仅清引用。"""
        self.session_id = None

    def call_tool(self, name, args, timeout=120, _retry=True):
        self._ensure()
        self._id += 1
        body = {"jsonrpc": "2.0", "id": self._id, "method": "tools/call",
                "params": {"name": name, "arguments": args or {}}}
        try:
            r = self._post(body, timeout)
        except urllib.error.HTTPError as e:
            # 会话失效(服务端重启/宿主断开重拉):作废持久会话(防旧 id 死循环),
            # 重握手一次再试,仍败才停
            if e.code in (400, 404) and _retry:
                self.session_id = None
                _mcp_forget_session()
                return self.call_tool(name, args, timeout, _retry=False)
            raise SystemExit(f"✗ MCP HTTP {e.code}({name})")
        if not isinstance(r, dict):
            raise SystemExit(f"✗ MCP {name} 响应异常:{str(r)[:300]}")
        if r.get("error"):
            raise SystemExit(f"✗ MCP {name} 报错:"
                             + json.dumps(r["error"], ensure_ascii=False)[:400])
        res = r.get("result") or {}
        if res.get("isError"):
            t = ((res.get("content") or [{}])[0].get("text") or "")
            raise SystemExit(f"✗ MCP {name} 执行失败:{str(t)[:400]}")
        text = ((res.get("content") or [{}])[0].get("text") or "")
        try:
            return json.loads(text)
        except (json.JSONDecodeError, TypeError):
            return text


def _is_conn_down(e):
    """URLError 是否"连接被拒/不可达"类(daemon 没起来);读超时不属于(验收毛病F)。"""
    r = getattr(e, "reason", None)
    return isinstance(r, ConnectionRefusedError) or "refused" in str(r or e).lower()


_MCP_HOST_RESET_DONE = False


def _mcp_reset_host(timeout=75):
    """服务端单例卡死时复位:杀掉 12306 宿主进程,扩展自动重连拉起新进程。
    每进程至多一次(防复位循环);复位失败返回 False 由调用方停。"""
    global _MCP_HOST_RESET_DONE
    if _MCP_HOST_RESET_DONE:
        return False
    _MCP_HOST_RESET_DONE = True
    print("⚠ mcp-chrome 服务端会话卡死(单例被旧会话占用),复位宿主进程并等扩展重连…",
          file=sys.stderr)
    _mcp_forget_session()   # 新宿主上旧会话必然不存在,先作废防死循环
    import subprocess
    try:
        out = subprocess.run(["lsof", "-nP", "-t", "-iTCP:12306", "-sTCP:LISTEN"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
        pid = out.splitlines()[0] if out else ""
        if pid:
            os.kill(int(pid), 15)
    except Exception:
        pass
    import socket
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(2)
        try:
            s = socket.create_connection(("127.0.0.1", 12306), timeout=1)
            s.close()
            return True
        except OSError:
            continue
    return False


def _mcp_forget_session():
    """作废持久会话文件(会话确已失效时;防下个进程继续读旧 id)。"""
    try:
        os.remove(_MCP_SESSION_FILE)
    except OSError:
        pass


def _mcp_probe(timeout=3):
    """兜底前探针:MCP 服务端是否活着且扩展已连(只读)。
    走共享长寿命会话(必要时顺手创建并持久化),绝不新建一次性会话——
    单例服务端经不起多余 initialize(DELETE 不解绑,2026-09-15 实测)。"""
    try:
        d = _mcp_client().call_tool("get_windows_and_tabs", {}, timeout)
        return isinstance(d, dict) and "windows" in d
    except (Exception, SystemExit):   # SystemExit 也要捕:call_tool 业务失败会抛它
        return False


def _mcp_fallback_ok():
    return _BACKEND == "kimi"   # kimi-only(显式禁兜底)/ mcp-chrome(已在用)不切


def _switch_backend_mcp():
    global _BACKEND, _MCP
    _BACKEND = "mcp-chrome"
    _MCP = _McpClient(_MCP_URL)


def _mcp_client():
    global _MCP
    if _MCP is None:
        _MCP = _McpClient(_MCP_URL)
    return _MCP


def _mcp_close_on_exit():
    """atexit:进程退出前干净关 MCP 会话(不关会把服务端单例卡死)。"""
    if _MCP is not None:
        try:
            _MCP.close()
        except Exception:
            pass


import atexit  # noqa: E402
atexit.register(_mcp_close_on_exit)


def _mcp_tool(name, args, timeout=120):
    """调一个 chrome_* 工具;连接失败给出链路排查提示(宁停勿冲)。"""
    try:
        return _mcp_client().call_tool(name, args, timeout)
    except urllib.error.URLError as e:
        raise SystemExit(
            f"✗ 连不上 mcp-chrome 服务端 ({_MCP_URL}):{e}\n"
            "  链路是 Chrome 扩展(fork,加载已解压)弹窗点连接 → 宿主自动起 HTTP 12306。\n"
            "  排查:①扩展是否已加载且弹窗已连接;②mcp-chrome-bridge register 是否跑过;\n"
            "  ③curl -s -o /dev/null -w '%{http_code}' -X POST 127.0.0.1:12306/mcp 应非 000")


def _mcp_list_tabs_flat():
    d = _mcp_tool("get_windows_and_tabs", {})
    out = []
    for w in (d or {}).get("windows") or []:
        for t in w.get("tabs") or []:
            out.append(t)
    return out


def _mcp_tab_windows():
    """tabId → windowId 映射(tab 项不带 windowId,窗口级才有)。"""
    d = _mcp_tool("get_windows_and_tabs", {})
    out = {}
    for w in (d or {}).get("windows") or []:
        wid = w.get("windowId")
        for t in w.get("tabs") or []:
            if t.get("tabId") is not None:
                out[t["tabId"]] = wid
    return out


def _mcp_agent_window_alive():
    return _MCP_AGENT_WINDOW_ID is not None and \
        _MCP_AGENT_WINDOW_ID in set(_mcp_tab_windows().values())


def _mcp_activate_own_tab(tid):
    """在所属窗口内激活自有标签(不聚焦窗口)——只对专用窗口内的标签做,
    用户的窗口一个都不碰。不激活 = CDP 输入被整段丢弃(PoC 实证)。"""
    if _MCP_AGENT_WINDOW_ID is None:
        return
    if _mcp_tab_windows().get(tid) == _MCP_AGENT_WINDOW_ID:
        _mcp_tool("chrome_switch_tab", {"tabId": tid})   # 不带 windowId=不聚焦


def _mcp_require_own():
    if _MCP_OWN_TAB_ID is None:
        ensure_own_tab()   # 找回/新开自家标签;失败整轮停(宁停勿冲)


def _mcp_call(action, args, timeout=120):
    """kimi-webbridge 动作 → mcp-chrome 工具映射(全部读写带 own tabId)。"""
    global _MCP_OWN_TAB_ID, _MCP_OWN_CREATED, _MCP_AGENT_WINDOW_ID
    if action == "navigate":
        url = args.get("url") or ""
        if args.get("newTab"):
            # 不抢屏铁律 × 输入落页的解(PoC 实证):标签必须在**专用后台窗口**
            # 内保持激活态——「窗口内未激活」的标签会整段丢弃 CDP 输入。
            # background:true 全程不抢焦点;首标签随窗口创建即激活,后续标签
            # 建完在专用窗口内 switch 激活(不聚焦窗口、不碰用户窗口)。
            if _mcp_agent_window_alive():
                d = _mcp_tool("chrome_navigate",
                              {"url": url, "newTab": True, "background": True,
                               "windowId": _MCP_AGENT_WINDOW_ID}, timeout)
                tid = d.get("tabId") if isinstance(d, dict) else None
                if not tid:
                    raise SystemExit("✗ chrome_navigate 未返回 tabId:"
                                     + json.dumps(d, ensure_ascii=False)[:200])
                msg = str(d.get("message") or "")
                if ("new tab" in msg) or ("new window" in msg):
                    _mcp_activate_own_tab(tid)   # 新建的才需要窗口内激活
            else:
                d = _mcp_tool("chrome_navigate",
                              {"url": url, "newWindow": True, "background": True},
                              timeout)
                tabs = (d.get("tabs") or []) if isinstance(d, dict) else []
                tid = (tabs[0].get("tabId") if tabs else None) or \
                    (d.get("tabId") if isinstance(d, dict) else None)
                if not tid:
                    raise SystemExit("✗ chrome_navigate(newWindow) 未返回 tabId:"
                                     + json.dumps(d, ensure_ascii=False)[:200])
                if isinstance(d, dict) and d.get("windowId"):
                    _MCP_AGENT_WINDOW_ID = d["windowId"]
                msg = str(d.get("message") or "")
            _MCP_OWN_TAB_ID = tid
            # 同 URL 已开时上游会"收养"既有标签(message=Activated existing tab)
            # ——那可能是用户开的:记为收养,close_tab 不关它(验收毛病B)
            _MCP_OWN_CREATED = ("new tab" in msg) or ("new window" in msg)
            return {"ok": True, "tabId": tid, "url": d.get("url") or url,
                    "created": _MCP_OWN_CREATED}
        # same-tab:在自有标签内导航(tabId + background:true),用户的标签摸不到
        _mcp_require_own()
        _mcp_tool("chrome_navigate",
                  {"url": url, "tabId": _MCP_OWN_TAB_ID, "background": True}, timeout)
        return {"ok": True, "tabId": _MCP_OWN_TAB_ID, "url": url}
    if action == "evaluate":
        _mcp_require_own()
        # 直发 CDP Runtime.evaluate,不走 chrome_javascript:后者过扩展侧
        # sanitizeAndLimitOutput,>10000 字符的字符串被截断(boss 300 卡列表必炸,
        # 验收毛病A)且可能脱敏改写;kimi 的 value 语义本就是裸值,CDP 直发才对齐。
        r = _mcp_tool("chrome_cdp_send",
                      {"tabId": _MCP_OWN_TAB_ID, "method": "Runtime.evaluate",
                       "params": {"expression": args.get("code") or "",
                                  "returnByValue": True, "awaitPromise": True}},
                      timeout)
        inner = (r or {}).get("result") or {}
        if inner.get("exceptionDetails"):
            raise SystemExit("✗ evaluate 异常:" + json.dumps(
                inner["exceptionDetails"].get("exception")
                or inner["exceptionDetails"], ensure_ascii=False)[:400])
        return {"value": (inner.get("result") or {}).get("value")}
    if action == "cdp":
        _mcp_require_own()
        d = _mcp_tool("chrome_cdp_send",
                      {"tabId": _MCP_OWN_TAB_ID, "method": args.get("method"),
                       "params": args.get("params") or {}}, timeout)
        return d.get("result") if isinstance(d, dict) else d
    if action in ("find_tab", "select_tab"):
        sub = args.get("url") or ""
        hits = [t for t in _mcp_list_tabs_flat() if sub in (t.get("url") or "")]
        if not hits:
            return {"ok": False}
        # 用户正看着的页别抢:优先挑非 active 的匹配页(仅一个匹配时没法挑)
        pick = next((t for t in hits if not t.get("active")), hits[0])
        _MCP_OWN_TAB_ID = pick.get("tabId")   # kimi find_tab 同款"找到即选中"语义
        _MCP_OWN_CREATED = False              # 收养的页不是我们建的,close 不关
        # 专用窗口里的自家页(如关详情回列表)要在窗口内重新激活,否则输入被丢;
        # 用户窗口里的页一个不碰
        _mcp_activate_own_tab(pick.get("tabId"))
        return {"ok": True, "tabId": pick.get("tabId"), "url": pick.get("url"),
                "active": bool(pick.get("active"))}
    if action == "close_tab":
        _mcp_require_own()
        if not _MCP_OWN_CREATED:
            # 收养页(可能是用户自己开的)绝不关闭——宁可漏关自家页(验收毛病B)
            _MCP_OWN_TAB_ID = None
            return {"ok": True, "closed": False, "note": "adopted-tab-kept"}
        _mcp_tool("chrome_close_tabs", {"tabIds": [_MCP_OWN_TAB_ID]}, timeout)
        _MCP_OWN_TAB_ID = None
        return {"ok": True, "closed": True}
    if action == "list_tabs":
        return {"tabs": [{"tabId": t.get("tabId"), "url": t.get("url"),
                          "title": t.get("title"), "active": bool(t.get("active"))}
                         for t in _mcp_list_tabs_flat()]}
    if action == "screenshot":
        _mcp_require_own()
        d = _mcp_tool("chrome_screenshot",
                      {"tabId": _MCP_OWN_TAB_ID,
                       "format": args.get("format") or "jpeg"}, timeout)
        out = {"ok": bool(isinstance(d, dict)
                          and (d.get("base64") or d.get("fileSaved")))}
        # 扩展无 path 参数,base64 拿回来自己落盘(留证路径由调用方指定,验收毛病D)
        if isinstance(d, dict) and d.get("base64") and args.get("path"):
            import base64 as _b64
            try:
                with open(args["path"], "wb") as f:
                    f.write(_b64.b64decode(d["base64"]))
                out["path"] = args["path"]
            except OSError:
                pass   # 留证失败不阻断主流程(与 kimi 版容错对齐)
        return out
    if action in ("snapshot", "click"):
        raise SystemExit(
            f"✗ MCP 后端不支持动作 {action}:无障碍快照是 kimi 专属;合成点击"
            "(isTrusted=false)本就禁用于写操作,调试一律用 real-click")
    raise SystemExit(f"✗ MCP 后端未映射动作:{action}")


# ---------- 高层封装 ----------

def navigate(url, new_tab=True):
    if not new_tab:
        ensure_own_tab()   # same-tab 导航前确保当前是自家平台标签(防劫持用户标签)
    args = {"url": url}
    if new_tab:
        args["newTab"] = True
    return call("navigate", args)


def evaluate(code):
    ensure_own_tab()
    d = call("evaluate", {"code": code})
    val = d.get("value") if isinstance(d, dict) else d
    if isinstance(val, str):
        try:
            return json.loads(val)
        except json.JSONDecodeError:
            return val
    return val


def page_text(limit=6000):
    """取页面可见文本,喂给 guard.py check-page。

    沿用 BOSS 版踩出来的清洗:剥掉 script/style/noscript —— 不然拿内联 JS
    源码去匹配风控词。51JOB 详情是独立页面不是右栏面板,JD 正文可能含
    「拖动」「滑块」等业务词,所以详情页文本不要拿去跑熔断检测(只跑 URL)。
    空白统一压成单个空格,不删除(防跨标签文本拼成假词)。
    """
    code = ("(()=>{const c=document.body.cloneNode(true);"
            'c.querySelectorAll("script,style,noscript").forEach(e=>e.remove());'
            "return c?(c.textContent||'').replace(/\\s+/g,' ').trim().slice(0,%s):''})()"
            % json.dumps(limit))
    return evaluate(code)


def page_url():
    return evaluate("location.href")


def select_tab(url_substr):
    """把本会话的"当前标签页"切到 URL 含该串的那个。

    ⚠️ BOSS 版 2026-09-11 实测教训同样适用:find_tab 的 url 参数只认域名式字符串;
    同域多标签时它来回交替。所以选完必须回读 location.href 核对,不对就重试。
    51JOB 注意:we.51job.com(搜索)与 jobs.51job.com(详情)是两个子域,
    选页分别用完整子域,不要用裸 "51job.com"。
    """
    return call("find_tab", {"url": url_substr})


def activate():
    """[2026-09-15 用户指令] 自动化**不抢占用户鼠标/键盘/屏幕** —— 本函数改为
    无操作,不再 Page.bringToFront 置前标签页(置前会把 Chrome 窗口拉到前台,
    抢走用户焦点,是全链路唯一抢屏原语)。

    协议级输入(CDP Input.*,isTrusted=true)本就不需要窗口前台:2026-09-15
    51JOB 实测,用户焦点在别的应用时,后台窗口的当前标签、新开标签里
    real-click 均正常落点(翻页 3→4、详情内部 tab 切换)。历史「不激活
    real-click 落空」的记录(BOSS 09-12 / 智联 09-14 坑15)系与按钮修复
    捆绑生效的误判,尚未在任何平台被单独复现。
    保留函数与全部调用点(无操作返回 True):调用方无需改;若未来某平台
    实测后台点击确需置前,先回来改这里的结论,再谈独立浏览器实例方案。
    """
    return True

# ---------------------------------------------------------------- 滚动
#
# ⚠️ 51JOB 列表是 Element-UI 数字分页器(.el-pagination),不是无限滚动
# (勘测实证:滚到底卡片数不变)。scroll-load 只用于把当前页的懒加载卡片
# 滚全(sensorsdata 曝光属性靠滚动触发),翻页未纳入本期自动化。

def _scroll_state():
    """读滚动位置与卡片数。51JOB 无 state.loadingMore,恒按未加载判。"""
    return evaluate(
        "(()=>{return JSON.stringify({y:Math.round(window.scrollY),"
        "h:Math.round(document.documentElement.scrollHeight),"
        "v:Math.round(window.innerHeight),"
        "c:document.querySelectorAll(%s).length})})()"
        % json.dumps(CARD_SEL)
    )


def _at_true_bottom(st, tol=4):
    return st["y"] >= (st["h"] - st["v"] - tol)


def scroll_load(target_cards=None, max_rounds=60, stable_rounds=3, step=(300, 900),
                log_every=15):
    """小步滚动触发当前页卡片懒加载。一次性 scrollTo 到底是行为层异常,禁止。

    判到底沿用 BOSS 版双保险(2026-09-11 漏采一半的教训):
    贴到真实底部 + 连续 stable_rounds 轮不涨卡才算到底。
    max_rounds 用尽 = 提前退出,不算采完;调用方看 at_bottom 而不是看没报错。
    """
    activate()   # 后台标签懒加载被节流(智联 2026-09-14 实测),先激活再滚
    st = _scroll_state()
    start = st["c"]
    rounds, stable, log = 0, 0, []
    at_bottom = False
    while rounds < max_rounds:
        if target_cards and st["c"] >= target_cards:
            break
        prev = st
        step_px = random.randint(*step)
        evaluate("(()=>{window.scrollBy(0,%d);return window.scrollY})()" % step_px)
        time.sleep(random.uniform(0.7, 1.6))
        rounds += 1
        st = _scroll_state()
        moved, grew = st["y"] > prev["y"] + 1, st["c"] > prev["c"]
        log.append({"round": rounds, "cards": [prev["c"], st["c"]],
                    "y": [prev["y"], st["y"]], "moved": moved, "grew": grew})
        if log_every and rounds % log_every == 0:
            print(f"  …滚动 {rounds} 轮:{st['c']} 张,y={st['y']}/{st['h'] - st['v']}",
                  file=sys.stderr)
        if moved or grew:
            stable = 0
            continue

        evaluate("(()=>{window.scrollTo(0,document.documentElement.scrollHeight);"
                 "return window.scrollY})()")
        time.sleep(random.uniform(2.5, 4.0))
        st = _scroll_state()
        if st["c"] > prev["c"] or not _at_true_bottom(st):
            stable = 0
            continue
        stable += 1
        if stable >= stable_rounds:
            at_bottom = True
            break
    return {"ok": True, "start": start, "end": st["c"],
            "loaded": st["c"] - start, "rounds": rounds,
            "at_bottom": at_bottom, "log": log}


def snapshot():
    return call("snapshot", {})


def walk(node, out):
    if isinstance(node, dict):
        if node.get("name") or node.get("ref"):
            out.append(node)
        for child in node.get("children") or []:
            walk(child, out)
    elif isinstance(node, list):
        for c in node:
            walk(c, out)
    return out


def find_nodes(keyword, role=None):
    """在无障碍树里按名称找元素。@e 引用是快照时的临时引用,拿到尽快用。"""
    tree = (snapshot() or {}).get("tree")
    hits = []
    for n in walk(tree, []):
        name = n.get("name") or ""
        if keyword in name and (role is None or n.get("role") == role):
            if n.get("ref"):
                hits.append({"role": n.get("role"), "name": name, "ref": n["ref"]})
    return hits


def css_expr(selector):
    return f"document.querySelector({json.dumps(selector)})"


def element_pos(selector=None, js=None, fx=0.5, fy=0.5):
    """定位元素并返回视口坐标(CSS 像素)。

    scrollIntoView 必须 behavior:'instant'(BOSS 2026-09-11 踩到:平滑滚动动画
    还在进行时取 bbox,CDP 点击坐标落空,表现为"点了但没反应")。
    """
    target = js or css_expr(selector)
    code = (
        "(()=>{const el=%s;if(!el)return null;"
        "el.scrollIntoView({block:'center',behavior:'instant'});"
        "const r=el.getBoundingClientRect();"
        "return JSON.stringify({x:Math.round(r.left+r.width*%s),"
        "y:Math.round(r.top+r.height*%s),w:Math.round(r.width),h:Math.round(r.height),"
        "text:(el.textContent||'').trim().slice(0,40)})})()"
        % (target, json.dumps(fx), json.dumps(fy))
    )
    return evaluate(code)


def real_click(selector=None, js=None, jitter=3, fx=0.5, fy=0.5):
    ensure_own_tab()
    """用 CDP 发真实鼠标事件 —— isTrusted=true。

    webbridge 的 click 工具走 el.click(),isTrusted=false,是行为层头号破绽。
    这里补齐 mouseMoved → pressed → released 完整事件链 + 坐标微抖动。

    🔴 红线(白名单,multi-platform-realsend):只许点 ——
    ① [data-send-target](apply send 真发「立即申请」两步投递:详情按钮/
    弹窗简历项/footer 确认,统一先打标记再点,mode=real 联锁)。
    「立即沟通」span.but(微信跳转)、翻页器、收藏等其余控件一律不许点;
    collect 全程零点击(详情走直拼 URL 导航)。
    """
    pos = element_pos(selector=selector, js=js, fx=fx, fy=fy)
    if not pos:
        raise SystemExit(f"✗ 找不到元素:{selector or js}")
    x = pos["x"] + random.randint(-jitter, jitter)
    y = pos["y"] + random.randint(-jitter, jitter)

    common = {"x": x, "y": y, "button": "left", "clickCount": 1}
    call("cdp", {"method": "Input.dispatchMouseEvent",
                 "params": dict(common, type="mouseMoved", button="none", clickCount=0)})
    time.sleep(random.uniform(0.04, 0.12))
    call("cdp", {"method": "Input.dispatchMouseEvent",
                 "params": dict(common, type="mousePressed")})
    time.sleep(random.uniform(0.05, 0.15))
    call("cdp", {"method": "Input.dispatchMouseEvent",
                 "params": dict(common, type="mouseReleased")})
    return {"ok": True, "x": x, "y": y, "element": pos.get("text")}


def type_text(selector, text):
    ensure_own_tab()
    """往输入框写文本 —— 真实聚焦 + CDP Input.insertText。

    fill/直接设值不触发框架 input 事件的教训是通用的,所以走 CDP 协议层输入。
    🔴 红线(白名单,multi-platform-realsend):51JOB Web 端无 IM(勘测实证),
    本期无任何调用方;真要用只许 [data-send-target] 式真发入口路径
    (mode=real 联锁),不得用于绕过按钮白名单直接改页面状态。
    """
    pos = element_pos(selector=selector, js=css_expr(selector))
    if not pos:
        raise SystemExit(f"✗ 找不到输入框:{selector}")
    x = pos["x"] + random.randint(-2, 2)
    y = pos["y"] + random.randint(-2, 2)
    common = {"x": x, "y": y, "button": "left", "clickCount": 1}
    call("cdp", {"method": "Input.dispatchMouseEvent",
                 "params": dict(common, type="mouseMoved", button="none", clickCount=0)})
    time.sleep(random.uniform(0.04, 0.12))
    call("cdp", {"method": "Input.dispatchMouseEvent",
                 "params": dict(common, type="mousePressed")})
    time.sleep(random.uniform(0.05, 0.15))
    call("cdp", {"method": "Input.dispatchMouseEvent",
                 "params": dict(common, type="mouseReleased")})
    time.sleep(random.uniform(0.2, 0.5))
    step = random.randint(8, 18)
    for i in range(0, len(text), step):
        call("cdp", {"method": "Input.insertText", "params": {"text": text[i:i + step]}})
        time.sleep(random.uniform(0.03, 0.12))
    return {"ok": True, "wrote": len(text)}


def clear_input(selector):
    """清空输入框。execCommand 会触发原生 input 事件(BOSS 版同款)。"""
    code = (
        "(()=>{const e=document.querySelector(%s);if(!e)return 'no-input';"
        "e.focus();document.execCommand('selectAll');document.execCommand('delete');"
        "return JSON.stringify({text:e.value!==undefined?e.value:e.textContent})})()"
        % json.dumps(selector)
    )
    return evaluate(code)


# ---------- CLI ----------

def main():
    p = argparse.ArgumentParser(description="kimi-webbridge 调用封装(51JOB 版)")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="daemon 地址与连通性")
    sub.add_parser("tabs", help="列出本会话的标签页")
    sub.add_parser("session", help="打印当前生效的 session 名")
    sub.add_parser("snap", help="无障碍树").add_argument("--find", help="只列名称含该串的节点")
    sub.add_parser("text", help="取页面纯文本(剥 script/style/noscript;详情页文本勿跑熔断)")
    sub.add_parser("url", help="取当前 URL")

    n = sub.add_parser("nav", help="导航到 URL")
    n.add_argument("url")
    n.add_argument("--same-tab", action="store_true", help="不加 newTab,复用当前标签")

    e = sub.add_parser("eval", help="执行 JS 并返回结果")
    e.add_argument("code")

    c = sub.add_parser("click-css", help="合成点击(el.click(),isTrusted=false)")
    c.add_argument("selector")

    r = sub.add_parser("real-click", help="CDP 真实鼠标点击(isTrusted=true,白名单:只许 [data-send-target] 真发入口)")
    r.add_argument("selector")
    r.add_argument("--jitter", type=int, default=3)
    r.add_argument("--fx", type=float, default=0.5)
    r.add_argument("--fy", type=float, default=0.5)

    tb = sub.add_parser("tab", help="把会话当前标签页切到 URL 含该串的那个(选完请回读 url 核对)")
    tb.add_argument("url")

    f = sub.add_parser("find", help="按无障碍名称查找元素")
    f.add_argument("name")
    f.add_argument("--role")

    s = sub.add_parser("shot", help="截图")
    s.add_argument("--path")
    s.add_argument("--format", default="jpeg", choices=["png", "jpeg"])

    tt = sub.add_parser("type-text", help="向输入框写文本(真实聚焦+CDP;本期无调用方)")
    tt.add_argument("selector")
    tt.add_argument("--text", required=True)

    ci = sub.add_parser("clear-input", help="清空输入框(本期无调用方)")
    ci.add_argument("--selector", required=True)

    sl = sub.add_parser("scroll-load", help="小步滚动触发当前页卡片懒加载(51JOB 是分页器不是无限滚动)")
    sl.add_argument("--target", type=int, default=0, help="目标卡片数,0=滚到加载不动为止")
    sl.add_argument("--max-rounds", type=int, default=60)
    sl.add_argument("--stable-rounds", type=int, default=3,
                    help="贴底后连续 N 轮不涨卡才算到底(默认 3)")

    args = p.parse_args()

    if args.cmd == "status":
        if _BACKEND == "mcp-chrome":
            try:
                tabs = _mcp_list_tabs_flat()
                print(json.dumps({"backend": "mcp-chrome", "mcp_url": _MCP_URL,
                                  "reachable": True, "own_tab": _MCP_OWN_TAB_ID,
                                  "tabs": tabs}, ensure_ascii=False))
            except SystemExit as ex:
                print(str(ex))
        else:
            try:
                tabs = call("list_tabs", {})
                print(json.dumps({"backend": _BACKEND, "daemon": daemon_url(),
                                  "reachable": True, "session": SESSION,
                                  "fallback": "mcp-chrome" if _mcp_fallback_ok() else "off",
                                  "tabs": (tabs or {}).get("tabs")}, ensure_ascii=False))
            except SystemExit as ex:
                print(str(ex))
    elif args.cmd == "tabs":
        print(json.dumps(call("list_tabs", {}), ensure_ascii=False))
    elif args.cmd == "session":
        print(SESSION)
    elif args.cmd == "snap":
        if args.find:
            print(json.dumps(find_nodes(args.find), ensure_ascii=False))
        else:
            print(json.dumps(snapshot(), ensure_ascii=False)[:20000])
    elif args.cmd == "text":
        print(page_text())
    elif args.cmd == "url":
        print(page_url())
    elif args.cmd == "nav":
        print(json.dumps(navigate(args.url, new_tab=not args.same_tab), ensure_ascii=False))
    elif args.cmd == "eval":
        print(json.dumps(evaluate(args.code), ensure_ascii=False))
    elif args.cmd == "click-css":
        print(json.dumps(call("click", {"selector": args.selector}), ensure_ascii=False))
    elif args.cmd == "real-click":
        print(json.dumps(real_click(selector=args.selector, jitter=args.jitter,
                                    fx=args.fx, fy=args.fy), ensure_ascii=False))
    elif args.cmd == "tab":
        print(json.dumps(select_tab(args.url), ensure_ascii=False))
    elif args.cmd == "find":
        print(json.dumps(find_nodes(args.name, args.role), ensure_ascii=False))
    elif args.cmd == "shot":
        a = {"format": args.format, "quality": 70}
        if args.path:
            a["path"] = args.path
        print(json.dumps(call("screenshot", a), ensure_ascii=False))
    elif args.cmd == "type-text":
        print(json.dumps(type_text(args.selector, args.text), ensure_ascii=False))
    elif args.cmd == "clear-input":
        print(json.dumps(clear_input(args.selector), ensure_ascii=False))
    elif args.cmd == "scroll-load":
        print(json.dumps(scroll_load(args.target, args.max_rounds, args.stable_rounds),
                         ensure_ascii=False))


if __name__ == "__main__":
    main()
