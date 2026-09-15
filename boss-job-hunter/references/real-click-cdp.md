# 真实鼠标事件(real-click-cdp)

## 为什么要这么做

参考项目 2026-08-25 的风控调研把**行为层**列为头号破绽,原话:

> `card.click()` 是 `isTrusted=false` 的孤立事件且坐标为 0;采集全程零鼠标轨迹。

而 **kimi-webbridge 自带的 `click` 工具同样是合成事件**。官方 SKILL.md 原文:

> `click` | Synthetic `el.click()`
>
> Sites that strictly check `event.isTrusted` … ignore `click`/`fill` because those fire
> DOM-level synthetic events (`isTrusted=false`). … **Trusted input is possible at the
> protocol level via the `cdp` escape hatch**, but treat that as advanced.

所以:直接用 `click` = 继承参考项目的破绽;走 `cdp` = 拿到真实事件。

参考项目当年把 `chrome.debugger` 真事件定为"后备不上"(因为会有黄条警告 + 可被检测)。
现在通过 webbridge 的 `cdp` 通道能做到同样的事,而且不需要我们自己的扩展。

## 做法

`scripts/bridge.py real-click <CSS选择器>` 已经封装好:

1. `evaluate` 定位元素 → `scrollIntoView({block:'center'})` → 取 `getBoundingClientRect()` 中心点
2. 坐标加 **±3px 随机抖动**(整数像素的绝对中心点永远一模一样,本身也是特征)
3. 通过 `cdp` 依次注入三个事件,**每个之间随机等 40~150ms**:
   - `Input.dispatchMouseEvent` `{type: mouseMoved, x, y, button: none, clickCount: 0}`
   - `Input.dispatchMouseEvent` `{type: mousePressed, x, y, button: left, clickCount: 1}`
   - `Input.dispatchMouseEvent` `{type: mouseReleased, x, y, button: left, clickCount: 1}`

关键点:**完整事件链**(移动→按下→抬起)而不是只有 click,而且**带真实坐标**。
这正是参考项目缺的两样东西。

## 怎么验证它真的生效

**✅ 2026-09-11 已实测坐实**(不是"文档里说可以")。同一元素、同一监听方式、唯一变量是点击方式:

| 步骤 | 命令 | 结果 |
|---|---|---|
| 1 | `bridge.py verify-trusted "input[placeholder=\"搜索职位、公司\"]"` | `"armed"` |
| 2 | `bridge.py real-click "<同上>"` | `{"ok":true,"x":1013,"y":87}` |
| 3 | `bridge.py read-trusted` | **`true`** ✅ |
| 4 | 重新 arm → `bridge.py eval '...el.click()...'`(合成) | — |
| 5 | `bridge.py read-trusted` | **`false`** ❌ |

📌 **验收标准**:`real-click` 后 `read-trusted` = `true`,`click-css` / `el.click()` 后 = `false`。
**两个都验过**,才能说"真实事件这条路走通了"。

这条对照实验的意义:webbridge 自带的 `click` 工具和你原项目用的 `card.click()`
都是合成事件(`isTrusted=false`),而 `real-click` 是 `true`。
**这是本 skill 相对参考项目唯一一处"行为层"实质升级**,不要在重构时把它换回 `click`。

### 监听为什么写在 sessionStorage 而不是 window

初版把 `__t` 挂在 `window` 上,结果点登录按钮后 `read-trusted` 返回 `null`,
**看起来像"CDP 没生效",实际是整页导航把 JS 上下文重建了**,变量随之消失。
改成写 `sessionStorage`(同源导航后仍保留)才对。

所以:**如果 `read-trusted` 返回 `null`,先怀疑目标元素触发了导航,不要先怀疑 CDP。**

## 坑

- **`@e` 引用会失效**:snapshot 给的 `@e123` 是快照那一刻的临时引用,重新 snapshot 后可能指向别的元素。`real-click` 接受 CSS 选择器,比 `@e` 稳;要用 `@e` 就拿到后立刻用。
- **坐标是视口坐标**:`getBoundingClientRect()` 返回的是相对视口的坐标,`Input.dispatchMouseEvent` 要的也是视口坐标,两者一致——但元素**必须在视口内**。所以封装里先 `scrollIntoView`。
- **`cdp` 走的是 `chrome.debugger` 通道**:浏览器可能会显示"正在调试此浏览器"的黄条。这是正常现象,且比 `el.click()` 安全得多。但它也说明这条路不是隐身的——不要因为有它就去掉总量上限和作息闸门。
- **只在真正需要"像人"的地方用**:打招呼点击、翻页这类关键动作值得用真实事件;纯读取(snapshot / evaluate)不需要。
- **别用它绕过验证码**:检测到安全验证仍然必须停下来等人工,这条不因为有了 CDP 就改变。
