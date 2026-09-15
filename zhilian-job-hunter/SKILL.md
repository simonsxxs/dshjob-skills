# 智联自动找工作(zhilian-job-hunter)

> 项目级 skill,2026-09-14 建(zhilian-hunter-v1,隶属 multi-platform-expansion)。
> 结构对标 boss-job-hunter;事实唯一来源 = `references/zhilian-survey-2026-09-13.md`
> (2026-09-13 实测勘测报告)。**未勘测的页面结构不猜、不写死。**

## 这个 skill 干什么

在智联招聘(zhaopin.com)上半自动找工作。本期能力边界:

- ✅ **采集** `collect.py`:搜索 → 无限滚动 → 读 `__INITIAL_STATE__.positionList`
  → 独立详情页读 JD(核对防张冠李戴)→ 入 job-board 总账(platform=zhilian,
  stage=discovered),看板自动重渲染。
- ✅ **打招呼侦察** `greet.py probe`:只读打印「先聊聊/立即投递」按钮存在性与
  投递弹窗骨架。**不点任何按钮**。
- ✅ **打招呼干跑预演** `greet.py dry`:逐个导航详情页,**只读**断言「先聊聊」
  存在 → 拟稿 → 落总账(发送状态=未发送(干跑),话术列存拟稿)。**全程不点**。
- ✅ **聊天 scan** `chat.py scan`:只读列出 i.zhaopin.com/im 会话列表,零点击。
- ✅ **聊天 collect** `chat.py collect`:real-click 点开会话(浏览性质)→ 核对
  `.im-chat-header` 姓名 → 采集双方消息 → 落总账 chats → 规则引擎草拟。
- ✅ **聊天 prepare** `chat.py prepare`:待回复会话 → 上下文包(persona 走
  job-persona CLI;高风险/未关联不进包)。
- ✅ **聊天 reply** `chat.py reply`:默认干跑打印;`--send` 真发已建成
  (2026-09-14,multi-platform-realsend,双闸门:--send + mode=real)。
- ✅ **联系资料授予** `chat.py`(2026-09-15 contact-policy):偏好(人设
  contact_policy 多选一次)×匹配通过 → 索要简历卡自动点「同意」
  (177 卡回读);「拒绝」永不点;微信/手机号交换卡未勘测暂人工。
- ❌ 仍不做:索要简历卡「拒绝」按钮、拨打电话类、微信/手机号交换卡(未勘测);
  真发启动需用户**对智联单独**明确授权(不沿用 BOSS 授权)后切 mode=real。

默认 `dry_run`:采集照跑照入账(dry_run 约束的是「发消息」)。
⚠️ **人设档案(~/.job-persona/profile.json)name/background/tone/voice_samples
目前为空**,prepare 会明示「人设档案不全」,拟稿一律模板兜底(不像本人)。

## 依赖

1. kimi-webbridge daemon(`~/.kimi-webbridge/bin/kimi-webbridge start`);
   会话 = config.json `webbridge.session` = `zhilian-job-hunter`。
   建设期/自测可临时覆盖:`ZL_WB_SESSION=zhilian-survey`(复用勘测登录态),
   正式跑不要带这个环境变量。
2. job-board skill(总账 + 浏览器锁,跨 skill 走 `board.py api` CLI 契约;
   路径只登记在 config.json `board.path`)。
3. job-persona skill(人设,下期 prepare 用;路径登记在 `persona.path`)。
4. 登录态:账号已在 Chrome 里登录智联。本 skill 永不自动登录、不绕验证码。

## 🔴 已犯过的错 —— 每次运行都要自查,不许重犯

初始收录勘测期(2026-09-13)实踩的坑 + 从 BOSS 版继承的同构教训;
建设期新坑追加在末尾并注明日期。

### 1. 卡片标题的 `innerText` 是空的 —— 必须 `textContent`

`.vue-clamp__text` 的 `innerText` / `aria-label` 读出来是**空字符串**
(标题肉眼可见,渲染层反爬)。DOM 兜底读标题一律
`.job-card__title-row` 的 `textContent`。`zl_parse.CARD_EXTRACT_JS` 里
不许出现 `innerText`,selftest 有断言钉死。

### 2. 详情必须核对是「当前那张卡」的 —— 不核对就张冠李戴

右栏 `.job-detail-panel` 和详情页读的都是"当前选中/当前 URL"那条。
取 JD 前必须核对:本期用**独立详情页**路径,核对 = 当前 URL 含该卡
positionNumber + 页面文本含卡片标题(same_job);不一致就不取这条的 JD。
「取不到 JD」可以补采,「取了别人的 JD」是脏数据,更糟。
(state.selectedJobId 核对法留给右栏内联路径,见「已犯过的错」11。)

### 3. 搜索 URL 用规范形态,城市码只放实测值

规范形态 `https://www.zhaopin.com/jobs?jl=<城市码>&kw=<编码>`
(sou.zhaopin.com 会 302 到这里,直接用最终形态省一次导航)。
已实测:jl=530=北京(勘测)、jl=637=徐州(2026-09-14 首页 state cookieCity.id)。
新城市逐个实测补码(取法:该城市站首页读 `__INITIAL_STATE__.cookieCity`),
`zl_parse.search_url` 对表外城市直接拒绝。

### 4. `find_tab` 会在同域多标签间来回交替(继承 BOSS 2026-09-11 教训)

选页后**必须回读 `location.href` 核对**,不对就重试;别信 find_tab 的返回值。
智联注意 www.zhaopin.com(搜索/详情)与 i.zhaopin.com(消息/简历)是两个域,
选页分别用完整域,不要用裸 `zhaopin.com`。
列表读到 0 张卡时**先怀疑选错了标签页**,不是掉线。

### 5. 「看一眼」不要用 `real-click` —— 它就是真实点击

`real-click` 走 CDP 发 isTrusted=true 的真实鼠标事件。读按钮在不在、文案是什么,
用 `eval` / `snap` / `page_text`,不要点。本期红线:
**只许点 `.job-card` 选详情**;「先聊聊」`.job-detail-summary__prechat`、
「立即投递」`.job-detail-summary__apply`、发送钮 `.im-sender__send-btn`
一律不点。

### 6. 判「滚到底」不能只看「没动」(继承 BOSS 2026-09-11 漏采一半的教训)

无限滚动批次间隔期间 scrollY 和卡片数都不涨,光看「没动」会把
「下一批还在路上」误判成到底。`scroll_load` 的判据:
贴到真实底部 + 连续 3 轮不涨卡 + `state.loadingMore` 不亮,三条齐才算到底;
调用方看 `at_bottom`,轮数用尽 ≠ 采完。

### 7. 写屏幕阶段必须持浏览器锁

滚动、点卡都是写屏幕动作,先 `store.browser_lock_acquire()`,
`finally` 里 release(collect.py 已内置,不要绕过它直接调 bridge 滚动/点卡)。
读(eval/text/snap/shot)不需要锁。

### 8. 岗位 ID 字段名不固定 —— `positionNumber` 可能只是其中一个名字(2026-09-14)

勘测样本(jl=530 北京)里 ID 字段是 `positionNumber`,建设期无 jl 搜索页实测
**没有** `positionNumber`,同一个 ID 在 `number` 字段(另有 `jobId`)。
照抄勘测字段名导致详情取样全跳过、核对失效。
取 ID 按 `positionNumber → number → jobId` 顺序兜底(zl_parse.parse_state)。
教训:**state 字段名按页面形态会变,解析器永远做多名兜底,不信单一字段名**。

### 9. 不带 `jl` 的 `/jobs` URL 是**全国搜索**,不是「站点默认城市」(2026-09-14)

建设期假设「首页默认徐州站 → 不带 jl 会用徐州」,实测 `/jobs?kw=AI产品经理`
返回全国结果(杭州/北京/无锡…),`queryParams` 里只有 kw/order,没有城市。
徐州码的正确取法:首页 state `cookieCity.id`(2026-09-14 实测 637=徐州),
已补进 `CITY_CODES`。**城市码只能实测,不能从「站点默认」推**。

### 10. 后台标签页滚动懒加载被节流 —— 写屏幕前先 `activate()`(2026-09-14)

标签页在后台(非激活)时,全国搜索滚 8 轮卡片 20→20 一张不涨,
`Page.bringToFront` 激活后同样滚动 20→38 正常加载。
`bridge.scroll_load` 开头和 collect 导航后都先 `activate()`。
(与 BOSS 版 2026-09-12 南京轮同坑:CDP 事件只派发给激活中的标签页。)

### 11. `real-click` 点 `.job-card` 中心,`selectedJobId` 不变 —— 内联点卡机制未摸清(2026-09-14)

连点 19 张卡,`state.selectedJobId` 始终停在第一张(首卡是页面自动选中的,
不是点出来的)。卡片的真实点击目标/前置条件未勘测,**不猜**。
详情取样改走 spec 允许的另一条路:导航独立详情页 `/jobdetail/<pn>.htm`
(勘测实测可达),核对 = URL 含 positionNumber + 页面文本含卡片标题。
右栏内联点卡留待补勘测(可能要点子元素或先 hover)。

### 12. 重试循环必须给「尝试」封顶,不是给「成功」封顶(2026-09-14)

详情取样初版只在核对成功时计数,不匹配就继续下一张 —— 结果是 19 张卡
每张点一次 + 等 20~40s,差点把整个列表点一遍。烧导航预算还刷风控画像。
现在每张卡最多试 1 次,匹配与否都推进;总数 `detail_samples_per_round` 封顶。

### 13. `state.positionList` 是**每屏 20 条**,不随滚动累积(2026-09-14)

滚到 38 张卡后读 state 仍只回 20 条。多屏采集要么按屏读 state、
要么 DOM 兜底补齐,本期小额度场景按 20 条/轮入账,深滚采集待下期改进。

### 14. `.im-message` 会**嵌套重复** —— 消息行只取 timeline-inner 直接子代(2026-09-14)

气泡内组件根又渲染一个 `.im-message`(3 条消息全局选 `.im-message` 数出 6 个,
内层链条 `im-message__bubble-inner > .im-message > .im-msg-rich`)。
消息行必须只取 `.im-main-panel__timeline-inner` 的**直接子代**。
方向判据 = 气泡修饰符 `.im-message__bubble--me`;我方回执(送达/已读)在
`.im-message__receipt`,位于 bubble-inner 之外,取 bubble-inner textContent 天然不含。
实证细节:references 勘测报告「八、2026-09-14 消息泡实证」。

### 15. 点开会话前必须 `activate()` —— 不激活 real-click 落空(2026-09-14)

标签在后台时 real-click 坐标命中会话项但右侧停在空态(`.im-main-panel__empty`),
`Page.bringToFront` 激活后同一点击正常打开聊天窗。chat.py 每次点会话前都调
`bridge.activate()`。与坑 10(懒加载节流)同根:CDP 事件只派发给激活中的标签页。

### 16. Python 字符串拼接的 JS 代码里,注释只能用 `#`,不能用 `//`(2026-09-14)

`"...JS..."   // 注释` 这种写法,`//` 在 Python 字符串**外面**,是语法错误
(原 greet.py 就带这个雷,因为从没被 import 过所以没炸)。
selftest 现在真的 import chat.py 做单测,这类雷当场现形。

### 17. 高风险判断要**先于**「未关联岗位」判断(2026-09-14)

智联 HR 首消息几乎全是索要简历卡(「我想要一份你的简历,你是否同意?」),
而这些岗位大多不在岗位清单里(未关联)。按 BOSS 的顺序(先判 linked)
会全落「未回复」,把高风险会话埋掉。chat.py 的词表顺序:
风险词/索要词 → 待人工;再判 linked → 未回复;最后才草拟。

### 18. IM 会话列表**绝不能按序号点** —— 未读处理即消失、全部会重排(2026-09-15)

用户实测:未读页签里处理过的会话从列表消失(边处理边缩短);「全部」
排序不固定,未读/已读变化即重排。开场扫一次列表拿 idx 循环点到底,
必然点错卡(面板核对只能拦截,等于大面积漏采)。正确姿势(已重写):
先「未读」页签后「全部」;每次点击前重扫,按姓名+公司在**同一次
evaluate** 里原子定位打标记再点;两板块用已处理身份键去重。
真发回复定位会话同理(上一条发出后列表已重排)。

### 19. 拒信不能草拟「很感兴趣」——婉拒识别先于关联判断(2026-09-15)

真机实操 10 会话发现:HR 婉拒(「很遗憾岗位与你不是很匹配,祝早日找到
心仪的工作」)词表全不命中,被草拟成模板「我对这个职位很感兴趣」。
修复:REJECT_WORDS(很遗憾/不匹配/祝早日/找到心仪…)→ 一律「待人工」,
排在 linked 判断之前;已落账的错误草稿已人工清理。

### 20. 列表卡标题**不再渲染成文本** —— 定位一律走公司互含+面板核对(2026-09-15 下午站点改版)

当天上午按标题定位一切正常;下午起 `.job-card__title-row` 文本变成**薪资**、
`.job-card__title-clamp` 空壳(vue-clamp 不再落文本),按标题找卡全部静默
失败(collect 首轮 5 命中 0 采样,greet 找卡同理会断)。修复:身份式定位 =
公司名互含找候选卡(`.job-card__company`,薪资数字一致者优先,≤3 张)→
点开 → **面板标题 same_job 核对**终审(面板标题实证仍可靠)。
教训:站点当天热更改结构,标题定位这种「渲染层文本」锚点不可依赖;
公司名+面板核对是双保险。selftest 钉死 collect/greet 均不再
`querySelector(".job-card__title-row")`。

## 技术底座

- **读数据:state 优先,DOM 兜底**。列表镜像在
  `window.__INITIAL_STATE__.positionList`(每屏 20 条,与卡片同序),
  采集不解析卡片 DOM;公司名 state 单项自带 `companyName`
  (2026-09-14 实测),DOM 只补 state 缺的和整体兜底。
  ⚠️ state 字段名按页面形态会变(ID 有 positionNumber/number/jobId 三种),
  解析器做多名兜底,不信单一字段名。
- **点击一律 `real-click`**(CDP 真实事件),不要用 `click-css` 做业务动作;
  `click-css`(el.click(),isTrusted=false)只留作诊断对照。
- **节奏从严**:智联风控画像未实测(勘测 6 次导航零风控不代表没有)。
  动作间隔 ≥20s 随机化、quiet hours 0:00~7:00 禁跑、单轮详情采样 ≤8
  (jd-gate-matching:只点宽门命中的卡,未命中零点击)、
  单标签复用(nav --same-tab)。数值唯一真源 = config.json `limits`,guard.py 直接读。

## 第 0 步:体检(每次运行先做)

```bash
cd zhilian-job-hunter # 开发仓内为 dshjob/zhilian-job-hunter
python3 scripts/selftest.py                 # 必须全绿
python3 scripts/bridge.py status            # daemon 连通 + 当前 session
python3 scripts/bridge.py session           # 正式跑应输出 zhilian-job-hunter
```

## 第 1 步:登录闸门与熔断(不可跳过)

- 登录主判据:`span.c-login__top__name`(右上角用户名);
  i.zhaopin.com 系页面「欢迎回来 <姓名>」作辅助判据。
  **未登录 → 停下等用户人工登录**,不自动登录、不绕验证码
  (登录页 URL 未勘测,推测 passport.zhaopin.com 系,人工完成)。
- 熔断词:URL 命中 `safe.` / `verify` / `intercept`,或文本命中
  `安全验证` / `滑块` / `拖动` 任一 → **立即停止一切浏览器动作,截图留证,报告用户**。
  collect/greet/chat 每个写屏幕动作前后自动跑(collect 里是 `circuit_check`)。

```bash
python3 scripts/guard.py gate               # 时段闸门
python3 scripts/bridge.py eval "$(python3 scripts/guard.py check-login-js)"
```

## 第 2 步:采集 `collect.py`

```bash
python3 scripts/collect.py --kw AI产品经理 --city 徐州 --screens 3 --details 2
```

链路:导航(单标签 + `activate()`)→ 熔断+登录闸门 → 持锁 → 无限滚动(每屏 20)→
读 state 采集 → **标题宽门预筛**(人设 title_gate 本地判,未命中的卡零点击)→
命中者内联点卡读右栏面板 JD(≤8 个/轮,面板标题 same_job 核对,间隔 ≥20s;
读不到 JD 落「边缘:待采样」+ meta.pending_sample 队列下轮优先补采)→
入总账(platform=zhilian, stage=discovered;查重 platform+公司+岗位)→
看板自动重渲染 → 运行仪表推看板。

- `--screens` 滚动屏数上限(1 屏 20 卡;建设期验证 ≤3,正式 ≤10 由 config 管)。
- `--details` 详情采样数(默认 8),硬顶 = config `limits.detail_samples_per_round`(8)。
- `--no-nav` 已在搜索结果页时复用,不重新导航。
- dry_run 也入账(与 BOSS 一致):发送状态记「未发送(干跑)」。

## 第 2.5 步:匹配打标(match-rules,人设定规则、平台只执行)

- **collect 落账时逐岗判定**(经 `persona.py match-eval`):通过/边缘/排除
  写入「匹配状态」列,命中规则写进「匹配理由」(`;匹配:原因` 追加)。
- **投递只投「通过」**:greet dry / send 的目标都过滤匹配状态=通过;
  **边缘岗永不自动投**,send 每轮汇总边缘清单(公司/岗位/原因)报告用户,
  用户说「这岗投」(Agent set_job_fields 改为通过)或改词后重判。
- **改词即时生效**:用户说「把 X 加进匹配/排除」→ 写回人设 match_rules,
  下轮 collect/send 现读现判,四平台同规。
- **存量补判**:`collect.py --relabel` 免浏览器重判本平台已有记录
  (用落账时的岗位/薪资/公司/JD)。
- 判定语义/词表见 `../job-persona/SKILL.md`「匹配规则」节(唯一真源)。

## 第 3 步:打招呼 `greet.py`(probe 侦察 / dry 干跑预演)

```bash
python3 scripts/greet.py probe                          # 侦察当前页(只读)
python3 scripts/greet.py probe --url https://www.zhaopin.com/jobdetail/<positionNumber>.htm
python3 scripts/greet.py dry --max 5                    # 干跑预演(只读断言,不点)
```

- `probe` 只读输出:分栏右栏「先聊聊」`.job-detail-summary__prechat` /
  「立即投递」`.job-detail-summary__apply`、独立详情页 `.summary-planes__prechat` /
  `.job-apply-button`、投递弹窗骨架 `.deliver-greeting-modal`。**不点**。
- `dry` 干跑预演:对总账 zhilian discovered 且话术为空的岗位,逐个导航详情页
  (JD链接,导航后 pace_sleep ≥20s)→ 熔断检查 → **只读**断言「先聊聊」存在
  → 拟稿 → 落账(发送状态=未发送(干跑),话术列存拟稿,事件记录)。
  按钮断言失败 → 落「失败」+ 事件,继续下一个。**全程不点按钮**。
  注意:collect 落账时已把发送状态写成「未发送(干跑)」,所以 dry 的目标筛选
  用「stage=discovered 且话术为空」,不能按发送状态筛。
- **真发(2026-09-14,multi-platform-realsend)**:`greet.py send --max 1`。
  🔴 双闸门缺一不可:send 子命令 + config.json `mode=real`(dry_run 时代码级
  拒绝;切 real 唯一前提 = 用户对智联单独说「可以真发」,切换记进度记录,
  改回 dry_run 随时整体停发)。统一序列:时段→联锁→轮换词→日额度(默认10)→
  登录→持锁→逐岗(导航→熔断→按钮断言→标记[data-send-target]→real-click→
  权威回读→mark_sent/失败→长尾≥20s)。
  **点击发出的是账号预设招呼语**(非话术列拟稿);首次真发前人工核对
  `https://i.zhaopin.com/im/greeting/setting` 的默认招呼语。
  权威回读判据(已实证,2026-09-14 试水):点击「先聊聊」**立即发出默认招呼语**
  (当前模板「您好，请问{职位名称}职位还在招人吗？…」,带岗位名)并弹
  `.deliver-greeting-modal` 确认弹窗 —— 弹窗可见=已发出(IM 出现该会话为双保险);
  命不中一律记失败,不凭点击 ok 计账。详见 references「真发判据实证」。
  🔴 **投递链路绝不进沟通列表**(i.zhaopin.com/im):send 全程停在 /jobs 列表页;
  收消息/会话核验是独立流程(chat.py),只在用户明确说「收消息」时单独跑。
  按钮文案「已沟通/继续沟通/已投递」= 已联系过,跳过不重复打扰。
  多关键词轮换:send 只发当前词的岗位(总账「来源搜索词」绑定,老记录回退解析
  匹配理由 kw=);词投完自动切下一词(连续2轮采集0新卡也切)。

## 第 4 步:聊天 `chat.py`(scan / collect / prepare / reply;reply 默认干跑)

```bash
python3 scripts/chat.py scan [--no-nav]       # 只读列会话(零点击)
python3 scripts/chat.py probe                 # 点开第一个会话 dump 结构(勘测用)
python3 scripts/chat.py collect --max 3       # 采集落账 + 规则草拟
python3 scripts/chat.py prepare [--out f]     # 待回复会话 → 上下文包(Agent 拟稿用)
python3 scripts/chat.py reply [--drafts f]    # 干跑:打印拟稿清单(默认)
python3 scripts/chat.py reply --send [--drafts f]  # 🔴 真发(双闸门:还需 mode=real)
```

- `collect`:逐个 real-click 点开会话(浏览性质,节奏 ≥20s,点前先 activate)→
  核对 `.im-chat-header__name` 与会话项一致(不一致记 panel_mismatch 跳过)→
  采集双方消息(只取 timeline-inner 直接子代,方向看 `--me` 气泡)→
  upsert 总账 chats(自动按公司+岗位 link 岗位清单)→ 规则引擎(contact-policy
  偏好化):高风险/拒信 →「待人工」;索要简历卡×偏好勾选×匹配通过 →
  动作草稿 `[同意简历-自动]`;索要微信/手机号 →「待人工」(交换卡未勘测);
  未关联(非索要)→「未回复」;一般约聊 →「草拟」;待人工原因写入消息单元格。
- `prepare`:回复状态=未回复 且已关联岗位 且非高风险的会话 → 上下文包
  (persona 摘要 + 简历截断 + 近 3 条 HR 消息 + JD 截断 + 匹配理由)。
  人设档案不全时明示,拟稿退回模板。
- `reply` 默认干跑(打印拟稿清单);**--send 真发**(2026-09-14,
  multi-platform-realsend,双闸门:--send + mode=real)。真发序列:定位会话
  (HR名→公司兜底)→ activate → 点开会话 → 核对面板 → `type_text` 写入
  `textarea.im-sender__input` → 发送钮 `.im-sender__send-btn` 解禁复核 →
  real-click → **消息流权威回读**(timeline-inner 出现我方 `--me` 气泡且文本
  前缀匹配)→ 落账「已回复」+ 我方消息回写;全程持锁、岗间长尾 ≥20s。
  草稿含薪资类高风险词时仅告警不拦截(confirm 由 Agent 编排层把关)。
  草拟行取**最后一条**(动作稿可取代旧模板稿)。
- **联系资料授予(contact-policy,2026-09-15)**:偏好唯一真源 = 人设
  `contact_policy`(问卷 G 组多选:简历/微信/手机号,确认一次全平台遵循);
  动作草稿 `[同意简历-自动]` 的执行 = 点索要简历卡「同意」
  (`.im-msg-11__btn--agree`,勘测实证)→ **177 附件简历卡新增 = 权威回读**
  → 落账;发送现场复验偏好+匹配(现场改档即时生效)。
  「拒绝」按钮、「拨打电话」类**永不点**;微信/手机号交换卡未勘测,
  索要一律待人工(reason 注明)。用户反馈漏岗/误给 → 调人设 match_rules,
  改完 --relabel/下轮即按新判定授予。

## 🔴 硬闸门(不可绕过)

1. 未登录 → 停下等用户;永不自动登录、不绕验证码。
2. 熔断词命中 → 立即停止,截图留证,报告用户。
3. quiet hours 0:00~7:00 禁跑(`ZL_HOURS_OVERRIDE=1` 只有用户当场明确说
   「不要定时,直接执行」才允许,自动化场景禁止)。
4. 动作间隔 ≥20s 随机化;单轮详情采样 ≤8(仅宽门命中卡);单标签复用。
5. 浏览器点击白名单(multi-platform-realsend 起):dry/probe 依旧零点击;
   真发只许点 [data-send-target](greet send)、.im-sender__send-btn(chat 文本
   真发)与经标记的「同意」钮 .im-msg-11__btn--agree(chat 授予,contact-policy:
   偏好勾选×匹配通过才点),均需 mode=real;「拒绝」钮/拨打电话类 永不点。
6. 写屏幕阶段持 `~/.job-board/browser.lock`。
7. 阶段机:intent 及以后只由用户口述推进(board 层强制 by_user=True)。

## 干跑模式(默认)

config.json `mode=dry_run`(默认)。采集照跑照入账(发送状态「未发送(干跑)」);
greet dry 干跑预演落「未发送(干跑)」+ 话术列拟稿;chat reply 默认干跑打印。
真发能力已建成(multi-platform-realsend)但被 **mode 联锁锁死**:dry_run 下
`greet.py send` / `reply --send` 代码级拒绝;真发必须用户对智联单独说
「可以真发」→ Agent 切 mode=real(记进度记录)→ 单岗试水;改回随时停发。

## 参考文档

- `references/zhilian-survey-2026-09-13.md` —— 勘测详本(选择器/URL 唯一来源)
- `../../看板数据/多平台步骤登记.md` 智联章 —— 速查
- boss-job-hunter/SKILL.md —— 结构模板与同构教训(real-click/选页/滚动判据)

## 已知限制(不要假装能做)

1. 「先聊聊」点击后行为未实测;「立即投递」流程未实测 —— 本期只侦察。
2. 城市码只实测了北京(530)/徐州(637);其余城市未支持,补码法见「已犯过的错」3。
3. `state.positionList` 每屏 20 条不随滚动累积(「已犯过的错」13),
   深滚采集(>20 条/关键词)待下期按屏读或 DOM 兜底改进。
4. 详情 JD 取的是详情页整页文本(更细的 JD 子选择器未勘测,不猜),
   含少量页面噪声;右栏内联点卡选中机制未摸清(「已犯过的错」11)。
5. 聊天消息类型实测:纯文本 303/131/text、HR 索要简历卡 11、我方附件简历卡 177;
   换电话/微信卡片结构未勘测。
6. 沟通频次上限文案未见过不代表没有;真发上线后第一天盯频次提示。
7. 登录页 URL 未实测(已登录不便退出验证)。
