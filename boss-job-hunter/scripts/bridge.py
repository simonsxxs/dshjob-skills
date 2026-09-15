#!/usr/bin/env python3
"""bridge.py —— kimi-webbridge HTTP 调用封装

用 Python 而不是 shell 包一层:JS 代码片段和中文在 shell 里会被引号/编码搞坏
(kimi-webbridge 官方文档也专门警告过这点)。所有请求都走 JSON body,
不拼命令行参数。

用法示例:
    bridge.py status
    bridge.py tab-jobs                           # 选中职位列表页(回读校验,选错会重试)
    bridge.py nav "https://www.zhipin.com/web/geek/jobs?query=前端&city=101010100"
    bridge.py snap --find "立即沟通"
    bridge.py eval "document.title"
    bridge.py text                     # 取页面纯文本(喂给 guard.py check-page)
    bridge.py click-css "a.op-btn-chat"          # 合成点击(isTrusted=false)
    bridge.py real-click "a.op-btn-chat"         # CDP 真实鼠标事件(isTrusted=true)
    bridge.py card-click 0                       # 点第 1 张卡片(安全取点,不跳页)
    bridge.py detail                             # 读详情面板:JD 正文 + 工作地址
    bridge.py jobs --json                        # 列表卡片(薪资已解反爬)
    bridge.py scroll-load                        # 滚到加载不动
    bridge.py scroll-probe                       # 诊断:这个列表实际有多少张卡
    bridge.py shot --path /tmp/boss.jpg
"""

import argparse
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boss_parse  # noqa: E402

SESSION = os.environ.get("BOSS_WB_SESSION", "boss-job-hunter")
GROUP_TITLE = os.environ.get("BOSS_WB_GROUP", "BOSS自动找工作")
DEFAULT_PORT = 10086

# ---- 双后端开关(mcp-chrome-backend;boss 版懒加载 config,同 _load_allowed_hosts) ----
# backend 取值:kimi(默认,daemon 不可达时允许兜底切 mcp-chrome)/
# mcp-chrome(强制 MCP)/ kimi-only(kimi,禁兜底)。非法值启动即停。
def _load_webbridge_cfg():
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "config.json"), encoding="utf-8") as f:
            return (json.load(f) or {}).get("webbridge") or {}
    except (OSError, ValueError):
        return {}


_WEBBRIDGE_CFG = _load_webbridge_cfg()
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
def _load_allowed_hosts():
    """boss 版 bridge 不预载 config(结构不同于其他平台),按需读一次。"""
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "config.json"), encoding="utf-8") as f:
            return tuple((json.load(f) or {}).get("allowed_hosts") or [])
    except (OSError, ValueError):
        return ()


_ALLOWED_HOSTS = _load_allowed_hosts()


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


def page_text(limit=6000, exclude_detail=True):
    """取页面可见文本,喂给 guard.py check-page。

    两个必要的清洗(都是实测踩出来的):
    1. **剥掉 script / style**:直接取 body.textContent 会把内联 JS 源码一起带出来
       ——原来判正常页面会变成拿 JS 代码去匹配风控词。
    2. **默认排除职位详情面板**:详情里出现"冻结/封禁/限制"这类词是正常业务描述
       (pos机、金融类岗位尤其多),扫进去会造成封号误报。
       2026-09-11 实测:未登录时页面同时含"登录/注册"和完整职位描述,不排除必然误判。

    空白统一压成单个空格(不是删掉):删掉空白会把跨标签的相邻文本拼成一个假词,
    例如「账户」+「存在异常」被拼成「账户存在异常」造成封号误报。
    代价是被标签拆开的风控词可能漏检——URL 检测和强特征词表是兜底。
    """
    strip = 'c.querySelectorAll("script,style,noscript").forEach(e=>e.remove());'
    if exclude_detail:
        strip += ('c.querySelectorAll(".job-detail-box,.job-detail-body,.job-detail-content")'
                  '.forEach(e=>e.remove());')
    code = ("(()=>{const c=document.body.cloneNode(true);" + strip +
            "return c?(c.textContent||'').replace(/\\s+/g,' ').trim().slice(0,%s):''})()"
            % json.dumps(limit))
    return evaluate(code)


def page_url():
    return evaluate("location.href")


def fetch_jobs():
    """取当前列表页的岗位卡片,薪资已解码。

    薪资是字体反爬的(PUA 私有区字符),**必须**过 boss_parse.decode_salary,
    否则写进飞书表的薪资会是乱码或空。原理见 boss_parse.py 顶部。
    """
    return boss_parse.normalize_cards(evaluate(boss_parse.CARD_EXTRACT_JS))


def fetch_detail():
    """取右侧详情面板的当前岗位:JD 正文 + 工作地址 + 标题/薪资(用于核对切没切过去)。

    ⚠️ 详情面板读的是"**当前选中**"的那条,不是列表第一张。
    所以调用方必须先点目标卡片,再用 `same_job()` 核对面板标题和卡片标题一致,
    不一致说明面板还没切换完/点错了卡,此时取到的 JD 会张冠李戴。
    """
    return boss_parse.normalize_detail(evaluate(boss_parse.DETAIL_EXTRACT_JS))


def select_tab(url_substr):
    """把本会话的"当前标签页"切到 URL 含该串的那个。

    ⚠️ 2026-09-11 踩到:干跑写飞书时另开了一个飞书标签页,之后所有
    `evaluate` 都打到飞书页上 —— 岗位采集读到 0 张卡却不报错(飞书页本来就没卡片)。
    所以每个阶段开头都先显式选一次标签页,别依赖"当前页恰好是对的"。
    """
    return call("find_tab", {"url": url_substr})


# BOSS 各个页面的路由片段。**选标签页一律用这些完整片段,不要用 "zhipin.com"** ——
# 列表页和聊天页的 URL 都含 "zhipin.com",子串匹配会有歧义(见 select_known_tab)。
JOBS_TAB = "/web/geek/jobs"
CHAT_TAB = "/web/geek/chat"


def select_known_tab(fragment, label, host="zhipin.com", tries=8, must=None):
    """选中路由含 `fragment` 的标签页 —— **重试到回读确认为止**。

    🔴 2026-09-11 实测出的 webbridge 行为,两条都必须记住:

    1. `find_tab` 的 `url` 参数**只认域名式字符串**(`"zhipin.com"`),
       路径片段(`"geek/jobs"` / `"/web/geek/jobs"`)一律报
       `no tab matching ...`。所以**选页用域名、校验用路径**:两次入参不是同一个东西。
    2. 同一域名下有多个标签页时,它**在它们之间来回交替**。连调 5 次实测:
       chat → jobs → chat → jobs → chat。也就是说 `bridge.py tab zhipin.com`
       有一半概率把你切到聊天页,而聊天页没有 `li.job-card-box`,
       调用方会读到 **0 张卡**,看着像掉线,其实是选错了页。

    🔴 2026-09-12 补充(南京轮事故):同域出现**两个列表页**(苏州 8563 / 南京 8574)
    时,交替会让 `evaluate` 读 A 页、鼠标点 B 页 —— 详情面板永远不切换,
    全部 detail_mismatch。所以:
    a. `must` 参数:回读 URL 必须再含 `must`(如城市码),否则继续重试;
    b. ~~选中后必须 `Page.bringToFront` 激活标签页~~ → 2026-09-15 用户指令
       「自动化不抢占鼠标键盘屏幕」后**不再置前**(bringToFront 会把窗口拉到
       前台抢用户焦点):协议级 CDP 输入实测后台窗口/新开标签均正常落点
       (51JOB 实验:翻页/详情内部 tab 都落);历史「后台标签被节流」如偶发,
       debugger 附着的标签不受冻结影响,遇到再回来改这里。

    所以这里不信任 `find_tab` 的返回值(它报 `success` 只代表"选中了某个匹配的页"),
    而是**每次选完都回读 `location.href` 核对**,不对就重试 —— 交替既然发生,
    重试必然收敛。这也解释了 2026-09-11 那次"列表页读到 0 张卡"的假故障。
    """
    now = ""
    for i in range(1, tries + 1):
        r = call("find_tab", {"url": host})
        time.sleep(0.35)
        cur = page_url()
        now = cur if isinstance(cur, str) else ""
        if fragment in now and (must is None or must in now):
            # 2026-09-15 用户指令:不抢屏,不再 bringToFront(仅选中+回读核对)
            return {"ok": True, "label": label, "url": now, "tries": i,
                    "tabId": (r or {}).get("tabId")}
    raise SystemExit(
        f"✗ 试了 {tries} 次都没切到{label}(URL 应含 {fragment}"
        + (f" 且含 {must}" if must else "") + ");\n"
        f"  当前读到的是 {now!r}。\n"
        f"  先 `bridge.py status` 看那个标签页还在不在 —— 不在了就重新导航过去\n"
        f"  (列表页 URL 用 boss_parse.search_url(词, 城市码) 生成,别凭记忆写)。")


# ---------------------------------------------------------------- 滚动到底
#
# ⚠️ 2026-09-11 第二次修:旧判据(滚不动 + 卡片不增,连续 2 轮,等待 1.5~2.5s)
#    在「AI产品经理@徐州」上**仍然会误判**。实测该列表真实总量 300 张,
#    而干跑只采到 150 张就报了 at_bottom —— 少了一半岗位。
#    原因是 BOSS 每批 15 张,批次间隔期间 scrollY 不增、卡片也不增,
#    2 轮 × 2.5s ≈ 5s 的耐心不够,正好卡在"下一批还在路上"的空档。
#
# 现在的判据改成**双保险**,宁可多滚几轮也不许漏采:
#   1. 必须滚到**真实底部**(y >= scrollHeight - innerHeight - 容差),不是"没动就算到底"
#   2. 到底后连续 `stable_rounds` 轮(默认 3)既不涨卡、loading 指示器也不亮,才判到底
#   3. 每轮结尾再补一次"贴底"动作 —— 懒加载靠 IntersectionObserver,
#      停在 90% 处是触发不了的

LOADING_SEL = "div.loading-wait"
CARD_SEL = "li.job-card-box"


def _scroll_state():
    """读滚动位置、卡片数、加载指示器状态。判"到底"必须同时看这几个。"""
    return evaluate(
        "(()=>{const l=document.querySelector(%s);"
        "return JSON.stringify({y:Math.round(window.scrollY),"
        "h:Math.round(document.documentElement.scrollHeight),"
        "v:Math.round(window.innerHeight),"
        "c:document.querySelectorAll(%s).length,"
        "loading:l?(getComputedStyle(l).display!=='none'):false})})()"
        % (json.dumps(LOADING_SEL), json.dumps(CARD_SEL))
    )


def _at_true_bottom(st, tol=4):
    """是否真的贴在页面底部。差 1~2px 是取整误差,给个 tol。"""
    return st["y"] >= (st["h"] - st["v"] - tol)


def scroll_load(target_cards=None, max_rounds=120, stable_rounds=3, step=(300, 900),
                log_every=15):
    """滚动加载更多岗位卡片 —— BOSS 列表是**无限滚动**,没有分页控件。

    为什么不用一步 scrollTo(0, 999999):
        一次性跳到底在行为层是明显异常(真人翻页是一段段滚的),
        也会一次性触发大量懒加载请求。分小步 + 随机间隔更接近真人。

    `max_rounds` 默认 120(旧版 8 —— 在 4.7 万像素高的列表上 8 轮只够滚 5%,
    配合调用方的循环次数不够就必然漏采)。正常情况下由"稳定判据"提前退出,
    轮数用尽 = **提前退出,不算采完**,调用方必须看 `at_bottom` 而不是看没报错。

    ⚠️ 每加载一张卡都算浏览额度,调用方必须记账,不能因为"没点按钮"就无视。
    """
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

        # 没动也没涨:先补一次"贴底"。BOSS 的懒加载靠 IntersectionObserver,
        # 停在 90% 处永远触发不了下一批,必须真的压到底部。
        evaluate("(()=>{window.scrollTo(0,document.documentElement.scrollHeight);"
                 "return window.scrollY})()")
        # 给懒加载留足时间:旧版 1.5~2.5s 实测不够,批次间隔会超过 5s
        time.sleep(random.uniform(2.5, 4.0))
        st = _scroll_state()
        # 涨卡了、或者页面变高导致不再贴底 → 继续滚
        if st["c"] > prev["c"] or not _at_true_bottom(st):
            stable = 0
            continue
        if st["loading"]:
            stable = 0
            continue
        stable += 1
        if stable >= stable_rounds:
            at_bottom = True
            break
    return {"ok": True, "start": start, "end": st["c"],
            "loaded": st["c"] - start, "rounds": rounds,
            "at_bottom": at_bottom, "log": log}


def scroll_to_bottom_probe(max_rounds=200, stable_rounds=4):
    """诊断用:一路滚到真实底部,报出这个列表**实际**有多少张卡。

    采集流程自己不该用它(额度都要记账),但"这次到底能采多少"这种问题
    必须靠实测回答 —— 2026-09-11 就是靠它发现真实总量是 300 而不是采集报的 150。
    """
    return scroll_load(max_rounds=max_rounds, stable_rounds=stable_rounds, log_every=0)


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
    """在无障碍树里按名称找元素。比写 CSS 选择器抗改版。

    返回 [{role, name, ref}]。注意 @e 引用是快照时的临时引用,
    拿到后要尽快用;重新 snapshot 后旧引用可能失效。
    """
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

    `fx/fy` 是取点比例(0~1)。**默认 0.5/0.5 = 正中心,但点卡片时不能这么点**:
    卡片中心正落在标题链接 `a.job-name` 或标签 `ul.tag-list` 上,
    前者会**整页跳到职位详情**(列表页就没了),后者会触发"按标签筛选"。
    卡片的安全取点在 footer 的空白中段 ≈ fx 0.55 / fy 0.85,见 SKILL.md 第 3 步 e。
    """
    target = js or css_expr(selector)
    # 🔴 2026-09-11 修:之前只写 scrollIntoView({block:'center'}),
    #    默认是平滑滚动,`evaluate` 等 JS 执行完就返回,但浏览器的滚动**动画还在进行**。
    #    Python 这边立刻拿到「动画进行中」的 bbox 派发 CDP 点击 →
    #    坐标落在视口外 → 点击**不触发任何东西**,表现为"点了但详情面板没切"。
    #    用 `behavior:'instant'` 让滚动**同步完成**,rect 才是真正的最终位置。
    code = (
        "(()=>{const el=%s;if(!el)return null;"
        "el.scrollIntoView({block:'center',behavior:'instant'});"
        "const r=el.getBoundingClientRect();"
        "return JSON.stringify({x:Math.round(r.left+r.width*%s),"
        "y:Math.round(r.top+r.height*%s),w:Math.round(r.width),h:Math.round(r.height),"
        "text:(el.innerText||'').trim().slice(0,40)})})()"
        % (target, json.dumps(fx), json.dumps(fy))
    )
    return evaluate(code)


def real_click(selector=None, js=None, jitter=3, fx=0.5, fy=0.5):
    ensure_own_tab()
    """用 CDP 发真实鼠标事件 —— isTrusted=true。

    为什么必须这么做:
        webbridge 的 click 工具走的是 el.click(),isTrusted=false,
        风控把它看成"孤立事件、坐标缺失的假点击"。参考项目自认这是行为层头号破绽。
        CDP 的 Input.dispatchMouseEvent 是浏览器协议层注入,isTrusted=true,
        并且我们补齐了 mouseMoved → pressed → released 完整事件链 + 坐标微抖动,
        比参考项目"只在列表点卡片"更进一步。

    坐标抖动:整数像素中心点永远一模一样也是特征,加 ±jitter 像素。
    `fx/fy` 见 `element_pos` 的说明 —— 点卡片必须避开标题链接。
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

    2026-09-11 实测:BOSS 聊天输入框是 DIV.chat-input[contenteditable=true],
    **不是 textarea**,所以 webbridge 的 fill 和直接设 innerText 都不行
    (后者不会触发框架的 input 事件,发送按钮不会解禁)。
    CDP 的 Input.insertText 走协议层,等价真实输入,发送按钮随即从 disabled 变可点。

    必须先真实点击聚焦,否则 insertText 会写到失焦的旧元素上。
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
    # 分段写入:一次性灌入长文本在内容风控看来更像脚本
    step = random.randint(8, 18)
    for i in range(0, len(text), step):
        call("cdp", {"method": "Input.insertText", "params": {"text": text[i:i + step]}})
        time.sleep(random.uniform(0.03, 0.12))
    return {"ok": True, "wrote": len(text)}


def clear_input(selector=".chat-input"):
    """清空输入框。execCommand 会触发原生 input 事件,发送按钮随之回到 disabled。"""
    code = (
        "(()=>{const e=document.querySelector(%s);if(!e)return 'no-input';"
        "e.focus();document.execCommand('selectAll');document.execCommand('delete');"
        "return JSON.stringify({text:e.textContent})})()" % json.dumps(selector)
    )
    return evaluate(code)


def chat_last(limit=3):
    """读当前聊天会话中**我方已发送**的消息与送达状态 —— 用于发送后的权威验证。

    2026-09-11 实测结构:
        ul.im-list > li.message-item.item-myself  我方(isTrusted 无关,是收发方向)
                      li.message-item.item-friend  对方
        状态节点:i.message-status.status-delivery = 送达
                  i.message-status.status-read     = 已读

    ⚠️ 坑:PK 分析卡片也伪装成 li.message-item.item-friend 混在列表里,
    它没有 i.message-status。所以**只认带 message-status 的 li**,
    否则会把系统卡片当成"已发出的消息",误判成发送成功。
    """
    code = (
        "(()=>{const ul=document.querySelector('ul.im-list');"
        "if(!ul)return JSON.stringify({ok:false,reason:'not-chat-page'});"
        "const mine=[];let friend=0,pk=0;"
        "ul.querySelectorAll('li.message-item').forEach(li=>{"
        "const st=li.querySelector('i.message-status');"
        "const isMine=li.className.includes('item-myself');"
        "if(!st){pk++;return}"
        "const cls=st.className;"
        "const status=cls.includes('status-read')?'已读':'送达';"
        "if(!isMine){friend++;return}"
        "mine.push({status:status,text:(li.innerText||'').replace(/\\s+/g,' ').trim().slice(0,200)})});"
        "return JSON.stringify({ok:true,sent:mine.length,other:friend,systemCards:pk,"
        "msgs:mine.slice(-%d),lastStatus:mine.length?mine[mine.length-1].status:null})})()" % limit
    )
    return evaluate(code)


def verify_trusted(selector=None, js=None):
    """验证真实事件:装个一次性监听,下次点击回报 isTrusted。

    真实点击 → true;合成点击(el.click())→ false。

    ⚠️ 结果**同时**写入 sessionStorage,不能只写 window:
    被点的元素经常触发整页导航(2026-09-11 实测:点 `.header-login-btn` 直接跳到
    `/web/user/` 登录页),页面级 JS 上下文随导航重建,window 上的变量销毁,
    于是 read-trusted 读到 null 被误判成"没捕到"。sessionStorage 在同源导航后保留。
    """
    target = js or css_expr(selector)
    code = (
        "(()=>{try{sessionStorage.removeItem('__trusted_probe')}catch(e){}"
        "window.__t=null;const el=%s;if(!el)return 'no-element';"
        "el.addEventListener('click',e=>{window.__t=e.isTrusted;"
        "try{sessionStorage.setItem('__trusted_probe',String(e.isTrusted))}catch(err){}}"
        ",{once:true,capture:true});"
        "return 'armed'})()" % target
    )
    return evaluate(code)


def read_trusted():
    """读回上次点击的 isTrusted。

    优先 sessionStorage(可跨同源导航),退回 window(未发生导航时)。
    两者都没有 → None(监听没装 / 元素没被点到)。
    """
    return evaluate(
        "(()=>{try{const v=sessionStorage.getItem('__trusted_probe');"
        "if(v!==null)return v==='true'}catch(e){}"
        "return (typeof window.__t==='undefined')?null:window.__t})()"
    )


# ---------- CLI ----------

def main():
    p = argparse.ArgumentParser(description="kimi-webbridge 调用封装")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="daemon 地址与连通性")
    sub.add_parser("tabs", help="列出本会话的标签页")
    sub.add_parser("snap", help="无障碍树").add_argument("--find", help="只列名称含该串的节点")
    t = sub.add_parser("text", help="取页面纯文本(默认排除职位详情面板,防误报)")
    t.add_argument("--include-detail", action="store_true",
                   help="包含职位详情面板(仅在需要读 JD 正文时用,不要拿去跑风控检测)")
    sub.add_parser("url", help="取当前 URL")

    n = sub.add_parser("nav", help="导航到 URL")
    n.add_argument("url")
    n.add_argument("--same-tab", action="store_true", help="不加 newTab,复用当前标签")

    e = sub.add_parser("eval", help="执行 JS 并返回结果")
    e.add_argument("code")

    c = sub.add_parser("click-css", help="合成点击(el.click(),isTrusted=false)")
    c.add_argument("selector")

    r = sub.add_parser("real-click", help="CDP 真实鼠标点击(isTrusted=true)")
    r.add_argument("selector")
    r.add_argument("--jitter", type=int, default=3)
    r.add_argument("--fx", type=float, default=0.5, help="横向取点比例 0~1(默认正中)")
    r.add_argument("--fy", type=float, default=0.5, help="纵向取点比例 0~1(默认正中)")

    cc = sub.add_parser("card-click", help="点击列表里第 N 张卡片(安全取点,不跳页)")
    cc.add_argument("index", type=int, help="从 0 开始的卡片序号")
    cc.add_argument("--fx", type=float, default=0.55)
    cc.add_argument("--fy", type=float, default=0.85)

    sub.add_parser("detail", help="读右侧详情面板:JD 正文 + 工作地址")

    tb = sub.add_parser("tab", help="把会话当前标签页切到 URL 含该串的那个")
    tb.add_argument("url")

    sub.add_parser("tab-jobs", help="选中**职位列表页**(URL 含 /web/geek/jobs)并核对切过去了")
    sub.add_parser("tab-chat", help="选中**聊天页**(URL 含 /web/geek/chat)并核对切过去了")

    f = sub.add_parser("find", help="按无障碍名称查找元素")
    f.add_argument("name")
    f.add_argument("--role")

    v = sub.add_parser("verify-trusted", help="布置一次性监听验证 isTrusted")
    v.add_argument("selector")
    sub.add_parser("read-trusted", help="读回上次点击的 isTrusted")

    s = sub.add_parser("shot", help="截图")
    s.add_argument("--path")
    s.add_argument("--format", default="jpeg", choices=["png", "jpeg"])

    sub.add_parser("close-session", help="关闭本会话的所有标签页")

    j = sub.add_parser("jobs", help="提取列表页岗位卡片(薪资已解字体反爬)")
    j.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON 数组")

    tt = sub.add_parser("type-text", help="向 contenteditable 输入框写文本(真实聚焦+CDP)")
    tt.add_argument("selector")
    tt.add_argument("--text", required=True)

    ci = sub.add_parser("clear-input", help="清空输入框")
    ci.add_argument("--selector", default=".chat-input")

    cl = sub.add_parser("chat-last", help="读当前会话最近消息与送达状态(发送后验证)")
    cl.add_argument("--limit", type=int, default=3)

    sl = sub.add_parser("scroll-load", help="小步滚动加载更多卡片(列表是无限滚动)")
    sl.add_argument("--target", type=int, default=0, help="目标卡片数,0=滚到加载不动为止")
    sl.add_argument("--max-rounds", type=int, default=120)
    sl.add_argument("--stable-rounds", type=int, default=3,
                    help="贴底后连续 N 轮不涨卡才算到底(默认 3)")

    sub.add_parser("scroll-probe", help="诊断:滚到真实底部,报出列表实际总卡片数")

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
                                  "reachable": True,
                                  "fallback": "mcp-chrome" if _mcp_fallback_ok() else "off",
                                  "tabs": (tabs or {}).get("tabs")}, ensure_ascii=False))
            except SystemExit as ex:
                print(str(ex))
    elif args.cmd == "tabs":
        print(json.dumps(call("list_tabs", {}), ensure_ascii=False))
    elif args.cmd == "snap":
        if args.find:
            print(json.dumps(find_nodes(args.find), ensure_ascii=False))
        else:
            print(json.dumps(snapshot(), ensure_ascii=False)[:20000])
    elif args.cmd == "text":
        print(page_text(exclude_detail=not args.include_detail))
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
    elif args.cmd == "card-click":
        sel = "document.querySelectorAll(%s)[%d]" % (json.dumps(CARD_SEL), args.index)
        print(json.dumps(real_click(js=sel, fx=args.fx, fy=args.fy), ensure_ascii=False))
    elif args.cmd == "detail":
        print(json.dumps(fetch_detail(), ensure_ascii=False, indent=1))
    elif args.cmd == "tab":
        print(json.dumps(select_tab(args.url), ensure_ascii=False))
    elif args.cmd == "tab-jobs":
        print(json.dumps(select_known_tab(JOBS_TAB, "职位列表页"), ensure_ascii=False))
    elif args.cmd == "tab-chat":
        print(json.dumps(select_known_tab(CHAT_TAB, "聊天页"), ensure_ascii=False))
    elif args.cmd == "find":
        print(json.dumps(find_nodes(args.name, args.role), ensure_ascii=False))
    elif args.cmd == "verify-trusted":
        print(json.dumps(verify_trusted(selector=args.selector), ensure_ascii=False))
    elif args.cmd == "read-trusted":
        print(json.dumps(read_trusted(), ensure_ascii=False))
    elif args.cmd == "shot":
        a = {"format": args.format, "quality": 70}
        if args.path:
            a["path"] = args.path
        print(json.dumps(call("screenshot", a), ensure_ascii=False))
    elif args.cmd == "close-session":
        print(json.dumps(call("close_session", {}), ensure_ascii=False))
    elif args.cmd == "jobs":
        rows = fetch_jobs()
        if args.as_json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
        else:
            bad = 0
            print(f"{'岗位':<28} {'薪资':<12} {'公司':<20} 经验/学历")
            print("-" * 88)
            for r in rows:
                tags = "/".join(r["tags"][:2])
                flag = " ⚠" if r["salary_bad"] else ""
                if r["salary_bad"]:
                    bad += 1
                print(f"{r['title'][:28]:<28} {r['salary']:<12} {r['company'][:20]:<20} {tags}{flag}")
            print("-" * 88)
            print(f"共 {len(rows)} 条")
            if bad:
                print(f"⚠ {bad} 条薪资含无法解码的私有区字符 —— 字体映射可能变了,"
                      f"先人眼核对再写表(见 boss_parse.unknown_pua)")
    elif args.cmd == "type-text":
        print(json.dumps(type_text(args.selector, args.text), ensure_ascii=False))
    elif args.cmd == "clear-input":
        print(json.dumps(clear_input(args.selector), ensure_ascii=False))
    elif args.cmd == "chat-last":
        print(json.dumps(chat_last(args.limit), ensure_ascii=False))
    elif args.cmd == "scroll-load":
        print(json.dumps(scroll_load(args.target, args.max_rounds, args.stable_rounds),
                         ensure_ascii=False))
    elif args.cmd == "scroll-probe":
        print(json.dumps(scroll_to_bottom_probe(), ensure_ascii=False))


if __name__ == "__main__":
    main()
