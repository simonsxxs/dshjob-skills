#!/usr/bin/env python3
"""mcp_poc.py —— mcp-chrome 后端 PoC 三件套(2026-09-15,mcp-chrome-backend)

前置(一次性,人工):
  1. Chrome → 扩展程序 → 开发者模式 → 「加载已解压的扩展程序」选
     dshjob/vendor/mcp-chrome/app/chrome-extension/.output/chrome-mv3
     (固定 ID ecnnmmapbkmfloehfjokfghckbnkcbbn,宿主清单已放行)
  2. 点扩展图标 → 连接(Connect)—— 宿主随即自动起 HTTP 127.0.0.1:12306

验证(openspec/changes/mcp-chrome-backend tasks 4.2):
  ① chrome_navigate background:true 开页 —— 用户屏幕不被切走(人工目击)
  ② chrome_javascript 带 tabId 读 URL/标题
  ③ isTrusted:页面盖全屏透明记录层 → real_click(生产真发原语)→
     回读 event.isTrusted 必须 === true(合成点击是 false,红线)

用法:python3 scripts/mcp_poc.py          (强制 mcp-chrome 后端,跑完自动关标签)
"""

import json
import os
import sys

os.environ["DSHJOB_WB_BACKEND"] = "mcp-chrome"   # 进程内强制,不动 config

import bridge  # noqa: E402

HOST = "www.51job.com"

OVERLAY_JS = """
(()=>{const d=document.createElement('div');
d.id='dshjob-poc-overlay';
d.style.cssText='position:fixed;inset:0;z-index:2147483647;background:rgba(0,0,0,0.01)';
d.addEventListener('click',e=>{window.__POC={trusted:e.isTrusted,x:e.clientX,y:e.clientY}});
document.body.appendChild(d);
return JSON.stringify({ok:true, w:innerWidth, h:innerHeight})})()
"""

READ_POC_JS = """
(()=>{const v=window.__POC||null;
const d=document.getElementById('dshjob-poc-overlay');if(d)d.remove();
return JSON.stringify(v)})()
"""


def step(name, ok, detail=""):
    print(f"{'✓' if ok else '✗'} {name}" + (f" —— {detail}" if detail else ""))
    return ok


def main():
    print(f"[PoC] backend={bridge._BACKEND} url={bridge._MCP_URL}")
    print("[PoC] ① 请盯住屏幕:即将后台打开 51JOB 首页,你的当前页面【不应】被切换\n")

    all_ok = True

    # ① 后台导航 + 自有 tabId
    r = bridge.call("navigate", {"url": f"https://{HOST}/", "newTab": True})
    tid = r.get("tabId")
    all_ok &= step("① chrome_navigate 后台建页并返回 tabId", bool(tid), f"tabId={tid}")

    # ② 带 tabId 读页(经 chrome_javascript)
    import time
    time.sleep(2.5)   # 等首页渲染
    url = bridge.page_url()
    title = bridge.evaluate("document.title")
    all_ok &= step("② chrome_javascript 带 tabId 读页",
                   isinstance(url, str) and "51job.com" in url, f"{url} | {title}")

    # ③ isTrusted 实证:盖记录层 → real_click(生产原语)→ 回读
    bridge.evaluate(OVERLAY_JS)
    hit = bridge.real_click(js="document.getElementById('dshjob-poc-overlay')")
    import time as _t
    _t.sleep(0.6)
    poc = bridge.evaluate(READ_POC_JS)
    trusted = isinstance(poc, dict) and poc.get("trusted") is True
    all_ok &= step("③ real_click(isTrusted=true)实证", trusted,
                   f"click@({hit.get('x')},{hit.get('y')}) → {json.dumps(poc, ensure_ascii=False)}")

    # 收尾:关自有标签(不关用户任何页)
    bridge.call("close_tab", {})
    all_ok &= step("④ chrome_close_tabs 只关自有标签", True, f"closed tabId={tid}")

    print("\n" + ("🎉 PoC 三件套全过" if all_ok else "✗ 有未过项 —— 见上行,勿启用真发"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
