# 鱼泡自动找工作(yupao-job-hunter)

> 项目级 skill,2026-09-14 建(yupao-hunter-v1,隶属 multi-platform-expansion 任务 4)。
> 结构对标 zhilian-job-hunter;事实唯一来源 = `references/yupao-survey-2026-09-13.md`
> (2026-09-13 实测勘测)+ `../../看板数据/多平台步骤登记.md` 鱼泡章(2026-09-14 更新)。
> **未勘测的页面结构不猜、不写死。**

## 这个 skill 干什么

在鱼泡直聘(yupao.com)上半自动找工作。鱼泡是**蓝领站**,白领供给实测(2026-09-14,
徐州):猎头顾问 ~10 个、产品运营 2-4 个、AI产品经理 0 —— 主打**猎头顾问**方向。
本期(v1)能力边界:

- ✅ **采集** `collect.py`:`/topic/{城市码}c0/?keywords=` → 零 class 卡片提取
  (薪资叶子节点向上找 `<a>`)→ 取 href `nav --same-tab` 详情页读 JD
  (nav 前探链接防 404 陷阱,落地核对 + 标题核对防张冠李戴)→ 入 job-board 总账
  (platform=yupao,stage=discovered),看板自动重渲染。
- ✅ **打招呼侦察** `greet.py probe`:只读打印详情页三按钮(发送简历/免费聊/
  拨打电话,容器 `#JobDetailBaseInfoBox .afif`,吸顶栏复刻已去重)。**不点**。
- ✅ **打招呼干跑预演** `greet.py dry`(2026-09-14,multi-platform-dryrun):
  对总账 discovered 且话术为空的岗位逐个导航详情页,**只读**断言
  `#JobDetailBaseInfoBox` 内按文本找「免费聊」存在 → 拟稿 → 落总账
  (发送状态=未发送(干跑),话术列存拟稿,事件记录)。
  **全程不点「发送简历」「免费聊」「拨打电话」任何一个。**
- ✅ **真发链路代码** `greet.py send`(2026-09-14,multi-platform-realsend):
  双闸门联锁(CLI send 子命令 + config `mode=real`),默认 dry_run 下
  **代码级拒绝真发**;授权切 real 后真发「免费聊」——**列表页锚定·同页往返**
  (见第 3 步末尾真发小节)。
- ✅ **聊天侦察** `chat.py scan`:只读列 `/chat/` 的 10 分类 Tab;空态如实报告,
  **不编造聊天窗选择器**(无 30 天联系人,会话项/输入框未渲染)。
- ❌ 暂缓(前置不满足):chat collect/prepare/reply —— **会话结构未实证**
  (账号无会话未渲染,选择器一个都没勘测),有会话后先 probe 勘测再立项,
  不猜选择器(spec 明文);「发送简历」按钮非目标(设计决定,不做)。
- ❌ 任何期都不做:「拨打电话」自动化(蓝领特色第三路径,直接打给招聘方)。

默认 `dry_run`:采集照跑照入账(dry_run 约束的是「发消息」,本期本来没有发送能力)。

## 依赖

1. kimi-webbridge daemon(`~/.kimi-webbridge/bin/kimi-webbridge start`);
   会话 = config.json `webbridge.session` = `yupao-job-hunter`。
   建设期/自测可临时覆盖:`YP_WB_SESSION=yupao-survey`(复用勘测登录态),
   正式跑不要带这个环境变量。
2. job-board skill(总账 + 浏览器锁,跨 skill 走 `board.py api` CLI 契约;
   路径只登记在 config.json `board.path`)。
3. job-persona skill(人设,下期 prepare 用;路径登记在 `persona.path`)。
4. 登录态:账号已在 Chrome 里登录鱼泡。本 skill 永不自动登录、不绕验证码。

## 🔴 已犯过的错 —— 每次运行都要自查,不许重犯

初始收录勘测期(2026-09-13)+ 建设期(2026-09-14)实踩的坑 + 从其他平台
继承的同构教训;新坑追加在末尾并注明日期。

### 1. class 和岗位 URL 日更级不稳定 —— 解析必须零 class 依赖(2026-09-14 实测)

09-13 勘测的卡片 class(`a.acbbe.acdbe` 等)09-14 实测**全部更换**;
岗位 URL 旧形态 `/zhaogong/{id}.html` **一天即失效**,新形态
`/zhaogong/{id}/{26位token}.html`。靠 class 的解析器一天就报废。
所以 `yp_parse.py`:
- **禁止出现任何混淆 class 字面量**(selftest 第 5 节有断言钉死);
- 岗位卡 = 含「元/月」或「元/日」(兼容「元/天」)的叶子节点向上 `closest('a')`;
- 岗位 ID = href 正则 `/zhaogong/(\d+)/`(新旧形态通吃)。
~~唯一例外是 `guard.py` 的登录判据 `p.adjdf`~~ —— 该例外 2026-09-15 也死了
(洗牌到「简历」按钮上,见教训 #12),登录判定已改为完全去 class 的
可见性判定。**现在全 skill 没有任何 class 依赖。**

### 2. 404 页 1~3 秒自动跳首页 —— nav 前先探链接,nav 后核对落地

勘测期 2 次 404 试错(`/user/message`、`/user/chat`)都被弹回首页,
白烧导航预算还多送一次首页加载。防线两道(collect.py 已内置):
- nav 详情页**前**:eval `yp_parse.link_probe_js(href)`,确认列表页里这个
  锚点还在(岗位可能刚下架);
- nav **后**:`yp_parse.detail_landed(cur_url, job_id)` 核对当前 URL 仍含
  岗位 ID;被弹回首页 = 掉坑,本条跳过不取 JD。

### 3. 卡片 target=_blank 强制新标签 —— 只许取 href 后 nav --same-tab

整卡即一个 `<a target="_blank">`(勘测实证),点卡必开新标签,标签数失控。
collect.py 全程**零点击**:取 href 后 `nav --same-tab`,读详情也一样。
「发送简历」「免费聊」「拨打电话」一律不点(点击后行为未实测)。

### 4. 「看一眼」不要用 real-click —— 它就是真实点击(继承)

`real-click` 走 CDP 发 isTrusted=true 的真实鼠标事件。读按钮在不在、文案
是什么,用 `eval` / `snap` / `page_text`,不要点。

### 5. find_tab 会在同域多标签间来回交替(继承 BOSS 2026-09-11 教训)

选页后**必须回读 `location.href` 核对**,不对就重试;别信 find_tab 的返回值。
列表读到 0 张卡时**先怀疑选错了标签页**,不是掉线 —— 但鱼泡要先排除
「没有找到相关职位」正常空态(蓝领站白领词经常 0 结果,不是故障)。

### 6. 写屏幕阶段必须持浏览器锁(继承)

详情页导航是写屏幕动作,先 `store.browser_lock_acquire()`,`finally` 里
release(collect.py 已内置,不要绕过它直接调 bridge 导航)。

### 7. 重试循环必须给「尝试」封顶,不是给「成功」封顶(继承智联 2026-09-14 教训)

详情取样每张卡最多试 1 次,匹配与否都推进;总数 `detail_samples_per_round`
封顶。不匹配不计次会把整个列表点一遍 —— 烧导航预算还刷风控画像。

### 8. 后台标签页事件被节流 —— 写屏幕前先 activate()(继承智联 2026-09-14 教训)

标签页在后台时 CDP 事件/懒加载被节流。collect 导航后先 `bridge.activate()`。

### 9. 蓝领站空态是常态 —— 0 结果 ≠ 故障(2026-09-14 供给实测)

「AI产品经理」徐州 0 结果、「猎头顾问」~10 个是**供给事实**,不是解析坏了。
collect 对「没有找到相关职位」空态如实报告并正常收尾(入账 0 条),
不当成失败;只有非空态的 0 卡才按「选错标签/风控/前端又改版」处理。

### 10. `.afif` 容器 class 果然又没了 —— 断言锚点只信 ID + 文本(2026-09-14 dry 实测)

干跑预演当天,详情页 `#JobDetailBaseInfoBox .afif` 的 `.afif` 已渲染不出
(再次印证「混淆 class 一天就换」),但 `#JobDetailBaseInfoBox` 这个 **ID 还在**。
greet.py dry 的断言因此设计为:首选 `.afif`,取不到就**退回 ID 容器内按文本
找「免费聊」**(span/a/button/div 叶子,≤6 字)——实测 3 条岗位全部走
box-fallback 兜底通过。登录判据同天也走了 structure 兜底(`p.adjdf` 失效)。
教训:鱼泡一切 class 都是耗材,任何新断言都按「ID/结构 + 文本」双锚点设计。

### 11. 关键词搜索页卡内没有直达动作 + h3 偶发慢渲染(2026-09-14 补勘测)

- 关键词搜索页 `/topic/{码}c0/?keywords=` 的卡片 **texts 全空于动作词**
  (8 卡逐卡查「免费聊/拨打电话/发送简历」全无)——勘测早期看到的卡内动作
  (`span.acdci.acdda`)是 **/zhaogong/ 分类列表页形态**专属,两种列表形态
  不能混用结论。投递必须进详情页(send 走同页往返)。
- 列表卡 h3 标题**偶发慢渲染**(抽卡时部分为空,稍后才补上)——列表内定位
  一律以 href `/zhaogong/{数字ID}` 为主,标题只作 same_job 兜底。
- 详见 `references/yupao-survey-2026-09-13.md` 末尾「补充勘测(2026-09-14)」。

### 12. 登录判据的 class 例外也死了 —— p.adjdf 洗牌到「简历」按钮上(2026-09-15 实测)

教训 #1 里唯一允许的 class 例外(登录判据 `p.adjdf`)当天实测报废:class
每日洗牌后 `adjdf` 落在「简历」按钮 DIV 上,旧逻辑会把用户名判成「简历」
(假阳性);同时未登录态的「登录注册后可以…」文案**常驻隐藏 DOM**,靠
textContent 永远能扫到,判未登录也会失灵。修复(guard.py,已实测):
- 登录判定完全去 class:header 内**可见**(getClientRects)「登录/注册」
  叶子 = 未登录;否则取可见、非锚点、2~8 字、排除导航词/城市切换组的
  叶子文本作用户名(via=visible-leaf);
- 可见性测试用 `getClientRects().length`(offsetParent 对 fixed 头会误判)。

### 13. 空态判定不能用 page_text(textContent+截断) —— 隐藏筛选面板吃满额度(2026-09-15 实测)

「AI产品经理」词真跑:页面明明白白写着「没有找到相关职位」,collect 却报
「0 卡且非空态」停轮。根因:`page_text` 取 textContent 且截 6000 字,鱼泡
搜索页**隐藏的**筛选面板/工种目录海量文本把前 6000 字占满,可见空态文案
被截掉。同轮还发现「产品运营」词整页只有一张「品牌推荐官」**推广卡** ——
DIV 结构(ant-spin-container),无 `<a>/zhaogong/{id}` 锚点,不可导航、
按红线不采集。修复(已实测):
- `bridge.visible_text()`(innerText,display:none 不进)专用于空态/提示
  文案判定;page_text 保留给风控词检查(隐藏文本也查,更保守);
- `yp_parse.promo_only()`:有薪资叶子 + 0 锚点卡 + 「暂无更多数据」到底
  → 认作良性「仅推广位」空态,不停轮。

### 14. 「免费聊」点击即发平台预设语,不跳 URL —— 判据必须是按钮态迁移(2026-09-15 试水实证)

首次真发试水:点击落地后 URL 原地不动(不跳 /chat/、不开新标签),原
URL 回读判据把**已成功发送**记成「失败」。人工核验聊天页:会话已建立、
平台预设语「您好，还在招人吗，期望跟您进一步沟通岗位内容~」[送达]。
与 BOSS「立即沟通」同款行为(点击即发账号/平台预设招呼语,拟稿话术列
只是我们的落账记录,不是实际发送内容)。修复(已改+实测):
- 强判据 = `READBACK_BTN_JS` 按钮态迁移「免费聊」→「继续聊」;
- URL `/chat/` 降为兜底;双不中才记失败;
- 「继续聊」同时也是「已沟通」的去重标记(找卡预检可用)。

### 15. kimi 后端 CDP 输入对「窗口内未激活」标签整段丢弃 —— 真发必须走 MCP 后端(2026-09-15 实证)

同一次试水先在 kimi 后端跑:real_click 三连事件发出、**页面零事件到达**
(带 document 捕获态监听实测,连 mousedown 都没有),聊天页零会话——
真没发出去,不是判据问题。根因:kimi 的 `cdp` 是 chrome.debugger 透传,
对**窗口内未激活**的标签输入被 Chrome 整段丢弃(与 MCP 阶段 G-发现
同一条 Chrome 行为);当时窗口内活动标签是 8742 助手页,鱼泡页在后台。
`find_tab` 只切会话读写指针**不改窗口内激活态**,cdp 也不认 tabId 参数,
kimi 侧无解。BOSS 之前真发没踩,纯属其标签恰好是窗口内活动标签。
对策:真发一律 `DSHJOB_WB_BACKEND=mcp-chrome`(专用后台窗口,标签随
窗口创建即激活,不抢用户焦点);跑前关掉 kimi 开的平台标签防被收养。
读取/采集不受影响(kimi 默认后端照用)。

## 技术底座

- **解析:零 class,结构 + 文本**。卡片锚点 = 薪资叶子文本(元/月|元/日|元/天)
  + `closest('a')`;ID 从 href 正则取;字段按卡内叶子文本的文档序拆
  (启发式,宁缺毋滥;详情核对才是防脏数据的最后一道闸)。
- **点击一律 `real-click`**(CDP 真实事件)—— 本期没有任何流程允许点业务按钮,
  real_click 只保留给将来获授权的版本。
- **节奏从严**:鱼泡风控画像未实测(勘测 8 次导航零风控不代表没有)。
  动作间隔 ≥20s 随机化、quiet hours 0:00~7:00 禁跑、单轮详情取样 ≤3、
  单轮卡片 ≤23(每页固定 23 卡)、单标签复用(nav --same-tab)。
  数值唯一真源 = config.json `limits`,guard.py 直接读。

## 第 0 步:体检(每次运行先做)

```bash
cd yupao-job-hunter   # 开发仓内为 dshjob/yupao-job-hunter
python3 scripts/selftest.py                 # 必须全绿(不依赖浏览器)
python3 scripts/bridge.py status            # daemon 连通 + 当前 session
python3 scripts/bridge.py session           # 正式跑应输出 yupao-job-hunter
```

## 第 1 步:登录闸门与熔断(不可跳过)

- 登录主判据:`p.adjdf`(右上角用户名,勘测实测);结构兜底 = header 内
  「消息」「简历」入口旁的短文本节点(class 日更级不稳定,判据自己也会失效)。
  **未登录 → 停下等用户人工登录**,不自动登录、不绕验证码
  (鱼泡登录为弹窗式,`#login-tel` 常驻 DOM,无独立登录页,人工完成)。
- 熔断词:URL 命中 `safe.` / `verify` / `intercept`,或文本命中
  `安全验证` / `滑块` / `拖动` 任一 → **立即停止一切浏览器动作,截图留证,报告用户**。
  collect/greet/chat 每个写屏幕动作前后自动跑(collect 里是 `circuit_check`)。

```bash
python3 scripts/guard.py gate               # 时段闸门
python3 scripts/bridge.py eval "$(python3 scripts/guard.py check-login-js)"
```

## 第 2 步:采集 `collect.py`

```bash
python3 scripts/collect.py                          # 不给 --kw 走多关键词轮换
python3 scripts/collect.py --kw 猎头顾问 --city 徐州 --details 2
```

链路:导航(单标签 + `activate()`)→ 熔断+登录闸门 → 持锁 → 零 class 卡片提取
(不滚动:每页固定 23 卡,无翻页/无限滚动)→ 详情取样(nav 前探链接防 404 陷阱
→ `nav --same-tab` → 落地核对 URL 含岗位 ID → 标题核对防张冠李戴,≤3 个,
每个导航间隔 ≥20s)→ 入总账(platform=yupao, stage=discovered;
查重 platform+公司+岗位)→ 看板自动重渲染 → 运行仪表推看板。全程零点击。

- `--details` 详情取样数,硬顶 = config `limits.detail_samples_per_round`(3)。
- `--no-nav` 已在搜索结果页时复用,不重新导航。
- **多关键词轮换**(multi-platform-realsend):不给 `--kw` 时词表解析 =
  config `search.words` 手动覆盖 > 人设 `persona.py keywords`(默认);
  词 1 候选队列全部终态(已发送/排除/连续 2 轮 0 新卡/额度尽)自动切词 2,
  轮换进度落 board meta(断点续跑),切词落 event;每条岗位落
  **「来源搜索词」**字段(greet send 按词取队列,防串词)。
- dry_run 也入账(与其他平台一致):发送状态记「未发送(干跑)」。
- 薪资月结/日结两形态都入账;日结岗位「匹配理由」里标注「日结」。

## 第 2.5 步:匹配打标(match-rules,人设定规则、平台只执行)

- **collect 落账时逐岗判定**(经 `persona.py match-eval`):通过/边缘/排除
  写入「匹配状态」列,命中规则写进「匹配理由」(`;匹配:原因` 追加,
  日结等原备注保留)。
- **投递只投「通过」**:greet dry / send 的目标都过滤匹配状态=通过;
  **边缘岗永不自动投**,send 每轮汇总边缘清单(公司/岗位/原因)报告用户,
  用户说「这岗投」(Agent set_job_fields 改为通过)或改词后重判。
- **改词即时生效**:用户说「把 X 加进匹配/排除」→ 写回人设 match_rules,
  下轮 collect/send 现读现判,四平台同规。
- **存量补判**:`collect.py --relabel` 免浏览器重判本平台已有记录
  (用落账时的岗位/薪资/公司/JD)。
- 判定语义/词表见 `../job-persona/SKILL.md`「匹配规则」节(唯一真源)。

## 第 3 步:打招呼侦察/干跑 `greet.py`(probe / dry,全程不点)

```bash
python3 scripts/greet.py probe                          # 侦察当前页(需已在详情页)
python3 scripts/greet.py probe --url https://www.yupao.com/zhaogong/<id>/<token>.html
python3 scripts/greet.py dry --max 3                    # 干跑预演(只读断言,不点)
```

`probe` 只读输出:详情页三按钮(按序 发送简历/免费聊/拨打电话,容器
`#JobDetailBaseInfoBox .afif`;吸顶栏 `#celling-fix-top .afif` 复刻已按文案去重)。
**不点**。真发「免费聊」要等:① 摸清点击后行为(跳 /chat/ or 弹窗)
② 用户对鱼泡明确说「可以真发」—— 不沿用其他平台授权。
「拨打电话」**永不自动化**。

`dry` 干跑预演(2026-09-14 实测 3/3 通过):对总账 yupao discovered 且
**话术为空**的岗位,逐个导航详情页 → 熔断 → 首次详情页后登录闸门 →
**只读**断言 `#JobDetailBaseInfoBox`(ID 锚点)内按文本找「免费聊」→
拟稿 → `store.set_job_fields` 落「未发送(干跑)」+ 话术列 + `add_event`。
断言失败落「失败」继续下一个;单轮数走 `detail_sample_cap`(≤3)。
结束打印汇总 JSON。看板可见「未发送(干跑)」+ 拟稿。

### 真发「免费聊」 `greet.py send`(multi-platform-realsend,双闸门,列表页锚定·同页往返)

```bash
python3 scripts/greet.py send --max 1     # 🔴 真发;默认 dry_run 下直接拒绝
```

- **双闸门缺一不可**:① CLI 用 `send` 子命令;② config.json `mode=real`。
  `mode=dry_run`(默认)时代码级拒绝(`guard.require_real_mode`,selftest
  第 12 节负向实测钉死)。切 real 的唯一前提 = 用户**对鱼泡单独**明确说
  「可以真发」(不沿用其他平台授权),由 Agent 改 config 并追加 进度记录.md;
  改回 dry_run 随时整体停发。**首次真发一律 `--max 1` 单岗试水**。
- **列表页锚定 = 同页往返**(2026-09-14 用户口径,全平台统一「搜索出列表 →
  看这一批卡片 → 匹配的定位 → 采集 → 点投递按钮 → 回列表 → 下一张」;
  鱼泡形态):关键词搜索页 `/topic/{码}c0/?keywords=` **卡内没有「免费聊」
  等直达动作**(2026-09-14 勘测实证,卡内动作是 /zhaogong/ 分类列表页形态,
  见 references 补充勘测)→ 投递必须进详情页。流程 = 一次导航搜索列表 →
  逐岗:列表定位卡 → link_probe → same-tab 导航详情 → 熔断+落地核对 →
  「免费聊」断言+标记点击 → 回读 → mark_sent/失败 → **navigate 回列表
  URL** → pace → 下一岗。卡内直达(分类页形态)列为未启用路径,references
  有记录,不实现。
- **找卡 = href 岗位 ID 匹配**(`_find_card`):用 collect 现行
  `CARD_EXTRACT_JS`(薪资叶子→closest('a'),零 class)取卡,以 href
  `/zhaogong/{数字ID}` 匹配总账岗位的 JD链接(稳定锚,新旧 URL 形态通吃);
  标题 same_job 兜底(**2026-09-14 实测列表 h3 偶发慢渲染,不作主判据**)。
  详情导航用列表页**当下的新鲜 href token**(总账 JD链接 的 token 可能已
  过期,旧形态一天就失效)。整卡 `<a target=_blank>` 永不点击。
- **统一序列**(对齐智联模板):时段闸门 → mode 联锁 → 轮换词
  (rotation_word,队列与词绑定防串词)→ 日额度预检(默认 10,config
  `limits.daily_greeting`)→ 登录闸门 → **一次**导航搜索列表(+activate)→
  持浏览器锁 → 逐岗(找卡 → link_probe → 额度预检 → same-tab 导航详情 →
  pace_sleep → 熔断复检 → 落地核对 detail_landed → 「免费聊」断言 →
  额度复检 → 打 `[data-send-target]` 标记 → `real_click` → sleep 3 →
  **权威回读** → `mark_sent`/失败落账 → navigate 回列表 → pace)→ 释放锁 →
  词终态判定 + set_meta 仪表。每岗 1 次详情导航,单轮数走
  `detail_sample_cap`(≤3/轮)。
- **定位 = ID 锚点 + 文本兜底**(与 dry 断言同参):`#JobDetailBaseInfoBox`
  内首选 `.afif` 容器,取不到退回整个 box,按文本找「免费聊」
  (span/a/button/div,≤6 字);🔴 鱼泡 class 日更,send 的定位 JS 必须沿用
  这套兜底,不写死任何混淆 class。
- **权威回读**(唯一成功判据,不凭点击返回 ok 记账;2026-09-15 首次试水
  实证固化):**强判据 = 详情页按钮态迁移「免费聊」→「继续聊」**
  (`READBACK_BTN_JS`,与 MARK 同锚点口径)→ `store.mark_sent`(发送状态=
  已发送+阶段 greeted,board 内置回读断言),证据=按钮态;兜底判据 = URL
  含 `yupao.com/chat`(防前端改回跳转形态)。双判据都不中 → 落「失败」+
  保留页面快照(URL+按钮态+文本头)进事件。
  🔴 试水实证:「免费聊」**点击即发平台预设招呼语**(与 BOSS「立即沟通」
  同款行为:预设语「您好，还在招人吗，期望跟您进一步沟通岗位内容~」,
  与总账「话术」列的拟稿无关),**不跳 URL、不开新标签** —— 原 URL 判据
  会把已发送误记失败(实测踩坑,聊天页 [送达] 核验后修正)。
- **真发必须走 mcp-chrome 后端**(`DSHJOB_WB_BACKEND=mcp-chrome`,2026-09-15
  实证):kimi 后端的 `cdp`(chrome.debugger)输入对「窗口内未激活」的标签
  **整段丢弃**(带事件监听实测零事件,连 mousedown 都没有;find_tab 不改
  窗口内激活态,cdp 也不认 tabId 参数)。MCP 后端的专用窗口标签随窗口创建
  即激活,输入稳定落地。跑前先关掉 kimi 会话开过的平台标签,防 MCP 收养
  用户窗口里的未激活标签。读取/采集用 kimi 默认后端没问题。
- **异常分级**:熔断/额度尽 → **整轮停,不回列表、不再动浏览器**(宁停勿冲);
  找不到卡/链接下架(link_probe 不在)→ 记事件跳过、不落「失败」
  (保留待发状态,翻回这批列表时可重试);详情落地异常/按钮找不到/回读不中
  → 记「失败」回列表继续下一条,不重试猛冲。去重走总账(已发送岗位不进
  待发队列);「已沟通后按钮文案变化」的跳过判据已实证:「免费聊」→
  「继续聊」即已沟通标记(2026-09-15 试水),_find_card 后可加按钮态预检。
- 永不点:「拨打电话」(任何期)、「发送简历」(非目标,设计决定不做)、
  整卡 `<a target=_blank>`(会开新标签)。

## 第 4 步:聊天侦察 `chat.py scan`(本期只读)

```bash
python3 scripts/chat.py scan                # 导航到 /chat/ 列会话
python3 scripts/chat.py scan --no-nav       # 已在 /chat/ 页
```

只读输出:10 个分类 Tab(全部/新招呼/仅沟通/面试邀约/已交换电话/已交换微信/
已投递简历/老板发起/我发起/不感兴趣)+ 空态判定。
唯一入口是 `/chat/`(`/user/message`、`/user/chat` 均 404,别试)。
当前账号 30 天无联系人 → 空态如实报告;会话项/聊天窗/输入框未渲染,
**会话结构未实证,不编造选择器**(spec 明文:无会话时如实报「未实证」,
不猜选择器)——**有会话后先 probe 勘测(选择器落 references/)再立项**
collect/prepare/reply,本期不建。
「已交换电话/已交换微信」是平台原生一等流程,换联系方式相关卡片以后也
**永不自动点**。

## 🔴 硬闸门(不可绕过)

1. 未登录 → 停下等用户;永不自动登录、不绕验证码。
2. 熔断词命中 → 立即停止,截图留证,报告用户。
3. quiet hours 0:00~7:00 禁跑(`YP_HOURS_OVERRIDE=1` 只有用户当场明确说
   「不要定时,直接执行」才允许,自动化场景禁止)。
4. 动作间隔 ≥20s 随机化;单轮详情取样 ≤3;单轮卡片 ≤23;单标签复用。
5. 真发白名单:real_click 只许点 `[data-send-target]`(send 真发「免费聊」,
   mode=real 联锁 + 持锁 + 权威回读);dry/probe/collect/chat 一律零点击。
   「拨打电话」永不自动化;「发送简历」非目标;chat 会话类按钮未实证不点。
   日发送额度默认 10(config `limits.daily_greeting`)。
6. 写屏幕阶段持 `~/.job-board/browser.lock`。
7. 阶段机:intent 及以后只由用户口述推进(board 层强制 by_user=True)。
8. 解析器零 class 依赖:改 `yp_parse.py` 前先跑 selftest 第 5 节断言。

## 干跑模式(默认)

config.json `mode=dry_run`。采集照跑照入账(发送状态「未发送(干跑)」,
看板照常重渲染。`greet.py dry` 干跑预演落「未发送(干跑)」+ 话术列拟稿,
全程不点。真发链路(`greet.py send`)已建成但被 mode 联锁挡住:dry_run 下
`send` 直接拒绝(代码级,页面零动作);只有用户对鱼泡单独说「可以真发」、
Agent 把 mode 切 real(记 进度记录.md)后才放行,且首次只允许 `--max 1`
单岗试水。改回 dry_run 随时整体停发。

## 参考文档

- `references/yupao-survey-2026-09-13.md` —— 勘测详本(结构/URL 唯一来源)
- `../../看板数据/多平台步骤登记.md` 鱼泡章 —— 速查(含 2026-09-14 URL 新形态)
- zhilian-job-hunter/SKILL.md —— 结构模板与同构教训

## 已知限制(不要假装能做)

1. 三按钮(发送简历/免费聊/拨打电话)点击后行为均未实测 —— `send` 代码已建
   (列表页锚定·同页往返)但判据仍是候选(URL 含 `yupao.com/chat`),授权
   试水后才固化;弹窗形态、已沟通后按钮文案变化(跳过判据)均待实证。
2. 城市码只实测了 a229=徐州;其余城市未支持,补码法:该城市站搜索一次,
   读 URL `/topic/{码}c0/` 段的码,逐个实测补进 `yp_parse.CITY_CODES`。
3. 每页固定 23 卡、无翻页控件(勘测实证);搜索结果量大时是否有分页未验证
   (勘测「未勘测清单」第 2 条),本期按单页采集。
4. 详情 JD 取的是详情页整页文本(更细的 JD 子选择器未勘测,不猜),含少量页面噪声。
5. 聊天页会话项/聊天窗/输入框选择器未获取(无 30 天联系人未渲染)——
   **会话结构未实证,chat collect/prepare/reply 暂缓不建**(store 空挂接口
   保留);有会话后先 probe 勘测(选择器落 references/)再立项,不猜选择器。
6. 公司/地区字段按卡内文本序启发式拆,不是精确字段;以详情核对为准。
7. 登录页 URL 未实测(弹窗式,已登录不便退出验证)。
8. 前端日更级不稳定:零 class 解析抗住了 class 更换,但「元/月」「元/日」
   文案形态、href 形态若再变,解析也要跟着修 —— selftest fixture 先改。
