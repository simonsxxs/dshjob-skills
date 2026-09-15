# 51JOB 自动找工作(job51-job-hunter)

> 项目级 skill,2026-09-14 建(job51-hunter-v1,隶属 multi-platform-expansion)。
> 结构对标 boss-job-hunter / zhilian-job-hunter;事实唯一来源 =
> `references/job51-survey-2026-09-13.md`(2026-09-13 实测勘测报告)。
> **未勘测的页面结构不猜、不写死。**

## 这个 skill 干什么

在前程无忧 51JOB(51job.com)上半自动找工作。本期(v1)能力边界:

- ✅ **采集** `collect.py`:搜索 → 读卡片 `sensorsdata` JSON(最稳取数口,
  DOM 仅兜底)→ 直拼详情 URL 读 JD(核对防张冠李戴)→ 入 job-board 总账
  (platform=job51,stage=discovered,落**来源搜索词**),看板自动重渲染。
  不给 `--kw` 时走**多关键词轮换**(config `search.words` 手动覆盖 >
  人设 keywords 默认;词 1 投完自动切词 2,连续 2 轮 0 新卡切词,断点续跑)。
- ✅ **投递侦察** `apply.py probe`:只读打印「立即申请」`a.btn` 与选简历弹窗
  `.apply-component-resume-dialog` 结构。**不点任何按钮**——投递确认后行为
  (成功态/是否验证码)未实测(勘测红线)。
- ✅ **投递干跑预演** `apply.py dry`(2026-09-14,multi-platform-dryrun):
  对总账 discovered 且话术为空的岗位逐个导航详情页,**只读**断言
  「立即申请」`a.btn` + 弹窗骨架 `.apply-component-resume-dialog` 存在 →
  投递拟稿 → 落总账(发送状态=未发送(干跑),话术列存拟稿,事件记录)。
  **全程不点「立即申请」及弹窗内任何确认钮。**
- ✅ **投递真发** `apply.py send`(2026-09-14,multi-platform-realsend;同日
  列表页锚定改版):一次导航列表搜索 URL → 逐岗按 sensorsdata **jobId 在列表
  定位卡片**(找不到滚一屏再找,仍无 skip,**不盲跳详情页**)→ same-tab 进
  详情 → 「立即申请」→ 选简历弹窗 → footer 确认的**两步投递** → **navigate
  回列表**继续下一张(每岗导航=去+回 2 次,--max 默认 1);双闸门联锁
  (send 子命令 + config `mode=real`),默认 dry_run 时代码级拒绝。
  **2026-09-15 真发已跑通**(用户授权「51JOB 真发」):新标签往返模型 +
  可见按钮 `.apply-btn-new`(文案 variants 立即申请/立即投递)+ 平台已投递态
  预检 + **一步直投判定**(默认简历无弹窗,落地页 applysuccess.php?jobid=
  即成功;两步弹窗为另一形态,判定先认 URL 再找弹窗)+ 失败不耗额度。
  实投 3 条:徐工租赁/亚信(脚本一步直投)+ 惠威(用户误点,已落账防重复)。
  **验证码/安全验证 URL 命中 → 整轮停,此时不关标签不回列表(宁停勿冲)。**
- ❌ **无聊天功能**:51JOB PC Web 端没有消息/聊天入口(勘测全站扫描实证),
  HR 回复走**微信服务号/App**,不经过本 skill;没有也不做 chat.py。
  「立即沟通」`span.but` 疑似跳微信扫码,**永不纳入自动化**。
- ❌ 下期才做:翻页采集(本期只采当前页);弹窗内部精确选择器(待授权试水
  dump 固化)。

默认 `dry_run`:采集照跑照入账(dry_run 约束的是「真投」,本期本来没有真投能力)。

## 依赖

1. kimi-webbridge daemon(`~/.kimi-webbridge/bin/kimi-webbridge start`);
   会话 = config.json `webbridge.session` = `job51-job-hunter`。
   建设期/自测可临时覆盖:`WJ_WB_SESSION=job51-survey`(复用勘测登录态),
   正式跑不要带这个环境变量。
2. job-board skill(总账 + 浏览器锁,跨 skill 走 `board.py api` CLI 契约;
   路径只登记在 config.json `board.path`)。
3. job-persona skill(人设,路径登记在 `persona.path`)。
4. 登录态:账号已在 Chrome 里登录 51JOB。本 skill 永不自动登录、不绕验证码。

## 🔴 已犯过的错 —— 每次运行都要自查,不许重犯

51JOB 侧 1~9 为从 BOSS/智联版继承的同构教训,条条适用;
10 为本平台 2026-09-14 干跑建设期实测新坑。后续新坑追加在末尾并注明日期。

### 1. 「看一眼」不要用 `real-click` —— 它就是真实点击

`real-click` 走 CDP 发 isTrusted=true 的真实鼠标事件。读按钮在不在、文案是什么,
用 `eval` / `snap` / `page_text`,不要点。点击白名单(multi-platform-realsend 起):
**只许 `[data-send-target]`**(apply send 真发入口:先给目标按钮/简历项打标记
再点,mode=real 联锁)。「立即沟通」`span.but`(微信跳转)、翻页器
`.el-pagination`、收藏等一律不点;probe/dry/collect 全程零点击,详情走直拼
URL 导航。

### 2. 详情必须核对是「当前那张卡」的 —— 不核对就张冠李戴

详情 URL 是直拼的(`jobs.51job.com/{城市拼音}/{jobId}.html`),取 JD 前必须核对:
当前 URL 含该卡 jobId + 页面文本含卡片标题(same_job);不一致就不取这条的 JD。
「取不到 JD」可以补采,「取了别人的 JD」是脏数据,更糟。

### 3. `find_tab` 会在同域多标签间来回交替(继承 BOSS 2026-09-11 教训)

选页后**必须回读 `location.href` 核对**,不对就重试;别信 find_tab 的返回值。
51JOB 注意:we.51job.com(搜索)与 jobs.51job.com(详情)是两个子域,
选页分别用完整子域,不要用裸 `51job.com`。
列表读到 0 张卡时**先怀疑选错了标签页**,不是掉线。

### 4. 判「滚到底」不能只看「没动」(继承 BOSS 2026-09-11 漏采一半的教训)

`scroll_load` 的判据:贴到真实底部 + 连续 3 轮不涨卡,两条齐才算到底;
调用方看 `at_bottom`,轮数用尽 ≠ 采完。
⚠️ 51JOB 列表是**数字分页器不是无限滚动**(勘测实证滚到底卡片数不变)——
滚动只是把当前页懒加载卡片滚全,采更多要翻页,本期翻页未自动化。

### 5. 写屏幕阶段必须持浏览器锁

滚动、详情导航都是写屏幕动作,先 `store.browser_lock_acquire()`,
`finally` 里 release(collect.py 已内置,不要绕过它直接调 bridge 滚动/导航)。
读(eval/text/snap/shot)不需要锁。

### 6. 重试循环必须给「尝试」封顶,不是给「成功」封顶(继承智联 2026-09-14 教训)

详情取样每张卡每轮最多试 1 次,匹配与否都推进;总数 `detail_samples_per_round`
封顶(**2026-09-15 jd-gate-matching:先按人设 title_gate 宽门预筛,未命中的卡
零导航;命中必采,上限 3→6;读不到的落「边缘:待采样」+
meta.pending_sample 队列下轮优先补采**)。
不匹配就重试会把整个列表导航一遍 —— 白烧导航预算还刷风控画像。

### 7. 后台标签页滚动懒加载被节流 —— 写屏幕前先 `activate()`(继承智联 2026-09-14 实测)

标签页在后台(非激活)时懒加载被节流,`Page.bringToFront` 激活后正常。
`bridge.scroll_load` 开头和 collect 导航后都先 `activate()`。
(与 BOSS 版 2026-09-12 南京轮同坑:CDP 事件只派发给激活中的标签页。)

### 8. JD 正文可能含熔断词业务词 —— 详情页熔断只按 URL 判

「拖动」「滑块」是机械/硬件类岗位 JD 的正常用词。详情页跑熔断检测时
text 传空串、只按 URL 判(collect/apply 已钉死,selftest 有断言);
列表页才按全文判。

### 9. sensorsdata 是公司名盲区 —— 公司名只走 DOM `.cname`

sensorsdata JSON 里只有 `companyId`(数字),没有公司名。公司名必须读
DOM `.cname`;`.cname` 读不到时公司字段就是空,不要拿 companyId 充数。

### 10. Python 字符串拼接里写 `//` 注释 = SyntaxError,selftest 只读文本查不出来(2026-09-14)

apply.py v1 建成时 `PROBE_JS` 的多行字符串拼接之间误写了 JS 风格 `//` 注释,
整个文件从未能 import/执行(probe 从未真跑成功),而 selftest 只把 apply.py
当文本读、不做语法检查,所以 75/75 全绿也没暴露。2026-09-14 建 dry 时首次
真实执行才发现,已改回 `#`。**教训:脚本建成后必须至少跑一次
`python3 -c "import ast; ast.parse(...)"` 或直接执行 `--help`。**
另外:「南京·雨花台区」等非徐州岗位详情 URL 也能直拼(xuzhou 段照用,
实测 173012983 南京岗正常打开),JD 链接以 collect 落账值为准,dry 直接导航。

### 11. 真发按钮链三连坑 —— 隐藏骨架按钮/文案变体/新标签不 activate(2026-09-15)

首轮真发 2 连「弹窗未出现」,连环三坑逐个暴露:
① 可见申请按钮是 `div.apply-btn-new`,**`a.btn` 是弹窗骨架里的隐藏元素(0x0),
CDP 点了没反应** —— 永远点可见元素;
② 可见按钮文案有 variants:「立即申请」或「立即投递」(同一站点不同页不同
文案),只认一种就「标记按钮失败」;
③ 详情开**新标签**后必须 `activate()`(Page.bringToFront),否则 real-click
在后台标签落空(智联已犯过的错 15 同款)。
三坑修完后真发即通。**教训:点击目标必须「可见性+文案变体+标签激活」三验。**

### 12. 申请有两种形态 —— 一步直投与两步弹窗,判定先认 URL(2026-09-15)

账号已有默认简历时,点「立即投递」**不弹选简历弹窗**,直接提交并跳落地页
`jobs.51job.com/applysuccess.php?jobid=<jobId>`(权威成功判据,URL 含 jobid
防张冠李戴);两步弹窗(选简历→footer 确认)是另一形态。等弹窗等到超时会把
**已投成功误判成失败**(实战教训:徐工租赁/亚信两条落地页已成功,事件却记
失败,已人工改账)。判定顺序:先查 URL 落地页 → 再查弹窗可见。

### 13. 同页往返丢滚动+推荐流换批 —— 详情一律新标签往返(2026-09-15 用户新口径)

v1 同页往返(去详情+navigate 回列表)每次回列表**整页重载**:丢滚动位置,
且触发默认推荐排序换一批卡(collect 采到的通过岗到 send 时 not_in_list 空转)。
用户拍板新口径:**列表标签页全程不动**,详情由会话开新标签(navigate newTab,
等效点卡片开新标签且 daemon 可接管),读完/投完 `close_tab` 关掉、
`find_tab(列表完整 URL)` 切回 —— 列表零重载,滚动/批次原样;仍是「一个列表
标签 + 至多一个临时详情标签」(单列表页铁律)。另:失败路径不耗日额度
(send_count 只在终态达成时计数)。

## 技术底座

- **读数据:sensorsdata 优先,DOM 兜底**。卡片
  `div[sensorsname="JobShortExposure"]` 的 `sensorsdata` JSON 属性含
  jobId/jobTitle/jobSalary/jobArea/jobYear/jobDegree/jobTime(勘测实证,
  免解析文本);DOM `.jname/.sal/.cname/.tags` 只补 sensorsdata 缺的和整体兜底。
  JSON 损坏时解析器逐字段正则兜底(wj_parse.parse_sensors)。
- **详情 URL 直拼**:`jobs.51job.com/{城市拼音}/{jobId}.html`(勘测实测有效),
  城市拼音映射在 `wj_parse.CITY_PINYIN`,只放实测值(先徐州=xuzhou),
  表外城市直接拒绝,不许猜。
- **搜索 URL**:`we.51job.com/pc/search?keyword=<编码>&searchType=2&sortType=0`;
  URL 无城市参数(城市走账号意向地/cookie,参数名未验证,不猜)。
- **点击一律 `real-click`**(CDP 真实事件)——白名单:只许
  `[data-send-target]`(apply send 真发入口,先打标记再点,mode=real 联锁);
  probe/dry/collect 全程零点击;`click-css`(el.click(),isTrusted=false)
  只留作诊断对照。
- **多关键词轮换**(multi-platform-realsend):词表来源 config
  `search.words` 手动覆盖 > 人设 keywords 默认(`persona.py keywords`,
  经 `guard.resolve_words` 解析);进度落 board meta 的 rotation 键
  (queue/cur/done/no_new_streak,断点续跑);每条岗位落**来源搜索词**,
  send 队列按当前词筛选防串词;连续 2 轮采集 0 新卡或投完即切下一词。
- **节奏从严**:51JOB 风控画像未实测(勘测 7 次导航零风控不代表没有)。
  动作间隔 ≥20s 随机化、quiet hours 0:00~7:00 禁跑、单轮详情采样 ≤6
  (jd-gate-matching:只给宽门命中的卡花导航预算)、
  单标签复用(nav --same-tab)。数值唯一真源 = config.json `limits`,guard.py 直接读。

## 第 0 步:体检(每次运行先做)

```bash
cd job51-job-hunter   # 开发仓内为 dshjob/job51-job-hunter
python3 scripts/selftest.py                 # 必须全绿(不需要浏览器)
python3 scripts/bridge.py status            # daemon 连通 + 当前 session
python3 scripts/bridge.py session           # 正式跑应输出 job51-job-hunter
```

## 第 1 步:登录闸门与熔断(不可跳过)

- 登录主判据:`span.name-span`(头部用户名,勘测实测);
  反证 = body 文本出现「登录/注册」入口。
  **未登录 → 停下等用户人工登录**,不自动登录、不绕验证码
  (登录页 URL 未实测,推测 login.51job.com,人工完成)。
- 熔断词:URL 命中 `safe.` / `verify` / `intercept`,或文本命中
  `安全验证` / `滑块` / `拖动` 任一 → **立即停止一切浏览器动作,截图留证,报告用户**。
  collect/apply 每个写屏幕动作前后自动跑(collect 里是 `circuit_check`;
  详情页只按 URL 判,见「已犯过的错」8)。

```bash
python3 scripts/guard.py gate               # 时段闸门
python3 scripts/bridge.py eval "$(python3 scripts/guard.py check-login-js)"
```

## 第 2 步:采集 `collect.py`

```bash
python3 scripts/collect.py --kw AI产品经理 --city 徐州 --details 2
```

链路:导航(单标签 + `activate()`)→ 熔断+登录闸门 → 持锁 → 轻滚触发懒加载
→ 读卡片 sensorsdata JSON(DOM 兜底)→ **标题宽门预筛**(人设 title_gate
本地判,未命中的卡零导航)→ 命中者直拼 URL
`jobs.51job.com/xuzhou/<jobId>.html` 读 JD(核对 URL 含 jobId + 页面文本含
卡片标题,≤6 个/轮,每个导航间隔 ≥20s;读不到的落「边缘:待采样」+
meta.pending_sample 队列下轮优先补采;存量岗补采到 JD 显式回写)→
入总账(platform=job51,stage=discovered;查重 platform+公司+岗位)→
看板自动重渲染 → 运行仪表推看板。
**全程零点击**(不点卡片、不点申请、不点翻页)。

- `--kw` 搜索关键词;**不给则走多关键词轮换**(config `search.words` 手动
  覆盖 > 人设 keywords 默认;词 1 投完自动切词 2,连续 2 轮 0 新卡切词,
  进度落 board meta 断点续跑;无可用关键词直接拒跑)。
- `--details` 详情采样数(默认 6),硬顶 = config `limits.detail_samples_per_round`(6)。
- `--city` 只用于拼详情 URL 拼音(必须在 wj_parse.CITY_PINYIN,先只有徐州)。
- `--no-nav` 已在搜索结果页时复用,不重新导航。
- dry_run 也入账(与 BOSS/智联一致):发送状态记「未发送(干跑)」;
  每条岗位带**来源搜索词**(send 队列按词筛,防串词)。
- 本期只采当前页;翻页(`.el-pagination` 数字分页器)未纳入自动化。

## 第 2.5 步:匹配打标(match-rules,人设定规则、平台只执行)

- **collect 落账时逐岗判定**(经 `persona.py match-eval`):通过/边缘/排除
  写入「匹配状态」列,命中规则写进「匹配理由」(`;匹配:原因` 追加)。
- **投递只投「通过」**:apply dry / send 的目标都过滤匹配状态=通过;
  **边缘岗永不自动投**,send 每轮汇总边缘清单(公司/岗位/原因)报告用户,
  用户说「这岗投」(Agent set_job_fields 改为通过)或改词后重判。
- **改词即时生效**:用户说「把 X 加进匹配/排除」→ 写回人设 match_rules,
  下轮 collect/send 现读现判,四平台同规。
- **存量补判**:`collect.py --relabel` 免浏览器重判本平台已有记录
  (2026-09-15 起:无 JD 的宽门命中岗标「待采样」并重建 meta.pending_sample
  队列;**改词重开闭环**——调规则后已完结词出现新的「通过」待发岗即重开
  该词/重定向当前词,智联同日实战移植)
  (用落账时的岗位/薪资/公司/JD)。
- 判定语义/词表见 `../job-persona/SKILL.md`「匹配规则」节(唯一真源)。

## 第 3 步:投递 `apply.py`(probe / dry 不点;send 真发双闸门)

```bash
python3 scripts/apply.py probe                          # 侦察当前页(需在详情页)
python3 scripts/apply.py probe --url https://jobs.51job.com/xuzhou/<jobId>.html
python3 scripts/apply.py dry --max 3                    # 干跑预演(只读断言,不点)
python3 scripts/apply.py send --max 1                   # 🔴 真发(需 mode=real,默认被拒)
```

`probe` 只读输出:「立即申请」`a.btn` 文案列表、选简历弹窗
`.apply-component-resume-dialog`(存在性/可见性/正文/footer
`.apply-component-resume-dialog-footer`)、「立即沟通」`span.but` 与
微信扫码提示的存在性。**不点**。真投要等:① 实证投递确认后行为
(成功态/是否验证码)② 用户对 51JOB 明确说「可以真投」——不沿用其他平台授权。

`dry` 干跑预演(2026-09-14 实测 3/3 通过):对总账 job51 discovered 且
**话术为空**的岗位(collect 落账时已写发送状态「未发送(干跑)」,不能按
发送状态筛),逐个导航详情页 → 熔断(只按 URL 判)→ 首次详情页后登录闸门
→ **只读**断言「立即申请」`a.btn`(文案含「立即申请」)+ 弹窗骨架存在 →
投递拟稿 → `store.set_job_fields` 落「未发送(干跑)」+ 话术列 + `add_event`。
断言失败落「失败」继续下一个;单轮数走 `detail_sample_cap`(≤6)。
结束打印汇总 JSON。看板可见「未发送(干跑)」+ 拟稿。

### 🔴 投递真发 `apply.py send`(multi-platform-realsend,2026-09-14;列表页锚定改版)

**双闸门缺一不可**:① CLI 走 `send` 子命令(本身就是真发入口);②
config.json `mode=real`。默认 dry_run 时代码级直接拒绝(`拒绝真发`,
selftest 第 10 节有负向实测)。`mode` 切 real 的唯一前提 = 用户对 51JOB
单独明确说「可以真发」(由 Agent 改一次 config 并追加 `进度记录.md`);
改回 dry_run 随时可整体停投。首次真发一律 `--max 1` 单岗试水。

**列表页锚定流程**(2026-09-14 用户口径,全平台统一:搜索出列表 → 看这一批
卡片 → 匹配的进详情 → 点「立即申请」→ 回列表继续下一张;**不盲跳详情页**):

1. 统一序列:时段闸门 → mode 联锁 → 多关键词轮换取当前词(队列与词绑定,
   防串词)→ 日发送额度预检(config `limits.daily_greeting`,默认 10)→
   登录闸门 → **一次**导航列表搜索 URL(collect 同款 `wp.search_url(当前词)`;
   搜索 URL 无城市参数,城市只用于拼详情 URL)→ 持浏览器锁;
2. 逐岗:列表卡片定位 —— 读全部 `.joblist-item` 的 sensorsdata,按 **jobId
   精确匹配**(jobId 从岗位记录 JD链接 `jobs.51job.com/{拼音}/{jobId}.html`
   正则取,「备注」列 `jobId=` 兜底);找不到 → 滚一屏再找 → 仍无 → skip
   (not_in_list,可能已翻页/下架);定位到 → same-tab 导航详情 URL
   (pace ≥20s)→ 熔断复检(**只按 URL 判**,坑 8)→ 详情 URL 含 jobId
   核对(坑 2 防张冠李戴)→ 额度复检 → 两步申请(下述)→ 落账 →
   **navigate 回列表搜索 URL**(navigate 不算点击)→ pace → 下一岗;
3. 每岗导航 = 2 次(去+回),`--max` 默认 1;finally 清标记、释放锁。
   点卡会**开新标签**切走焦点(2026-09-14 实证,见 references 补充章节),
   所以同页往返用 navigate 不点卡;新标签方案(close_tab + find_tab)只是
   备选备注,不实现。

**弹窗两步投递 + 四相回读**(页面回读为唯一成功判据,不凭点击返回 ok 记账):

1. 点「立即申请」`a.btn` 后,① 弹窗 `.apply-component-resume-dialog` 可见
   (display/visibility/尺寸三判)= 第一步达成,记 event;
2. ② dump 弹窗内部结构(textContent 前 500 字 + 子元素 tag.class 轮廓)进
   结果 JSON —— **弹窗内部简历项选择器未勘测**,这是试水取证的唯一出口,
   结果 JSON 回写 references 后才能固化精确选择器;
3. ③ 启发式找「形似简历项」(li/label/单选复选容器且文案含「简历」、文案短)
   点第一个;**找不到就记失败(弹窗内部未实证,待试水固化)并保留 dump,
   不盲猜硬点**;
4. ④ 点 footer `.apply-component-resume-dialog-footer` 里文案「立即申请」的
   按钮(取文案最短者=按钮本体)→ 等待 3s → **弹窗隐藏且 URL 无熔断词**
   才算成功,`store.mark_sent`(发送状态=已发送+发送时间+阶段 greeted,
   board 内置回读断言);弹窗未关闭 = 记失败(判据待人工固化),跳下一条。

**异常分级**:按钮/骨架/简历项未找到、弹窗未出现/未关闭、详情 URL 核对
不符 = 记失败,**navigate 回列表**跳下一条,不重试猛冲;**任何验证码/
安全验证 URL 命中(熔断词 safe./verify/intercept)= 整轮停,此时不回列表**
(停止一切浏览器动作),截图留证报告用户,宁停勿冲。日额度用尽 = 整轮停,
明日再战。逐岗结束后做词终态判断(该词无待投岗位且队里还有下一词 →
标记投完,下一轮自动切词),运行仪表推看板(send_word/send_sent/send_failed)。

## 🔴 硬闸门(不可绕过)

1. 未登录 → 停下等用户;永不自动登录、不绕验证码。
2. 熔断词命中 → 立即停止,截图留证,报告用户。
3. quiet hours 0:00~7:00 禁跑(`WJ_HOURS_OVERRIDE=1` 只有用户当场明确说
   「不要定时,直接执行」才允许,自动化场景禁止)。
4. 动作间隔 ≥20s 随机化;单轮详情采样 ≤6(仅宽门命中卡);单标签复用。
5. 点击白名单(multi-platform-realsend):只许 `[data-send-target]`
   (apply send 真发入口,mode=real 联锁);「立即沟通」`span.but`(微信跳转)、
   翻页、收藏一律不点;probe/dry/collect 全程零点击。
6. 真发双闸门:send 子命令 + config `mode=real` 缺一不可;默认 dry_run 拒绝。
   验证码/安全验证出现 → 整轮停,不绕不重试。
7. 写屏幕阶段持 `~/.job-board/browser.lock`(send 全程持锁,finally 释放)。
8. 阶段机:intent 及以后只由用户口述推进(board 层强制 by_user=True)。

## 干跑模式(默认)

config.json `mode=dry_run`。采集照跑照入账(发送状态「未发送(干跑)」),
看板照常重渲染。`apply.py dry` 干跑预演落「未发送(干跑)」+ 话术列拟稿,
全程不点。`apply.py send` 真发代码已建成但被 mode 联锁挡住(dry_run 下
代码级拒绝,页面零动作);切 real 需用户对 51JOB 单独说「可以真发」。

## 参考文档

- `references/job51-survey-2026-09-13.md` —— 勘测详本(选择器/URL 唯一来源)
- `../../看板数据/多平台步骤登记.md` 51JOB 章 —— 速查
- boss-job-hunter/SKILL.md、zhilian-job-hunter/SKILL.md —— 结构模板与同构教训

## 已知限制(不要假装能做)

1. **无 Web 聊天**:HR 回复走微信服务号/App,不经过本 skill;「立即沟通」
   疑似跳微信扫码,永不纳入自动化(勘测报告第 5 节)。
2. 「立即申请」点击后的弹窗交互、投递确认后行为(成功态/是否验证码)
   未实测 —— send 真发链已按列表页锚定口径建成(2026-09-14)但默认
   mode=dry_run 代码级拒绝;弹窗**内部**简历项选择器未勘测,授权试水时靠
   send 的 dump 取证固化,找不到简历项记失败不硬点。
3. 城市拼音只实测了徐州(xuzhou);其余城市未支持,补法:看该城市任一岗位
   的详情 URL 城市段,补进 `wj_parse.CITY_PINYIN`。
4. 搜索 URL 城市/筛选参数名未验证(城市走账号意向地/cookie)——
   想采别的城市,先在页内人工切城市,再 `--no-nav` 采集。
5. 本期只采当前页,翻页未自动化;每页条数上限未验证(勘测样本 10 条/页)。
6. 详情 JD 取的是详情页整页文本(更细的 JD 子选择器未勘测,不猜),含少量页面噪声。
7. 登录页 URL 未实测(已登录不便退出验证)。
8. sensorsdata 命中依赖卡片渲染该属性;滚动触发懒加载后仍缺时退化 DOM 兜底
   (无 jobId → 拼不了详情 URL,该条跳过详情取样)。
