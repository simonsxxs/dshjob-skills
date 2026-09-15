---
name: boss-job-hunter
description: |
  在 BOSS 直聘(zhipin.com)求职端自动找工作:按「岗位关键词 × 城市」搜索职位、读取并筛选岗位详情、
  把命中岗位写入记录(飞书多维表格或本地 Excel,用户自选),并在受控闸门下自动向 HR 打招呼;
  支持读取 BOSS 在线简历辅助匹配,投递完成后按人设档案自动回复 HR 消息。
  开局通过启动向导一次性问完全部配置,之后全自动化运行。
  通过本机 kimi-webbridge(kimi 浏览器扩展)驱动用户真实的 Chrome,复用其登录态。
  当用户提出「自动找工作 / 批量投递 / 帮我筛 BOSS 上的岗位 / 在 BOSS 上跟 HR 打招呼 /
  找工作自动化 / 爬 BOSS 职位」等需求时使用。
  也用于查看或调整已经配置好的求职自动化任务(改关键词、改城市、改每日上限、查看当日进度)。
  不适用于:招聘端(招人)场景、非 BOSS 平台的招聘网站、以及需要绕过验证码的操作。
metadata:
  version: "1.0.0"
  agent_created: true
---

# BOSS 自动找工作

## 这个 skill 干什么

驱动用户真实的 Chrome 浏览器,在 BOSS 直聘**求职端**完成:
**登录闸门** → 搜索岗位 → 读详情 → 按关键词筛选 → 写飞书表 → 受控地打招呼。

登录只能由用户手动完成(微信扫码 / 验证码)。`scripts/wait_login.py` 负责打开登录窗口、
明确提示用户、轮询等待,检测到登录才放行——**不代填账号密码,不绕验证码**。

**核心约束:宁停勿冲。** 每一个操作前都要过闸门,命中风控信号就整轮停。
参考项目曾经因为把每日上限开到 2000,账号被限制访问 3 天——这类代价远大于少跑几条。

## 依赖

| 依赖 | 检查方式 |
|---|---|
| kimi-webbridge daemon | `python3 scripts/bridge.py status`(连不上就 `~/.kimi-webbridge/bin/kimi-webbridge start`) |
| 浏览器已装并连接 kimi 扩展 | `~/.kimi-webbridge/bin/kimi-webbridge status` 看 `extension_connected` |
| 用户已在浏览器登录 BOSS | 由 `python3 scripts/wait_login.py` 检测并等待,见「第 1 步:登录闸门」 |
| 飞书连接器已连接 | 用 `lark-base` 能力建表/写记录(`storage.mode=feishu` 时) |
| openpyxl | 仅 `storage.mode=excel` 时需要;`pip3 install --user --break-system-packages openpyxl` |

脚本只用 Python 标准库,任意 `python3` 都能跑。所有命令在本 skill 目录下执行。

本 skill 是**项目级** skill(2026-09-11 由用户级 `~/.workbuddy/skills/` 迁入),
路径 = **项目根 + `dshjob/boss-job-hunter`**,先 `cd` 进该目录再执行命令:

```bash
cd boss-job-hunter           # 分发包内即根;开发仓内为 dshjob/boss-job-hunter
```

⚠️ 命令一律写成相对路径(`python3 scripts/xxx.py`)并先 `cd` 到 skill 目录,
**不要把绝对路径散落到命令里** —— 项目搬家或改回用户级安装时,只改这一行。
运行状态不在 skill 目录里,在 `~/.boss-job-hunter/state.json`,换位置不受影响。

## 🔴 已犯过的错 —— 每次运行都要自查,不许重犯

这几条是用户在真实使用中点出来的问题,**不是理论风险**。每次运行收工前逐条对一遍。

### 1. 新增的采集字段必须排到"该在的位置",不能留在最后一列

飞书 Base **新建字段默认追加到最后一列**。2026-09-11 加了「地址」「职位描述」,
结果排在「备注」后面 —— 用户的原话:*"把这两字段放在最后明显不符合正常观看的逻辑"*。

**规矩**:任何一次 `+field-create` 之后,**必须紧跟一次列序调整**(命令见第 4 步
「字段与写入格式」),把新字段插到该在的位置再算这一步做完。
别等用户来看见。

### 2. 采集到的字段要真的落表,不能只留在本地文件里

2026-09-11 补采了 JD 和地址,却**只写了本地 JSON、飞书表里那两列全是空**,
用户直接问:*"你采集的信息为什么没有更新到飞书呢"*。

**规矩**:`dshjob/.../采集原始数据-*.json` 是中间产物,**不是交付物**。
只有飞书表才是交付。写完**必须回读一次**证明字段真的落了,回读输出要能看到
`地址` / `职位描述` 非空,而不是只看"创建成功"的返回值。

### 3. 本 skill 是**项目级**的,不往用户级装

用户要求:*"把这个 boss 找工作的 skill,放在这个项目级目录中,它是此项目的项目级 skill"*。

**规矩**:装/迁/复制本 skill,目标是 **`<项目根>/dshjob/boss-job-hunter/`**,
不要装到 `~/.workbuddy/skills/`;**两份并存比装错更糟**(会分叉,改了一份另一份还是旧的)。
迁移后必须①删除旧的那份 ②跑一遍 `selftest.py` ③全局搜索旧路径引用并改掉。

### 4. 报数据要报"可信的那一版",不要把只做了粗筛的结果说成结论

2026-09-11 的干跑只做了标题级预筛(10 条),其中「AI 产品助理」「网商天下」「天琥教育」
读 JD 后全是噪声 —— 只看标题根本识别不出来。

**规矩**:判定结论必须基于 JD 正文;只有标题级结果的,汇报时要说清"这只是标题预筛"。

### 5. 「看一眼」的时候不要用 `real-click` —— 它就是真实点击

2026-09-11 事故:为了"顺便看看按钮现在什么状态",执行了一次
`bridge.py real-click "a.op-btn-chat"` —— **那一下就是真的点了**。
当时该岗位刚打完招呼,按钮已变成「继续沟通」,于是**页面直接跳走**:
`/web/geek/jobs`(已加载 300 张卡的列表页)→ `/web/geek/chat`(聊天页),
列表全丢,后续 5 个岗位得重新加载列表。

**规矩**:要读状态就只读 —— `bridge.py eval` 读文本/`className`;
`real-click` 只在**明确要触发动作**时用,一次只点一个目标,点完立刻核验结果。
永远不要用 `real-click` 去"探坐标"。

### 6. 打完招呼后按钮会变「继续沟通」,点它会离开列表页

同一个岗位招呼发出去之后,详情面板的 `a.op-btn-chat` 文案从「立即沟通」变成
**「继续沟通」**,点它 = 跳到聊天页,列表页连同已加载的卡片一起没了。

**规矩**:① `greet.py` 遇到「继续沟通」一律**跳过**(本来也代表已沟通过,
不该重复打扰);② 想"回列表接着干"只能重新导航 + 重新滚动加载,
所以**一次跑完再走**,不要打完一个就跳来跳去。

### 7. 列表页丢了要按固定顺序恢复,而且**目标序号会变**

漏采/误导航导致列表页丢掉之后,重新加载出来的列表**卡片顺序和上一次不一样**
(2026-09-11 实测:「江苏远邦」上次在第 15 张、这次在第 7 张)。所以
**"上次目标在第 44 张"这种记忆不能复用**,必须重新定位。

恢复顺序(从便宜到贵,不要一上来就重新导航):

1. `bridge.py status` 先看**所有标签页** —— 列表页很可能只是切到了别的 tab 上,
   还在就 `bridge.py tab-jobs` 切回去,**零成本**,不用重新加载
2. 真的没了 → `boss_parse.search_url(词, 城市码)` 重新导航
   (搜索条件在状态文件 `queue` 里的 `word` / `code`,别凭记忆写 URL)
3. 导航后**先**复检:是否还登录 + `guard.py check-page` 是否 `ok`
4. `scroll-load` 到目标位置 —— **首屏那 15 张也要记账**,额度不够就停下报告,
   不要悄悄越界(当日浏览 400 上限是护账号的,不是摆设)
5. 重新用 `bridge.py jobs --json` 算目标序号,**不要沿用上一轮的序号**

### 8. 打完招呼,列表会被刷掉 —— 序号不能复用

2026-09-11 事故:一条命令里连续给 5 个岗位打招呼,脚本在**开跑时**算好了 5 个序号。
发完第 2 条后,BOSS 把这两个岗位从列表里刷掉、**列表重取首屏**,
卡片数从 75 张掉回 15 张 —— 第 3 条的序号 `[56]` 已经不存在,
脚本直接崩在 `找不到元素:querySelectorAll("li.job-card-box")[56]`。
结果:只发出 2 条,剩下的要重跑。

**规矩**:① 序号是**易失**的,每条点击前必须重新 `fetch_jobs()` 再定位
(`greet.py` 已改成这样);② 报"已加载 N 张卡"只在**当轮**有效,不能跨条引用;
③ 列表被刷掉后目标可能掉出已加载范围,这时 `greet.py` 会报
`card_not_found` 而不是乱点 —— **这是正确行为,不要改成"找不到就点第一张"**。

### 9. CDP 点击前必须 `scrollIntoView({behavior:'instant'})` —— 平滑滚动会让坐标落空

2026-09-11 苏州轮事故:`real_click` 走 CDP 按坐标派发鼠标事件,
但 `element_pos` 里的 `scrollIntoView({block:'center'})` 默认是**平滑滚动**,
`evaluate` 返回时动画还没结束,拿到的 rect 是"滚动进行中"的 → 坐标在视口外
→ 点击不生效 → 详情面板没切过去,被记成 `detail_mismatch`。
修复:`bridge.py` `element_pos` 与所有预滚动一律加 `behavior:'instant'`。

### 10. 飞书记录数组的列序 = `field_id_list`,不是视图顺序也不是 field-list 顺序

`record-list`/`record-get` 返回的行是**数组**,它的顺序跟
`field_id_list` 一一对应 —— 和视图显示顺序(岗位在第 1 位)、
`+field-list` 的返回顺序**都不一样**。按任何固定下标取列都会错位
(实测:`公司` 取到的是发送时间、`发送状态` 取到的是 JD 链接)。
**规矩**:读记录一律用 `feishu.py` 的 `_rows_as_dicts()`,按字段**名**取值;
单选字段回读是 `["已发送"]` 这种数组,要归一成字符串再比对。

### 11. 创建回读断言失败 ≠ 创建失败 —— 先查重再重试,否则会写出重复行

2026-09-11 实录:品质龙那条 `create_row` 创建**成功**、回读断言因列序错位失败,
脚本重试又创建了一条 → 表里出现重复行。**规矩**:写表前先
`find_by_key(公司, 岗位)` 查重;断言失败要区分"没写进去"和"写进去了没验证过"
—— 回读不到才是没写进去。另外 `+record-delete` 必须 `--yes` 且用**完整**
record_id(列表 JSON 里的 ID 是完整的,自己截短就会 `record_not_found`)。

### 12. 🔴 锁屏/遮挡状态下真实输入全灭 —— 单列表页原则 + synthetic 降级

2026-09-12 凌晨南京轮连环事故,四个坑串成一串:

1. **`navigate` 默认每次开新标签页**(`navigate(url, new_tab=True)`),
   跑两个城市就攒出两个列表页 → 同域 `find_tab` 交替,`evaluate` 读 A 页、
   鼠标点 B 页,详情永远不切换。**规矩:全局只留一个职位列表标签页**;
   换城市用 `navigate(url, new_tab=False)` 复用当前页,多余的用 `close_tab` 关。
2. **`find_tab` 不激活标签页,CDP 鼠标只派发给"激活中"的页**。
   选中后必须 `cdp Page.bringToFront`(bridge.select_known_tab 已内置)。
3. **锁屏/窗口后台时,渲染面被隐藏,一切真实输入(鼠标/键盘)送不进页面** ——
   daemon 原话"no pointerdown/mousedown fired… real input isn't delivered"。
   实测表现:点卡详情不切换、懒加载不触发(滚动但页面高度不增长)。
   `Page.bringToFront` 只改 active 标志,**救不了被遮挡的渲染面**。
   **规矩**:批量跑城市必须在屏幕亮着、Chrome 在前台的时段;
   深夜/锁屏后最多做"采集降级"。
4. **采集降级 `--click-mode synthetic`**:合成点击(`el.click()`)切换详情面板
   **不要求 isTrusted**,遮挡状态下依然有效 —— 采集(JD/地址/写飞书)可继续;
   但**打招呼仍必须 real**(发送是用户手势),锁屏期间一律不发。
   `guard.check_hours` 的覆盖开关 `BOSS_HOURS_OVERRIDE=1` 仅限用户当场明确指令,
   自动化/无人值守禁止使用。

另外:`发送状态` 是单选字段,候选值固定(未发送(干跑)/待发送/已发送/失败/已达上限),
写表只能用这些值,新值会 800030005 not_found(要加选项走 `+field-update --yes`)。

### 13. 补发(replay)的三连坑 —— 2026-09-12 早上实录

苏州 10 条「待发送」补发,第一轮 10 条全军覆没,第二轮 5 条 `not_found`,
根因各不相同,**三个都必须防**:

1. **补发前必须把页面导航到目标城市的搜索列表**。第一轮直接
   `select_known_tab(JOBS_TAB)` 选中了昨晚遗留的**南京**页,在南京列表里
   找苏州卡 → 10 条全 `not_found`。规矩:按城市名查 `boss_cities.json`
   得城市码 → `boss_parse.search_url(词, 码)` 构造 URL →
   `select_known_tab(..., must=城市码)`,URL 不对就
   `navigate(url, new_tab=False)`(**单列表页原则,别开新页**)。
2. **`select_known_tab(must=…)` 在目标标签页不存在时会直接抛错** ——
   必须先 try 住,失败先导航再选,**顺序不能反**(先 select 后 navigate
   会在 select 那行就死)。
3. **窗口被其他应用遮挡(非锁屏)与锁屏同效**:真实输入死 + 懒加载死,
   `Page.bringToFront` 救不了(daemon 原话 "the tab is likely backgrounded
   and occluded… bring the tab to the front of its window")。
   `osascript activate` 可能被 macOS 自动化权限卡死(30s 无响应)。
   **唯一可靠解法:请用户手动把 Chrome 切到最前**,然后先用
   `real_click` + mousedown 监听器验证事件真到达页面(down>0)再批量跑。
   诊断口诀:`evaluate` 活着 ≠ 真实输入活着,两者通道独立。

补发后的账目修补:`mark_sent` 回读可能撞上飞书最终一致性延迟(拿到旧值
「待发送」),此时**招呼已发出** —— 不要重发,事后从 `hunter_state.greeted`
拿真实时间戳,隔几秒重试 `mark_sent` 即可。补发入口统一用
`scripts/replay.py --city <城市>`,它会自动跳过已发/已沟通的行。

## 🔴 技术底座:点击一律用 `real-click`,不要用 `click`

| 命令 | 底层 | `isTrusted` |
|---|---|---|
| `bridge.py click-css` / webbridge 的 `click` | 合成 `el.click()` | `false` |
| **`bridge.py real-click`** | CDP `Input.dispatchMouseEvent`(moved→pressed→released + 坐标抖动) | **`true`** |

2026-09-11 对照实验坐实(同一元素、同一监听、唯一变量是点击方式)。
`isTrusted=false` 是仿冒行为最容易识别的特征,**重构时不要把 `real-click` 换回 `click`**。
详见 `references/real-click-cdp.md`。

### 14. 🔴 沟通板块必须「未读优先」——别拿 --index 扫历史把未读搅了(2026-09-15 用户纠错)

2026-09-15 事故:进沟通板块后没先看「未读」tab,直接按序号 `collect --index`
扫历史会话。采集途中 scan 已警告 `未读 tab=4 > 角标和=0`(未读在渲染窗口外),
仍继续点 —— **点开会话=清角标**,一批 HR 未读消息的标记被我搅掉,用户指出
「原先有 5 条未读,你一顿点完就没了」。补救靠 `scan --focus-unread` 重切未读
tab 才找回来。

**规矩(与智联同款处理逻辑,每次进沟通板块固定顺序)**:
1. **先** `chat.py scan --focus-unread`(点「未读」tab 收窄)→ `chat.py collect`
   (不带 --index,只采红角标会话)——HR 的新消息永远第一批处理;
2. 未读清零后,才轮到历史会话(用 --index 逐个补,或 reply --drafts 定点);
3. 途中任何时候 scan 出现 `tab>角标和` 警告 = 立即停手先 focus-unread,
   不是「可忽略的提示」;
4. 点会话会使其按活跃度重排 + 清角标:**跨命令的列表序号不可复用**,
   定位一律按名字滚动扫描(虚拟列表,scrollTop 归零起步向下扫)。

---

## 第 0 步:启动向导(每次运行先做;2026-09-13 v2)

**目标:开局一次问完,之后全自动。** 不要边跑边问。

```bash
python3 scripts/setup.py show        # 配置齐全 → 复述摘要,用户确认即跳到第 1 步
python3 scripts/setup.py questions   # 配置不全 → 打印标准问题清单,照着一次问完
```

配置不全时,按 `questions` 的 7 项一次问完用户,然后落盘 + 校验:

```bash
python3 scripts/setup.py init \
  --storage board --resume-source boss_online \
  --words "AI产品经理" --cities "苏州,南京" \
  --match "AI|人工智能,产品" --exclude "兼职,实习" \
  --greet-mode dry_run --after-greet auto_reply --reply-send auto \
  --daily-greeting 150 --persona-json /tmp/persona.json
python3 scripts/setup.py check       # exit 1 = 有硬错误,修好再放行
```

要点:

- **人设档案**(job-persona skill,真源 `~/.job-persona/profile.json`):称呼/背景/年限/技能/亮点/期望/在职状态/语气/
  3~5 条本人回复示例/常见问答/禁区。用户给素材,Agent 整理成 JSON 再 `--persona-json` 落盘。
  档案不全也能跑,但自动回复退化为模板(输出会明示「模板兜底」)。
- **简历**:选了 `boss_online` → 进入流程后跑 `python3 scripts/resume.py fetch`
  (首次先 `probe` 勘测,见「简历模块」一节);`local` 直接 `--resume-file` 读入。
  简历到手后,**先据简历给用户提议一组 match/exclude 词**,用户确认再落 `--match/--exclude`。
- **切换存储后端要提醒**:历史记录留在旧后端,不自动迁移,用户确认后再切。
- `greet_mode` 从 dry_run 切 `button_only` 仍需用户在对话里明确同意一次,
  setup.py 只记录不等于授权(铁律不变)。

配置摘要里 `search` 段有值时,第 2 步建队列直接用 `config.json → search`,
不用重新问关键词/城市。

## 第 1 步:体检与登录闸门(每次运行必做)

### 1.1 环境体检

```bash
python3 scripts/bridge.py status                # daemon 地址与连通性
~/.kimi-webbridge/bin/kimi-webbridge status     # 要看到 "extension_connected":true
```

### 1.2 登录闸门 🔴(不可跳过)

**BOSS 未登录时整个 skill 等于不可用**,而且不是"少点信息"那么轻:
薪资被遮蔽成 `**-**元`、JD 只给开头、**「立即沟通」按钮根本不存在**。
所以每次运行都必须先过这道闸门。

```bash
python3 scripts/wait_login.py
```

它会自动完成这套动作:

1. 先探一次页面 —— **已登录直接放行**,不会多此一举弹登录页
2. 未登录 → 用 **CDP 真实点击** `.header-login-btn`(页面上没有该按钮时导航到 `/web/user/`)
3. 打印提示,请用户在弹出来的浏览器窗口里完成登录
4. 每 6 秒轮询一次登录态,**同时盯风控词**(登录页本身也可能是限制页)
5. 检测到登录 → 自动回到职位列表页 → 返回 0 让主流程继续

| 退出码 | 含义 | 该做什么 |
|---|---|---|
| `0` | 已登录 | 继续下一步 |
| `1` | 等待超时 | **明确告诉用户"还没检测到登录"**,登录后重跑即可。**不要假装已登录往下走** |
| `2` | 命中风控/封禁 | 立即停止,要用户人工确认账号状态,别在这个页面上继续操作 |
| `3` | 环境错误 | 查 daemon / 扩展连接 |

可选参数:`--timeout 900`(默认 600)、`--poll 6`、`--open`(强制先开登录窗口)、
`--no-open`(只检测不弹窗,适合窗口已经开着的时候)、`--back-to ""`(登录后停在原地)。

**登录判据**(2026-09-11 实测校准,别自己另发明一套):

- **主判据**:`.user-nav` 内不含「登录/注册」
- **必须叠加**:URL 不是 `/web/user/`、也不含 `login`
  —— 登录页本身**没有** `.user-nav`,只看主判据会把登录页误判成"已登录"直接放行

**铁律**:

- **绝不代填账号密码,绝不尝试绕过验证码/滑块**
- 登录后若重定向又回到登录页,说明没登录成功 —— **不要反复重试**,重试会被风控记一笔
- 提示用户时把话说明白:「请在浏览器里完成登录(**微信扫码 或 验证码登录**),不要关闭那个标签页,登录完成后流程会自动继续」

### 1.3 登录后的风控复检

```bash
python3 scripts/bridge.py nav "https://www.zhipin.com/web/geek/jobs"
python3 scripts/bridge.py text > /tmp/boss-text.txt
python3 scripts/guard.py check-page --url "$(python3 scripts/bridge.py url)" --text-file /tmp/boss-text.txt
```

`check-page` 返回 `verdict`:

| verdict | 含义 | 动作 |
|---|---|---|
| `ok` | 正常 | 继续 |
| `offline` | 未登录 | 回到 1.2 走登录闸门。**不要尝试自动登录** |
| `security` | 命中安全验证 | 停止。交还浏览器让用户完成验证 |
| `ban` | 命中封禁/限制字样 | **立即停止并明确告知用户**。确认账号状态正常前不要再跑 |

> ⚠️ 给 `check-page` 的文本必须用 `bridge.py text` 的**默认输出**(已剥掉职位详情面板和 script)。
> 千万不要把 `--include-detail` 的文本拿去跑风控检测:未登录时页面同时含"登录/注册"和
> 完整职位描述原文,而金融/pos机类 JD 里正常会出现"冻结""封禁"这类词,必然误报封号。

## 第 2 步:启动闸门与队列

```bash
# 时段 + 当日额度总闸门
python3 scripts/guard.py gate

# 构建「关键词 × 城市」队列(城市名必须在 373 城表里,否则会报出来)
# 2026-09-13 v2:config.json → search 段有值时直接从这里读,不用每次重新给
python3 scripts/hunter_state.py queue --words "前端开发,Python" --cities "北京,上海,杭州" --match "Vue,React"
```

`queue` 返回 `skipped` 非空时要**明确告诉用户**哪些城市名没认出来,不能静默跳过。

然后启动(带断点续跑):

```bash
python3 scripts/hunter_state.py start --greet-mode dry_run --session-min 90
```

- 默认 `--greet-mode dry_run`:只筛选 + 生成话术写表,**不发送**
- 配置指纹(关键词×城市组合 + 命中词)一致时自动从断点继续,不浪费当日额度重扫老卡片
- 想从头跑:加 `--fresh`

## 第 3 步:逐个城市采集

对队列里的每个城市,循环做下面这组动作。**每一步之前都要过对应闸门。**

```
对每个 任务 = queue[index]:
  a. 导航前守卫
     bridge.py tab-jobs                  先显式选中列表页(不要用 tab zhipin.com,见下方 ⚠️)
     guard.py check-page(当前URL+文本)   命中 security/ban → 整轮停
     guard.py delay nav                   随机等 8~15 秒
     然后 bridge.py nav 到
       https://www.zhipin.com/web/geek/jobs?query=<词>&city=<编码>

  b. 等列表就绪:li.job-card-box 出现,或文本含「没有找到相关职位」→ 跳过该城市

  c. 滚动加载 + 读卡片
     ⚠️ 列表是**无限滚动、没有分页控件**,不要找"下一页"按钮(见 boss-geek.md 第一节)
     bridge.py scroll-load --target <目标卡数>
       内部分小步(300~900px)+ 随机间隔(0.7~1.6s),不是一步到底
       到底判据 = **贴到真实底部** 且 连续 3 轮「不涨卡 + loading 不亮」
       ⚠️ 判到底前必须先 window.scrollTo(0, scrollHeight) 补一次贴底 ——
          BOSS 的懒加载靠 IntersectionObserver,停在 90% 处永远触发不了下一批
     🔴 **`at_bottom` 必须是 true 才算这个城市采完**。
        为 false = 轮数用尽提前退出,**不是采完**,别把"没报错"当成"采完了"
     ⚠️ 每多加载一张卡都算浏览额度,必须计入 guard.py count cards

     📌 想知道这个列表**实际**有多少张卡(而不是"我们采到了多少"):
        `bridge.py scroll-probe` 会一路滚到底并报出真实总数。
        2026-09-11 就是靠它对上账:干跑自报 150 张,实测总量 **300 张** ——
        旧判据在 150 张处误报 at_bottom,整整漏了一半岗位。

  d. 筛选(标题层面,廉价预筛)
     bridge.py jobs --json > /tmp/jobs.json
     filter.py --jobs /tmp/jobs.json \
       --match "AI|人工智能|大模型,产品经理|产品运营|产品助理" \
       --exclude "兼职,实习,数据标注,训练师"
       `,` = 且,`|` = 或;匹配**不分大小写**(AI/ai/Ai 三种写法都存在,只按大写会漏三成)
       时薪/日薪岗(元/时、元/天)无条件剔除 —— 标题常不写"兼职",靠计薪方式识别
       输出带 `match_hits`,人工复核筛选准不准时看这一列

  e. 逐条确认 + **补采 JD 正文与工作地址**
     卡片上**只有**「区域」(如「徐州·鼓楼区·和信广场」),**没有** JD 正文,也拿不到街道/楼栋;
     完整信息都在右侧详情面板里。预筛命中的每条都要点开读一次 —— 这一步已固化成脚本:

       python3 scripts/enrich.py --jobs /tmp/jobs.json \
         --match "AI|人工智能|大模型|智能体,产品" \
         --exclude "兼职,实习,数据标注,训练师,标注" \
         --out /tmp/enriched.json

     它做的事:按 DOM 序号升序逐条 `card-click` → 读 `detail` → 用
     `boss_parse.same_job()` 核对面板标题和卡片标题是否一致 →
     补上 `jd` / `address` / `detail_title` / `detail_salary` / `verified`。
     每条都自动 `guard.count("cards")` + `guard.human_delay("card")`,额度超了会停下报错。

     🔴 **`verified:false` 的记录不能当成采集成功** —— 面板没切过去,取到的 JD 是别人的。
        脚本会把它列在末尾并要求人工复核,别静默丢掉也别静默收下。

     **去重(省浏览额度)**:点开前先查 `hunter_state` 的 `seen`,
        「公司|岗位」已处理过就**直接跳过、不点、不记额度**;
        核对通过才 `mark_seen` 记账(存疑的不记,免得挡住下次重采)。
        跳过几条会在日志里明说,不能静默少采。要强制重采加 `--force`。
        输出里带 `skipped_seen:true` 的记录**写飞书前必须滤掉** —— 它没有 JD。

     🔴 **点卡片必须用 `card-click`(enrich.py 内部已用),不要改成 `real-click "li.job-card-box"`**:
        卡片正中心压在标题链接 `a.job-name` 上,点它是**整页跳到职位详情**,
        列表页连同已加载的几百张卡一起没了。`card-click` 默认取 fx=0.55/fy=0.85
        (footer 空白中段),避开了标题链接和 tag-list(点标签会触发"按标签筛选")。

     确认命中 → 写入飞书表(见第 4 步)→ 需要打招呼则走 greeting-playbook
     每张卡:guard.py count cards   超额 → 收工
             guard.py delay card   长尾间隔
            每 15~25 张休息 20~40 秒(guard.py delay rest)
            滚动时偶尔回滚一截(更接近真人翻找)

  f. 采完判定:scroll-load 返回 at_bottom=true → 换下一个城市
     hunter_state.py advance --index <下一个>

  g. 每轮循环开头都复检:登录态 / 安全验证 / 封禁字样 / 是否还在列表页
```

### 🔴 每个阶段开头先 `bridge.py tab-jobs`(不要用 `tab zhipin.com`)

会话的"当前标签页"是全局的。2026-09-11 踩到两次,病根是同一个 ——
**`find_tab` 的 `url` 参数只认域名、忽略路径,而且同一域名下多个标签页时会在它们之间来回交替**:

| 现象 | 实测 |
|---|---|
| 干跑时另开了飞书标签页 | 之后所有 `evaluate` 都打到飞书页 → 采集读到 **0 张卡却不报错** |
| 同时开着列表页 + 聊天页 | `tab zhipin.com` 连调 5 次:chat → jobs → chat → jobs → chat,**一半概率选错** |
| 想按路径精确选 | `tab "/web/geek/jobs"` / `tab "geek/jobs"` 一律报 `no tab matching` —— 路径不管用 |

**规矩**:

- 选**列表页**用 `bridge.py tab-jobs`(内部用域名选、用 `/web/geek/jobs` 回读校验,
  不对就重试到对为止);选聊天页用 `bridge.py tab-chat`。**不要手写 `tab zhipin.com`**
- `greet.py` / `enrich.py` 已经自己调 `select_known_tab()` 选页,**不依赖调用方**
- 任何时候看到 **"列表页读到 0 张卡"**,先怀疑**选错了标签页**,不要一上来就以为掉线了
  —— 先用 `bridge.py status` 看清楚有几个 zhipin 标签页

### ⚠️ 落到飞书/数据库的文本必须先折兼容字形

BOSS 的反爬字体不只用在薪资上,JD 正文里的「人工」「应用」实际存的是
**康熙部首** `⼯`(U+2F2F)、`⽤`(U+2F64) —— 字形几乎一样,码位完全不同。
直接写进飞书,肉眼看是对的,但**搜索和复制都搜不到**。

所有文本字段(岗位/公司/JD/地址)统一过 `boss_parse.fold_compat()`,
已在 `fetch_jobs()` / `fetch_detail()` 内部自动完成,不用手写。
注意**不要**整段上 `NFKC`:那会把中文全角标点「,」「()」压成半角,排版全乱。

**真人缺席感知**:`guard.py idle_state <最后一次真实输入的时间戳ms>` 返回
`normal | slow | pause`。`slow` 时所有间隔 ×2,`pause` 时暂停并提示用户动一下鼠标。

## 第 4 步:写记录(store.py,board/飞书/Excel 三选一)

2026-09-13 v3 起,默认后端是 **board**(项目级 `job-board` skill):
记录写统一总账 `~/.job-board/records.json`,**每次写入自动重渲染**
`看板数据/求职看板.html`(只读视图,双击打开;发起任务/改配置永远走对话,不在看板上)。
后端由 `config.json → storage.mode` 决定(`board` 默认 | `feishu` | `excel`),
三个后端的查重、状态回写、「一会话一行」、消息单元格累积更新语义一致。
脚本侧已迁移(pipeline/chat/replay),**自己写代码时也用 store,不要直接调 feishu.py**。

```bash
python3 scripts/store.py mode        # 当前后端
python3 scripts/store.py selfcheck   # 连通性 + 行数
```

- **board 模式专属**:① 阶段机(discovered→greeted→replied→…,定义在
  job-board 的 `schema.md`);`intent` 及以后只由用户口述推进,Agent 调
  `board.py api update_stage … "by_user":true`;② 浏览器锁:写屏幕阶段
  (pipeline/greet/replay/reply)必须持有,`store.browser_lock_acquire/release`
  已接入,读操作(扫描/监控)不需要锁;③ 跨 skill 只登记
  `config.json → board.path` 一处,搬家改它。
- excel 模式:文件 `~/.boss-job-hunter/BOSS求职记录.xlsx`,需要 openpyxl;
  写后回读断言 store.py 已内置。
- feishu 模式:见下方「飞书专属」。

**以下飞书专属内容仅 `storage.mode=feishu` 时适用。**

用 `lark-cli`(连接器提供的 `lark-base` 能力底层就是它)。**已建好的表**:

| 项 | 值 |
|---|---|
| base_token / table_id | 一律以 `config.json` 的 feishu 段为准(凭据不写死在文档/代码) |
| 表名 | 岗位清单(在 Base「BOSS求职记录」内) |
| 打开链接 | `https://my.feishu.cn/base/<base_token>` |

> 这些值也落在 `config.json`,优先读文件而不是把 token 硬编码到别处。

### 字段与写入格式

**列的显示顺序(视图 `vewyizvXJK`「表格」)必须按这个排** —— 从"是什么岗"读到"怎么处理":

```
岗位 → 公司 → 薪资 → 城市 → 地址 → 匹配理由 → JD链接 → 职位描述 → 话术 → 发送状态 → 发送时间 → 备注
```

⚠️ 新建字段默认**追加到最后一列**,位置会很难看(用户明确提过)。
新加字段后要显式排一次:

```bash
lark-cli base +view-set-visible-fields --as user --base-token "$B" --table-id "$T" \
  --view-id vewyizvXJK \
  --json '{"visible_fields":["岗位","公司","薪资","城市","地址","匹配理由","JD链接","职位描述","话术","发送状态","发送时间","备注"]}'
```

- 这个接口的 `visible_fields` **同时控制显示与顺序**;
- **`visible_fields` 里漏掉的字段会被隐藏**,所以必须把全部 12 个都列上,不能只写想调的那几个;
- 主字段「岗位」会被服务端强制放第一位;
- 先 `+view-list` 拿 view id(本表只有一个 grid 视图)。

| 字段 | 类型 | 写入值 |
|---|---|---|
| 岗位 | text | 岗位名(去掉薪资后缀) |
| 公司 | text | 公司名 |
| 薪资 | text | 卡片上的薪资文本 |
| 城市 | text | 任务城市 |
| **地址** | text | **详情面板「工作地址」全文**(如「徐州贾汪区徐州淮海环球港金座A」) |
| **职位描述** | text | **详情面板 JD 正文**(`p.desc`),已折过兼容字形 |
| 匹配理由 | text | 命中的关键词 |
| JD链接 | text(**style=url**) | 写裸 URL 即可,飞书会自动转成 `[url](url)` |
| 话术 | text | 生成好的打招呼内容 |
| 发送状态 | select | `未发送(干跑)` / `已发送` / `失败` / `已达上限` |
| 发送时间 | datetime | 字符串 `"YYYY-MM-DD HH:mm:ss"`;未发送留 null |
| 备注 | text | 人工填写列,**自动流程永不覆盖** |

**地址与职位描述怎么取**:卡片上只有「区域」(`.company-location`,如「徐州·鼓楼区·和信广场」),
拿不到街道/楼栋;完整地址和 JD 正文都在**右侧详情面板**(`.job-address-desc` / `p.desc`)。
第 3 步 e 的 `enrich.py` 已经把这套动作做完了,直接读 `/tmp/enriched.json` 的
`jd` / `address` 字段写表即可,不用自己点卡片。
⚠️ 只写 `verified:true` 的记录 —— `verified:false` 的 JD 可能是别人的。
⚠️ 同时滤掉 `skipped_seen:true` 的(已处理过,没有 JD)。

**写表前先清场**:换口径重写时,先把旧记录 `+record-delete --record-id ... --yes --record-id ...`
删干净再 `+record-batch-create`,否则新旧混在一张表里分不清哪条可信。
删之前**先把全部 `record_id` 抄下来**(`+record-list --format json` 的 `data.record_id_list`),
不要凭印象删。

⚠️ **公司名可能是省略号**:BOSS 列表 `.boss-name` 在 DOM 里就被截断(如「杭州阿尔飞思机器...」),
写进表很难看。全称在该公司页的「工商信息-企业名称」,公司页 URL 就是卡片上 `a.boss-info` 的 href。
`WebFetch` 能直接读(公开页,不吃浏览额度)。

新建这两个字段(表已存在时只需补 `+field-create`):

```bash
lark-cli base +field-create --as user --base-token "$B" --table-id "$T" \
  --json '{"name":"地址","type":"text"}'
lark-cli base +field-create --as user --base-token "$B" --table-id "$T" \
  --json '{"name":"职位描述","type":"text"}'
```

> JD 全文通常 200~900 字,飞书多行文本字段装得下,不用截断。嫌长可只写
> `boss_parse.jd_excerpt(jd)`(前 120 字),但**默认写全文** —— 筛选复核时全文才有用。

**写前先查重**:以飞书表为唯一总账,表里已有同一「公司+岗位」就跳过——不要靠本地缓存判断。

### ⚠️ 建表时的类型坑(已踩,勿重犯)

飞书多维表格**没有独立的 `url` 字段类型**。想要"可点击链接"字段,必须写成
`text` + `style.type="url"`:

```bash
# ✅ 正确
--json '{"name":"JD链接","type":"text","style":{"type":"url"}}'
# ❌ 错误:type 传 "url" 会被**静默降级**成普通 text,不报错,事后才发现
--json '{"name":"JD链接","type":"url"}'
```

`select` 类型同样注意:`{"name":"发送状态","type":"select","multiple":false,"options":[{"name":"未发送(干跑)"}]}`。
改字段类型前先 `+field-get` 读当前定义,`+field-update` 是 full PUT 语义(不是 patch)。

### 常用命令

```bash
export PATH="$HOME/.npm-global/bin:$PATH"
B="$(python3 -c 'import json;print(json.load(open("config.json"))["feishu"]["base_token"])')"
T="$(python3 -c 'import json;print(json.load(open("config.json"))["feishu"]["table_id"])')"

lark-cli base +field-list   --as user --base-token "$B" --table-id "$T"
lark-cli base +record-list  --as user --base-token "$B" --table-id "$T" \
  --limit 100 --format json        # ⚠️ 不是 --page-size(不认会直接报错)
lark-cli base +record-batch-create --as user --base-token "$B" --table-id "$T" \
  --json '{"fields":["岗位","公司",...],"rows":[[...]]}'   # 最多 200 行/次
lark-cli base +record-delete --as user --base-token "$B" --table-id "$T" \
  --record-id rec_xxx --record-id rec_yyy --yes            # --record-id 可重复,支持批删
```

⚠️ **`--format json` 的返回结构不是飞书原生 API 那套**:行数据在 `data.data`(二维数组),
列名在 `data.fields`,行 ID 在 `data.record_id_list` —— **三者按下标对齐**。
没有 `data.items`(照原生 API 的 `items` 写会解析到 0 条,还以为表是空的)。
默认不加 `--format` 会输出 Markdown 表格,想给程序吃必须显式 `--format json`。

**写入后必须回读**:`+record-list` 确认记录真的落表且字段没错位。
飞书删除/写入存在**同步延迟**,刚删完可能仍读到——用 `+table-get` 的 `records_count`
或隔几秒再读一次作为权威判断,不要因为一次回读不为空就重复写。

### ✅ 第 4 步收工自查(每条都要有证据,不能靠"应该没问题")

| # | 检查 | 怎么验 | 不通过就是没做完 |
|---|---|---|---|
| 1 | 采到的字段**都在表里** | 回读后断言 `地址` / `职位描述` **非空** | 只写了本地 JSON |
| 2 | **列顺序**对 | `+view-get-visible-fields` 回读,和上面定的顺序逐字比 | 新字段挂在最后一列 |
| 3 | 字段**没错位** | 回读时打印几行的「公司+岗位+薪资」,人工扫一眼 | 张冠李戴 |
| 4 | 旧记录**按口径清干净** | 回读总数 = 期望条数 | 新旧混表 |

> 回读别只看 `ok:true`。`ok:true` 只说明**请求成功**,不说明**数据对了**——
> 2026-09-11 就是"写入成功 + 表里字段全空"同时成立。

注:表里有新字段时,顺序检查这一条**每次都要做**,因为字段可能被别处新建后追到末尾。

鉴权:用户令牌失效时走设备授权——
`lark-cli auth login --no-wait --json --domain base,sheets`,把**完整 JSON**(含 `device_code`)
落盘,链接给用户,用户确认后 `lark-cli auth login --device-code <device_code>` 收尾。
`--device-code` 要的是 `device_code` 字段,**不是** `user_code`;设备码 **10 分钟**过期。

## 第 5 步:打招呼(写操作,**独立闸门**)

> ⚠️ 这一步会**真实给 HR 发消息**。在 `config.json` 的 `mode` 为 `dry_run` 时**跳过整步**。

### 5.1 先认清一个硬事实:招呼语不能逐条定制

2026-09-11 实测:「立即沟通」点下去的**瞬间就把招呼语发出去了**,不是打开输入框。
发出的内容是你账号里**预设的那一条**(在【消息通知-设置招呼语】页面配置,全局一条),
点完之后才弹 `.greet-boss-dialog` 事后确认框告诉你"已向BOSS发送消息"。

**BOSS 不提供「点按钮 + 自定义内容」这个组合。** 于是只有两条路:

| 路径 | 动作 | 每个岗位的消息数 | 内容可控性 |
|---|---|---|---|
| **A. 只点沟通** | 点 `a.op-btn-chat` | 1 条 | ✗ 只能是你预设的那条 |
| **B. 沟通 + 补话术** | 点沟通 → 点「继续沟通」进聊天窗 → 写字 → 发送 | **2 条** | ✓ 第 2 条可定制 |

`config.json` 的 `greet_mode` 控制走哪条(默认 `button_only`)。

**不要把 A 说成"发了定制话术"** —— 那一条的内容不由本 skill 决定。
也不要默认选 B:它每岗位发两条、且第 1 条仍不可控,消息量翻倍。

### 5.2 路径 A:只点「立即沟通」 —— 用 `greet.py`,不要手点

手点这条链路会出错(见「已犯过的错」5、6 条),所以**固化成脚本**:

```bash
# 1) 侦察:逐个选中卡片、核对标题、报出按钮能不能发 —— 不点任何按钮
python3 scripts/greet.py --rows /tmp/greet_targets.json

# 2) 真发(要求状态里 greetMode=auto;切 auto 必须用户单独明确说过一次)
python3 scripts/greet.py --rows /tmp/greet_targets.json --send \
    --report /tmp/greet_report.json          # 加 --max 1 = 只发头一条试水
```

`--rows` 格式:`[{"company":"熵盾科技","title":"ai产品经理"}, ...]`

脚本对每个岗位做这六件事(顺序不能乱):

1. 在**已加载**的列表里定位那张卡(不重新搜索、不滚动加载,不额外烧额度)
   ⚠️ **每条点击前都要重新定位一次**。实测:发完招呼 BOSS 会把该岗位从列表刷掉、
   列表**重取首屏**(75 张 → 15 张),开跑时算好的序号**全体失效**,
   沿用就会崩在 `querySelectorAll("li.job-card-box")[56]` 上(元素不存在)。
   `fetch_jobs()` 只是读 DOM,不消耗浏览额度,所以每条重读一遍是免费的。
2. 点卡片 → 读右侧详情面板 → **`same_job()` 核对标题一致**
   —— 不一致就放弃这条,绝不对着"别人的岗位"点沟通
3. 读 `a.op-btn-chat` 文案:**「立即沟通」才发**;**「继续沟通」= 已沟通过 → 跳过**
4. 点它 → 等 2 秒 → **必须**出现 `.greet-boss-dialog` 且 h3 为「已向BOSS发送消息」。
   没有这个弹窗**不算发送成功** —— 不凭点击返回的 `ok` 记账
5. 关弹窗 = 点**「留在此页」**(class 是 `a.cancel-btn`)→ 留在列表页 → 换下一个目标。
   **按文案点,不按 class**(class 会随改版变;按文案找天然不会点错)。
   **绝不点「继续沟通」**(class 是 `a.sure-btn`)= 路径 B + 跳走列表页
6. 记 `greeted` + `greets` 计数,睡 45~120 秒再做下一个

> 弹窗底部实测就两个按钮(`greet_sent*.json` 里的 `dialog_footer` 记的就是它俩):
> **`['留在此页', '继续沟通']`**。整个路径 A 的闭环就是:
> **点「立即沟通」→ 点「留在此页」→ 下一个目标**,全程不离开列表页。

排障时单条手点长这样(**注意 `real-click` 那一下就是真发**):

```bash
# 前置:详情面板已选中目标岗位(用 card-click 选中,不要用 real-click "li.job-card-box")
python3 scripts/bridge.py eval '(()=>{const b=document.querySelector("a.op-btn-chat");return b?b.innerText:"NO_BTN"})()'  # 只读
python3 scripts/bridge.py real-click "a.op-btn-chat"     # ← 真发!点前先确认上一步读到的文案
sleep 2
python3 scripts/bridge.py eval '(()=>{const d=document.querySelector(".greet-boss-dialog");return d?d.querySelector("h3").innerText:"NO_DIALOG"})()'
# 期望:"已向BOSS发送消息"
python3 scripts/bridge.py real-click ".greet-boss-footer a.cancel-btn"   # 留在本页
```

**判据**:`.greet-boss-dialog h3` 文本为「已向BOSS发送消息」= 发送成功。
没有出现这个弹窗就**不算发送成功**,不要凭按钮点击返回 `ok` 就记账。
**独立复核**(更硬):去 `/web/geek/chat` 看会话列表,`chat-last` 里我方消息状态应为「送达」。

### 5.3 路径 B:补一条定制话术

```bash
# 在弹窗上点「继续沟通」→ 整页跳转 /web/geek/chat
python3 scripts/bridge.py real-click ".greet-boss-footer a.sure-btn"
sleep 3
python3 scripts/bridge.py url          # 期望 https://www.zhipin.com/web/geek/chat
# 写话术(真实聚焦 + CDP insertText;fill 和 innerText 都无效)
python3 scripts/bridge.py type-text ".chat-input" --text "<话术>"
# 复核发送按钮已解禁(无 disabled),再点
python3 scripts/bridge.py eval '(()=>{const b=document.querySelector(".btn-send");return "disabled="+b.className.includes("disabled")})()'
python3 scripts/bridge.py real-click "button.btn-send"
sleep 2
# 权威验证:读送达状态
python3 scripts/bridge.py chat-last --limit 2
```

**判据**:`chat-last` 返回的**最后一条我方消息** `status` 为「送达」。
它从 `li.message-item.item-myself` 上的 `i.message-status.status-delivery` 读出。

⚠️ **必须按 `i.message-status` 过滤**:「你与该职位竞争者PK情况」系统卡片
也伪装成 `li.message-item.item-friend` 混在列表里却没有状态节点,
不过滤会把系统卡片当成已发消息、**误判发送成功**。

### 5.4 按路径记账

| 路径 | 本 skill 记 1 次 | 备注 |
|---|---|---|
| A | ✓ | 每日打招呼上限按这个计数 |
| B | ✓(但日志里注明实发 2 条) | 平台侧计的是 2 条,别自己骗自己 |

发送成功后再更新飞书表对应行的「发送状态」与「发送时间」。
**发送失败的行必须留 `失败` 并在备注写原因**,不要静默跳过。

## 🔴 硬闸门(不可绕过,数值可配置但不要随意调大)

| 闸门 | 默认值 | 说明 |
|---|---|---|
| 每日浏览卡片 | 400(硬顶 **800**) | 超硬顶自动压下,并在日志里明示 |
| 每日打招呼 | **10** | **独立计数**,不与浏览额度共用 |
| 禁跑时段 | 0:00~7:00 | 正常人在睡觉 |
| 单会话时长 | 45~90 分钟 | 到点收工 |
| 打招呼间隔 | 45~120 秒长尾 | 远长于浏览间隔 |
| 真人缺席 | 10 分钟降速 / 20 分钟暂停 | |
| 跳页连续失败 | 4 次 | 第 5 次保护性暂停 |

**命中 `security` 或 `ban` 一律整轮停,包括正在进行的浏览任务。**
硬跑会把临时限制升级成永久封号。

## 简历模块 `resume.py`(2026-09-13 v2)

`config.json → resume.source` 决定简历来源(`none` | `local` | `boss_online`)。
简历全文落 job-persona 档案的 `resume_text`(`~/.job-persona/profile.json`),三处用:① 启动向导据简历提议匹配词;
② 候选岗位的人岗匹配复核(Agent 判断,写「匹配理由」);③ 自动回复的人设上下文。

```bash
python3 scripts/resume.py probe   # 首次:只读勘测页面结构(见 references/boss-resume.md)
python3 scripts/resume.py fetch   # 抓取全文 → profile.json.resume_text
```

- **全程只读**:不点击、不编辑在线简历、不计浏览额度。
- 结构未勘测前必须先 `probe`;命中分段标题 <2 个 = 结构不符,停,不硬抓。
- `local` 来源在向导里用 `setup.py init --resume-file <txt/md>` 读入(pdf 先转文本)。

## 第 6 步:一条龙流水线 `pipeline.py`(用户 2026-09-11 指定)

用户原话:"**在筛选之后进行搜索,出现职位列表。只要滑动触发了符合的岗位名称,
就点击进去查看职位描述并进行采集,接着进行沟通。将这一套动作全部做完。**
每点击一个卡片进入职位描述,就采集记录进飞书,然后打招呼。"

即:**滑一批 → 命中一条 → 就地点开采集 → 立即写飞书 → 立即打招呼 → 继续滑**。
不是"先采完 300 张再统一发"的旧两段式。

    python3 scripts/pipeline.py --url "<搜索页URL>" \
        --match "AI|人工智能|大模型|智能体,产品经理|产品运营|产品助理" \
        --exclude "兼职,实习,数据标注,训练师,销售,客服" \
        --send --max 4 --out /tmp/pipe.json

规则(脚本已固化,不要绕过):

| 环节 | 规矩 |
|---|---|
| 点开前 | `_reveal` 把卡滚进视口(`instant`,见错误 9);每次重新 `fetch_jobs()` 定位 |
| 核对 | 详情面板 `same_job()` 核不过 = 别人的 JD,**既不采也不发**(detail_mismatch) |
| 写表 | 核对通过**立刻** `feishu.create_row()`(`发送状态=待发送`);**写失败就不打招呼**(铁律 2,断账的消息发出去没处对账);写前先 `find_by_key` 查重(错误 11) |
| 打招呼 | 只「立即沟通」→「留在此页」(5.2 路径 A);发成功后 `mark_sent()` 回写 `已发送`+时间 |
| 额度 | 每张点开的卡都记浏览额度;滑动加载也记账;`--max N` 到量收工 |

城市口径从搜索 URL 的 `city=` 参数反查(boss_cities.json),不写死。

### 6.0 投递完成后的动作 `next_action`(2026-09-13 v2)

pipeline 的 summary 输出带 `next_action` 字段,由 `config.json → flow.after_greet` 决定:

| 值 | Agent 该做的 |
|---|---|
| `auto_reply` | 不问用户,直接进第 7 步:`chat.py scan → collect → prepare → 拟稿 → reply --drafts` |
| `ask`(默认) | 问用户一次:「今天投递任务已完成,要切到自动回复吗?」答是再进第 7 步 |
| `done` | 收工汇报 |
| `hold_risk_stop` | 命中风控停的轮次 —— 不接回复,先报告账号状态 |

`flow.reply_send=auto`(用户 2026-09-13 拍板)时回复拟好直接 `--send`;
`confirm` 时每批先给用户过目。高风险话题(薪资/offer/违约/索简历联系方式)两种模式都留「待人工」。

### 6.1 多城市验证循环(用户 2026-09-12 指定)

用户原话:"**继续以苏州验证,然后南京,直到链路跟我之前说的一致为止。**"

「链路一致」的验收标准(每一环都要对上,少一环就不算过):

1. 搜索(词 × 城市码)出现列表 → 滑动触发加载;
2. 岗位标题命中 → 点开卡片 → `same_job` 核对(核不过跳过,不发不采);
3. 核过 → 采集 JD/地址 → **立即写飞书**(`发送状态=待发送`,写前查重);
4. 立即打招呼(路径 A:立即沟通 → 留在此页)→ 发成功回写 `已发送`+时间;
5. 每张点开的卡都记浏览额度;城市队列按 苏州(101190400)→ 南京(101190100)顺序。

**跑完每个城市必须做的对账**(证据贴进报告,不靠"应该没问题"):

| 对账项 | 证据 |
|---|---|
| 处理数 = 采集数 + 跳过数 | 流水线输出 `processed / collected / stop_reason` |
| 飞书新行数 = 采集数 | `feishu.py` `_rows_as_dicts` 回读,按城市过滤 |
| `已发送` 行数 = greeted 记录数 | 状态文件 `greeted` vs 飞书 `发送状态` |
| 无重复行 | 同 公司+岗位 只允许 1 行 |
| 额度对账 | `guard.py gate` 的 daily 数字与操作记录吻合 |

链路哪一环没对上就修哪一环(按「🔴 已犯过的错」的规矩改脚本 + 跑
`scripts/selftest.py` 全绿再继续),修完重跑该城市,直到验收表全绿。
打招呼额度是全城市共享的(每日重置) —— 当天额度被上一城用完时,
下一城只做「采集+写表」并如实报告,招呼顺延到次日额度,不要硬冲。

### 6.2 补发 `replay.py`(额度恢复/中断续发用)

表里已采集但没发出去的行(`待发送` / `未发送(干跑)`),**不要重跑
pipeline 重滚重筛** —— 采集已做过,用补发:

    python3 scripts/replay.py --city "南京" [--max N] [--out /tmp/r.json]

它会:从飞书总账按 城市+状态 反查 → 自动导航到该城市搜索列表(错误 13-1/2)
→ 逐条定位卡 → `same_job` 核对 → 「立即沟通」→ 弹窗验证 → 留在此页 → 回写。
自动跳过:已沟通过(按钮「继续沟通」→ 只补回写)、列表里找不到的卡
(可能已下架,保持原状态如实报告)。发送前跑风控复检与额度检查,
命中 security/ban 或额度满即整轮停。

## 第 7 步:沟通回复 `chat.py`(2026-09-12 新增,spec 见 `openspec/changes/boss-chat-reply/`)

投递结束后,HR 会回消息。这一步在沟通页(`/web/geek/chat`)识别「红色消息窗口」→
采集双方消息落飞书「沟通记录」表 → 按公司消息草拟回复 → 受控发送。

```bash
python3 scripts/chat.py scan              # 只读:红角标会话清单(零点击)
python3 scripts/chat.py collect [--max N] # 逐会话采集双方消息 → 写沟通记录表 → 草拟
python3 scripts/chat.py collect --index 0 # 强制按列表序号采集(补救已读角标消失的会话)
python3 scripts/chat.py prepare [--out f] # 待回复会话 → 上下文包(供 Agent 按人设拟稿)
python3 scripts/chat.py reply             # 干跑:打印「草拟」回复
python3 scripts/chat.py reply --drafts /tmp/drafts.json --send  # 发 Agent 拟的稿
python3 scripts/chat.py reply --send      # 真发表内「草拟」(发送按钮复核 + chat-last 送达验证)
```

### 7.0 人设化回复(2026-09-13 v2,让回复像求职者本人)

模板回复(旧 `draft_reply`)只是兜底。**正经链路**是 prepare 打包上下文 →
Agent 按人设档案拟稿 → `reply --drafts` 真发。

人设档案与拟稿规范已拆到 **job-persona skill**(2026-09-13 job-persona-skill):
档案唯一真源 `~/.job-persona/profile.json`(本 skill 的 `profile.py` 只是薄壳,
经 persona.py CLI 读写);**拟稿规则(语气准绳、禁区、风险词、高风险留人工)见
`../job-persona/references/reply-playbook.md`,拟稿前必读**,此处不再重复维护。

人设档案不全时 `prepare` 会明示「模板兜底」,此时回到 collect 的旧模板草拟。
**回复的语气准绳是 voice_samples**:用户给的真实例句比抽象形容词有用得多,
向导里至少要到 3 条。

### 判据与结构(全部勘测于 2026-09-12,权威记录在 `references/boss-chat.md`)

- **红色消息窗口** = 会话头像处的 `.notice-badge`(红底 `rgb(254,87,74)`,文本=未读数)。
  可用「未读(N)」tab 交叉验证;tab 计数 > 角标和 ⇒ 可能有未渲染会话,如实报告
- 消息正文取 `.message-content .text`;**PK 系统卡片按 `.message-card-wrap` 过滤**
- 聊天窗头部行序:HR姓名/公司/头衔/更多/职位名/薪资/城市/查看职位——职位名=薪资行上一行
- 工具条按钮:`发简历` `换电话` `换微信`(按钮交换路径,二级确认结构待有真实场景时勘测)

### 🔴 本步骤的专门规矩

1. **红角标是易逝的**:点开会话未读即清。采集中断过的会话用 `collect --index <序号>` 补,
   不要指望角标还在。
2. **回复范围闸门**:只回能与「岗位清单」对上号(公司+岗位)的会话;对不上的照采不回,
   `回复状态=未回复`。HR 主动找上门的会话(非投递触发)天然对不上,不会误回。
3. **高风险不自动回**:薪资谈判/offer 条款/违约金/索要简历联系方式 → `待人工`。
   简历/微信/手机号**只走消息窗口按钮**(`发简历`/`换电话`/`换微信`),不把联系方式打进聊天框。
4. **消息落账 = 一会话一行,「消息内容」单元格累积更新**(用户拍板),不另起新行;
   写后回读断言。
5. `reply --send` 前置:用户批准 + 发送按钮解禁复核 + `chat-last` 送达验证;长尾间隔
   复用打招呼的。无每日条数上限(用户 2026-09-12 拍板),平台提示达上限时以平台为准。
6. **evaluate 瞬态错误**:点击会话触发 SPA 重渲染瞬间,`evaluate` 可能报
   -32602 invalid params —— chat.py 已内置 3 次重试;自己写代码调 bridge 时也要带重试。

## 干跑模式(默认)

第一次运行**必须**用 `dry_run`:筛选和话术全部写进飞书表,但一条消息都不发。
用户看过表、确认筛选准且话术没问题之后,才依次切 `confirm` → `auto`。

**切到 `auto` 需要用户单独明确同意一次。** 不要因为"上次批准过"就自行切换。

## 参考文档

| 文件 | 什么时候读 |
|---|---|
| `references/risk-control.md` | 改任何风控数值或词表之前(**必读**) |
| `references/boss-geek.md` | 需要选择器、URL、城市编码时;BOSS 改版时只改这个文件 |
| `references/greeting-playbook.md` | 执行打招呼前(**必读**) |
| `references/real-click-cdp.md` | 需要真实鼠标事件、或要验证 `isTrusted` 时 |
| `references/boss-resume.md` | 使用/修改简历模块前(**必读**,含现场勘测流程) |
| `../job-board/SKILL.md` + `schema.md` | 写记录/推进阶段/接浏览器锁前(**必读**;统一总账与阶段机唯一真源) |

## 多平台编排约定(2026-09-13 v3,为猎聘/鱼泡预留)

**并行模型:读可并行,写必串行。** 真实点击/发送只送达前台可见标签页(见错误 12),
所以多平台采用「时间片轮转 + 浏览器锁」达到效果上的并行:

- **浏览器锁**:`~/.job-board/browser.lock`。写屏幕阶段(点卡/打招呼/发回复)
  必须持有;读阶段(消息扫描/监控)不需要锁,随时可穿插。
  pipeline / reply --send / replay 已接入(`store.browser_lock_acquire/release`)。
- **时间片轮转**(未来编排器实现,本轮仅约定):每 10~15 分钟一轮 —
  先扫所有平台消息(读,便宜),有新消息的平台优先「回复轮」,
  否则按队列做「采集轮」;一个平台一轮后放锁换下一家。
- **独立自动化窗口**:多平台并行时,在**同一个 Chrome 同一 Profile** 新开一个
  窗口专供自动化(扩展与登录态同 Profile 天然有效),拖到角落/副屏;
  你在其他窗口正常工作互不干扰。实施新平台时先做 30 秒验证:新窗口里
  `find_tab` + `evaluate` 读数通过再定型。
- 每平台独立:额度/风控词表/登录闸门/state,互不共享;一平台被封不连坐。

## 已知限制(不要假装能做)

- **不自动过验证码/滑块**。检测到就停,等人工。
- **不自动登录**。未登录时跑 `scripts/wait_login.py`:打开登录窗口 → 明确提示用户 →
  轮询等待 → 检测到登录才继续。**绝不代填账号密码,绝不尝试绕过验证码/滑块**。
  等待超时(退出码 1)时如实告诉用户"还没检测到登录",登录完成后重跑,不要假装已登录。
- **不投递简历附件**。当前版本只做打招呼,不含附件上传(聊天窗「发简历」按钮发的是账号预设附件,内容不可控)。
- **excel 模式的边界**:无飞书同步延迟(回读即时一致),但本地文件不能多端同时写
  (store.py 带文件锁);换电脑/换环境记录不跟着走,历史在 `~/.boss-job-hunter/` 下。
- **人设化回复依赖 profile.json**:档案不全时退化为模板回复并明示;
  简历页结构未现场勘测前,`resume.py fetch` 可能报「结构不符」—— 按
  `references/boss-resume.md` 的勘测流程走一次即可。
- **不做多账号**、不伪装指纹。
- **改不了招呼语内容**。点「立即沟通」发出的是账号预设的那一条,内容由 BOSS 的
  【消息通知-设置招呼语】决定。要发定制内容只能走第 5.3 节的路径 B(多一条消息、
  多一次整页跳转)。**不要把「点了按钮」汇报成「发了定制话术」。**
- **不知道平台侧每日主动沟通的精确上限**(BOSS 未公开)。所以本 skill 只按自己
  配置的硬闸门走(`config.json → limits.daily_greeting`,当前 150 —— **2026-09-12
  用户明确指令由 10 调到 150**;这是用户拍板的风险决策,数值来源要可追溯)。
  若中途出现「今日沟通次数已达上限」类提示,立即停并如实报告 —— 那说明平台侧
  上限比本地配置低,以平台为准,不要改配置硬冲。
- **支付/验证类弹窗一律不处理**。出现就停,交还人工。
- 同一 BOSS 账号不要与其他自动化工具(例如 `线索获取` 那个采集插件)同时运行,会互踢会话。
