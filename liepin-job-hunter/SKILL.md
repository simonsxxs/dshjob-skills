# 猎聘自动找工作(liepin-job-hunter)

> 项目级 skill,2026-09-14 建(liepin-hunter-v1,隶属 multi-platform-expansion)。
> 结构对标 boss-job-hunter / zhilian-job-hunter;事实唯一来源 =
> `references/liepin-survey-2026-09-13.md`(2026-09-13 实测勘测 + 两轮补测)。
> **未勘测的页面结构不猜、不写死。**

## 这个 skill 干什么

在猎聘(liepin.com)上半自动找工作。猎聘是猎头直连渠道,但**风控四平台最严**
(~10 次导航即账号级短信拦截,已实录一次,见「已犯过的错」第 1 条)。
本期(v1)能力边界:

- ✅ **采集** `collect.py`:拼 URL 搜索(`/zhaopin/?key=&dq=`)→ URL 参数
  `currentPage`(从 0 起)翻页(**不点分页器**)→ 语义锚点读卡片 +
  `data-tlg-ext` 解码 jobId/jobKind → 详情取样核对(按 kind 拼详情 URL,
  URL 含 jobId + 标题一致才取 JD)→ 入 job-board 总账(platform=liepin,
  stage=discovered),看板自动重渲染。**全程零点击。**
- ✅ **打招呼侦察** `greet.py probe`:只读打印详情页「聊一聊」按钮
  (`div.job-apply-operate a.btn-main`)与 data-params **键名**。**不点**——
  点击后行为未实测(data-params 带 imId/imUserType,预判开站内 IM 弹层)。
- ✅ **打招呼干跑预演** `greet.py dry`(2026-09-14,multi-platform-dryrun):
  对总账 discovered 且话术为空的岗位逐个导航详情页,**只读**断言「聊一聊」
  (`div.job-apply-operate a.btn-main`)存在 → 拟稿 → 落总账
  (发送状态=未发送(干跑),话术列存拟稿,事件记录)。**全程不点「聊一聊」**;
  safe 熔断最高优先级继承,导航间隔 ≥60s,单轮 ≤2(detail_sample_cap)。
- ✅ **真发「聊一聊」** `greet.py send --max 1`(2026-09-14,multi-platform-realsend,
  列表页锚定,代码已建、默认锁死):双闸门缺一不可 —— CLI send 子命令 + config.json
  `mode=real`(`mode=dry_run` 时代码级拒绝,require_real_mode 先于一切闸门)。
  **须用户对猎聘单独明确说「可以真发」才允许切 real(不沿用 BOSS/智联授权),
  且首次试水必须用户在场**(风控四平台最严,~10 次导航即账号级短信拦截)。
  流程口径(2026-09-14 用户指定,全平台统一):一次导航搜索列表 → 按卡片根
  `data-tlg-ext` 解码 jobId 定位卡片 → **CDP 悬停唤出卡内「聊一聊」直达发送
  (零导航,路径A,2026-09-14 深夜实证)**;卡内无按钮才走详情页 `a.btn-main`
  兜底(路径B,算导航预算 ≤2)。real_click 唯一白名单目标 = `[data-send-target]`
  (路径A卡内聊一聊 / 路径B详情聊一聊,先打标记再点);详见下文「第 4 步:真发」。
- ✅ **多关键词轮换**:collect 不给 `--kw` 时自动取词表(config.search.words
  覆盖 > 人设 keywords),词 1 投完自动切词 2;每条岗位落「来源搜索词」,
  send 队列与当前词绑定防串词;无可用关键词直接拒跑。
- ❌ **聊天回复链不在本期(非目标)**:猎聘无独立聊天页,沟通入口是全站嵌入
  IM 弹层(Module Federation 微前端)。2026-09-14 补测:关广告后可信点击真入口,
  弹层仍是 60×0 空容器不挂载——推测风控后 IM 后端仍限制本账号(被拦的正是
  contact-list API)。**弹层内部结构(会话列表/输入框/发送钮)未勘测到,
  回复链待 IM 补测通了再立项接入**,skill 内没有也不许出现 chat.py
  或任何发送 IM 消息的代码路径。
- ❌ 非目标:「投递简历」直投路径(是否存在未覆盖,3 个详情页样本均未见
  投递按钮,推测投递在 IM 内完成,未验证)。

默认 `dry_run`:采集照跑照入账(dry_run 约束的是「发消息」,本期本来没有发送能力)。

## 依赖

1. kimi-webbridge daemon(`~/.kimi-webbridge/bin/kimi-webbridge start`);
   会话 = config.json `webbridge.session` = `liepin-job-hunter`。
   建设期/自测可临时覆盖:`LP_WB_SESSION=liepin-survey`(复用勘测登录态),
   正式跑不要带这个环境变量。
2. job-board skill(总账 + 浏览器锁,跨 skill 走 `board.py api` CLI 契约;
   路径只登记在 config.json `board.path`)。
3. job-persona skill(人设,下期 prepare 用;路径登记在 `persona.path`)。
4. 登录态:账号已在 Chrome 里登录猎聘。本 skill 永不自动登录、不绕验证码——
   **safe.liepin.com 短信验证只能用户本人完成,skill 绝不尝试绕过。**

## 🔴 已犯过的错 —— 每次运行都要自查,不许重犯

### 1. ~10 次导航即账号级风控拦截(2026-09-13 事故实录,本平台第一铁律)

2026-09-13 勘测序列:首页加载 → 3 次搜索 URL 导航 → 点分页 + 2 次 currentPage
导航 → 打开 2 个详情页正常 → 打开第 3 个详情页时,被重定向到
`https://safe.liepin.com/v/intercept/verifysms?...`。**约 10 次导航 + 3 个详情页**
即触发。拦截是**账号级、全站生效、无预警**:此后任何新导航(首页、搜索页)
全部被重定向到验证页,已加载标签页里的后台 API 轮询(IM 未读数)也被拦截并
连累所在标签页跳转。验证页要求短信验证(账号 151****5002),只能用户本人完成。

由此产生的本 skill 硬设计(selftest 逐条钉死):
- **每个浏览器动作前后查 `location.hostname`**,命中 `safe.liepin.com` 立即
  停止一切动作、截图留证、记录冷却期、报告用户,**绝不重试**。
- **冷却期 24h**:熔断即写 `state/risk-state.json`,24h 内 collect/greet 拒跑。
- **节奏四平台最严**:导航间隔 ≥60s 随机化、单轮导航 ≤8(事故水位 ~10,
  留余量)、详情取样 ≤2(每个详情 = 去+回 2 次导航)、quiet hours 0:00~7:00。
- 数值唯一真源 = config.json `limits`,改大前先重读本节。

### 2. 中文城市名直接空结果 —— 城市码必须数字、必须实测(2026-09-13)

`dq=上海` 返回「非常抱歉!暂时没有合适的职位」,`dq=020` 正常。
`CITY_CODES` 只放实测码(上海=020);表外城市 `search_url` 直接拒绝,不许猜。
补码法:导航 `/zhaopin/?key=<词>`(不带 dq),页面城市筛选选目标城市后读
地址栏 dq/city 参数。猎聘码沿用区号体系(北京=010),但**每个码都必须实测
过一次才许进表**。徐州码建设期无浏览器窗口未实测,待补。

### 3. 卡片 class 全是构建哈希 —— 解析只用语义锚点 + 文本序/正则

卡片内层 class 形如 `_40108RMa4s`(前缀 `_40108` 每次部署可能变)。
稳定锚点只有语义片段:`job-card-pc-container` / `job-detail-box` /
`job-card-right-box` / `recruiter-info-box`。`CARD_EXTRACT_JS` 只用语义锚点
取**叶子元素文本段**(叶子 = 无子元素的节点),字段分类/标题切分/公司划界
全部在 Python 侧做。页面改版(锚点失效)即需复核,selftest 有锚点断言。

### 4. `textContent` 会把相邻元素文本无缝粘连 —— 取叶子段不取整框文本

`<div>A</div><div>B</div>` 的 textContent 是 `"AB"`,没有分隔符,文本序解析
被粘死(「AI产品经理18-25k3年以上」)。所以 JS 侧取叶子元素文本段数组,
Python 按段分类;段内仍可能粘(标题+薪资同一片叶子),标题切分做了
「字段模式起始位置截断」兜底。

### 5. kind=2 详情 URL 要拼「19」前缀(2026-09-13 实测)

`jobKind=2`(企业直招)详情 = `/job/19<jobId>.shtml`
(实测 jobId=84471501 → /job/1984471501.shtml);`jobKind=1`(猎头)=
`/a/<jobId>.shtml`。kind 表外的值不许猜,退卡片 href(已带完整追踪参数)。
岗位 ID 最稳取法 = 卡片根 `data-tlg-ext`(URL 编码 JSON)解码取 jobId/jobKind。

### 6. 翻页参数是 `currentPage`(从 0 起),`curPage` 无效(2026-09-13 实测)

实测 `curPage` 不生效,正确参数名是 `currentPage` 且**从 0 开始**
(currentPage=2 → 分页器激活第 3 页)。翻页一律拼 URL 导航,不点分页器
(点分页器 = 点击动作 + React 行为不可测)。

### 7. 首页每次必弹「金卡超值购」广告 —— 操作前先探测(2026-09-14 补测)

广告 `div.adslot-sdk-dialog-modal`(内容嵌 iframe wow.liepin.com)遮罩盖满视口,
点击会落在遮罩上(补测点 IM 入口即被它挡掉)。关闭钮
`i.adslot-sdk-dialog-close-bottom`,**存在才点**。本期采集/侦察全程零点击、
纯 DOM 读取不受遮罩影响,所以 collect 只探测报告不点;`guard.AD_CLOSE_JS`
备给下期有点击动作的流程(先关广告再操作)。

### 8. 全站有两个 IM 入口元素,一个是空壳(2026-09-14 补测)

真入口 = 首页右侧栏「我的沟通」`div.im-ui-basic-entry-title`;
`div.im-ui-basic-entry` 是 display:none 的空壳,**不是入口**。将来做回复链
补测时别点错。

### 9. 风控后 IM 弹层不挂载 —— 不硬试(2026-09-14 补测;2026-09-15 复测仍未挂载)

关广告后可信点击真入口,弹层容器仍是 60×0、0 子节点。推测风控后 IM 后端
仍限制本账号(被拦的正是 contact-list API)。按规矩没有第二次点击。
**2026-09-15 复测(用户告知账号风控已解除)**:登录/无广告/无 safe 拦截、
入口可见可点,但 `im-ui-chat-modal-container` 仍 60×0、0 子节点 —— IM 弹层
仍未挂载。验证路径:用户手动点一次「我的沟通」,能开则补测自动化路径;
不能开 = 平台侧仍限。回复链立项以补测通过为前提(不变)。

### 10. 继承的同构教训(BOSS/智联实踩,同样适用)

- 选页后必须回读 `location.href` 核对,别信 find_tab 返回值(BOSS 2026-09-11)。
  猎聘注意 www.liepin.com(搜索/详情)、c.liepin.com(简历/个人中心)、
  safe.liepin.com(风控)是三个域,选页用完整域。
- 「看一眼」不要用 real-click,它就是真实点击(CDP isTrusted=true)。
  红线(白名单口径,multi-platform-realsend):real_click 唯一目标 =
  `[data-send-target]`(greet send 真发路径);分页器、卡片、「聊一聊」原按钮、
  广告关闭钮、IM 入口一律不点;probe/dry/collect 全程零点击。
- 后台标签懒加载被节流,导航后先 `activate()`(智联 2026-09-14)。
- 详情取样每张卡最多试 1 次,不匹配也推进(智联 2026-09-14:不匹配不计次
  会把整个列表点一遍,白烧导航预算还刷风控画像)。
- 写屏幕阶段(全部导航)持 `~/.job-board/browser.lock`,`finally` 里释放。

### 11. 列表卡片的「聊一聊」要悬停才渲染 —— 先悬停再找(2026-09-14 深夜实证)

列表页卡片静态 DOM 里**没有**「聊一聊」文本(不渲染或隐藏);CDP
`Input.dispatchMouseEvent`(type=mouseMoved,button:none)悬停卡片中心后,
**1 秒内**卡内浮现可见 `<span>聊一聊</span>`——叶子 span **无 class**,定位只能
按卡内文本**恰等**「聊一聊」。所以 send 的路径A必须是:悬停(只发 mouseMoved,
绝不 press)→ 等 1s → 找叶子 → 打标记 → 真点;不能上来就 querySelector。
悬停唤出的文案若已是「已沟通/继续沟通」= 已联系过,跳过不重复打扰。

## 技术底座

- **卡片解析零 class 依赖**:语义锚点 + 叶子文本段 + Python 侧正则
  (薪资 `\d+-\d+k(·N薪)?`、经验 `\d+年以上`、学历、城市 `【...】`)。
- **薪资明码文本**,无字体反爬 —— 勿照抄 BOSS 的 decode_salary。
- **翻页拼 URL**(`currentPage` 从 0),不点分页器;单标签复用(nav --same-tab)。
- **导航预算记账**:collect 内 `nav_count` 硬顶 = config `limits.navs_per_round`(8),
  详情「去+回」计 2 次,预算不足即停止取样/翻页,不硬撑。
- **safe 熔断最高优先级**:`circuit_check` 先查 hostname 再查通用熔断词
  (safe./verify/intercept + 安全验证/滑块/拖动,与兄弟平台同清单)。
- **节奏从严**:间隔 ≥60s 随机化、quiet hours 0:00~7:00 禁跑、详情 ≤2。
  数值唯一真源 = config.json `limits`,guard.py 直接读。

## 第 0 步:体检(每次运行先做)

```bash
cd liepin-job-hunter  # 开发仓内为 dshjob/liepin-job-hunter
python3 scripts/selftest.py                 # 必须全绿(不依赖浏览器)
python3 scripts/bridge.py status            # daemon 连通 + 当前 session
python3 scripts/bridge.py session           # 正式跑应输出 liepin-job-hunter
```

## 第 1 步:登录闸门与熔断(不可跳过)

- 登录主判据:`span.header-quick-menu-username`(右上角用户名,勘测实证)。
  **未登录 → 停下等用户人工登录**,不自动登录、不绕验证码
  (登录页 URL 未勘测,推测 passport 系子域,人工完成)。
- 熔断:`location.hostname === 'safe.liepin.com'` **最高优先级**;再通用熔断词
  (URL 侧 safe./verify/intercept,文本侧 安全验证/滑块/拖动)。
  命中任一 → 立即停止一切浏览器动作,截图留证,记录冷却期,报告用户。
  collect/greet 每个动作前后自动跑。
- 冷却期:`guard.py cooldown` 读 `state/risk-state.json`;距上次风控 <24h 拒跑。
  用户人工解封后,也要等冷却期过了再跑采集(解封后配额是否恢复未实测)。

```bash
python3 scripts/guard.py gate               # 时段 + 冷却期总闸门
python3 scripts/guard.py check-safe "$(python3 scripts/bridge.py eval 'location.hostname' | tr -d '\"')"
python3 scripts/bridge.py eval "$(python3 scripts/guard.py check-login-js)"
```

## 第 2 步:采集 `collect.py`

```bash
python3 scripts/collect.py --kw AI产品经理 --city 上海 --pages 1 --details 2
python3 scripts/collect.py --city 上海            # 不给 --kw:走多关键词轮换
```

链路:总闸门(时段+冷却期)→ 导航(单标签 + activate,记预算)→
safe 熔断 + 登录闸门 + 广告探测(只报告不点)→ 持锁 →
URL 参数 currentPage 翻页采集(语义锚点 + data-tlg-ext)→
详情取样(按 kind 拼 URL 导航,核对 URL 含 jobId + 页面文本含卡片标题,
≤2 个,每个导航间隔 ≥60s,取样后导航回列表)→
入总账(platform=liepin, stage=discovered;查重 platform+公司+岗位)→
看板自动重渲染 → 运行仪表推看板。**全程零点击。**

- `--pages` 翻页数(默认 1;受导航预算 ≤8 硬顶,每页 1 次导航)。
- 不给 `--kw` 走多关键词轮换(multi-platform-realsend):词表 =
  `config.search.words` 手动覆盖 > 人设档案 `persona.py keywords`(默认);
  词 1 投完自动切词 2(连续 2 轮采集 0 新卡即该词终态),进度落 board meta
  支持断点续跑;每条岗位落「来源搜索词」,greet send 队列与当前词绑定防串词;
  无可用关键词直接拒跑(先做人设关键词分析或手填 config)。
- `--details` 详情取样数,硬顶 = config `limits.detail_samples_per_round`(2);
  每个详情吃 2 次导航预算(去+回)。
- `--no-nav` 已在搜索结果页时复用,不重新导航。
- dry_run 也入账(与 BOSS/智联一致):发送状态记「未发送(干跑)」。
- ⚠️ 一轮完整采集(1 页 + 2 详情)≈ 5 次导航 × ≥60s ≈ 5 分钟以上,这是
  故意的,不要嫌慢改参数。

## 第 2.5 步:匹配打标(match-rules,人设定规则、平台只执行)

- **collect 落账时逐岗判定**(经 `persona.py match-eval` 子进程,不碰浏览器):
  通过/边缘/排除写入「匹配状态」列,命中规则写进「匹配理由」
  (`;匹配:原因` 追加,猎头/在线状态等原信息保留)。
- **投递只投「通过」**:greet dry / send 的目标都过滤匹配状态=通过;
  **边缘岗永不自动投**,send 每轮汇总边缘清单(公司/岗位/原因)报告用户,
  用户说「这岗投」(Agent set_job_fields 改为通过)或改词后重判。
- **改词即时生效**:用户说「把 X 加进匹配/排除」→ 写回人设 match_rules,
  下轮 collect/send 现读现判,四平台同规。
- **存量补判**:`collect.py --relabel` 免浏览器重判本平台已有记录
  (不动 Chrome、不进冷却期/导航预算;用落账时的岗位/薪资/公司/JD)。
- 判定语义/词表见 `../job-persona/SKILL.md`「匹配规则」节(唯一真源)。

## 第 3 步:打招呼侦察/干跑 `greet.py`(probe / dry 全程不点;真发见第 4 步)

```bash
python3 scripts/greet.py probe                          # 侦察当前页(需已在详情页)
python3 scripts/greet.py probe --url https://www.liepin.com/a/<jobId>.shtml
python3 scripts/greet.py dry --max 2                    # 干跑预演(只读断言,不点;≥60s)
```

`probe` 只读输出:「聊一聊」`div.job-apply-operate a.btn-main` 存在性、文案、
`data-selector`、data-params **键名**(不打印值,recruiterId/imId 属账号上下文)、
右侧招聘者卡 `section.recruiter-container a.btn-chat`、收藏钮。
**不点**。真发「聊一聊」(第 4 步)只差一道前置:用户对猎聘明确说
「可以真发」(不沿用 BOSS/智联的授权);点击后行为以 IM 弹层挂载为回读判据,
弹层不挂载即记失败不重试(不是真发的前置条件)。

`dry` 干跑预演(2026-09-14 实测 2/2 通过,safe 零命中):时段+冷却期总闸门
→ 对总账 liepin discovered 且**话术为空**的岗位逐个导航详情页(activate +
≥60s pace)→ 每动作前后 `circuit_or_die`(safe 命中即整轮停止并记录冷却,
不像按钮断言失败那样继续)→ 首次详情页后登录闸门 → **只读**断言「聊一聊」
存在且文案含「聊一聊」→ 拟稿 → `store.set_job_fields` 落「未发送(干跑)」+
话术列 + `add_event`。断言失败落「失败」继续;单轮数走 `detail_sample_cap`(≤2)。
结束打印汇总 JSON。看板可见「未发送(干跑)」+ 拟稿。

## 第 4 步:真发「聊一聊」 `greet.py send`(multi-platform-realsend,列表页锚定)

```bash
python3 scripts/greet.py send --max 1     # 🔴 双闸门 + 须用户在场
```

**双闸门(缺一不可)**:① CLI 用 `send` 子命令;② config.json `mode=real`。
`mode=dry_run`(默认)时 `guard.require_real_mode()` **先于时段/冷却期/浏览器
一切动作**直接拒绝(exit 非零)。切 real 的唯一前提 = 用户对猎聘单独明确说
「可以真发」(不沿用 BOSS/智联授权),由 Agent 改一次 config.json 并追加
`进度记录.md`;改回 dry_run 随时整体停发。

**流程口径(2026-09-14 用户指定,全平台统一)**:搜索出列表 → 看这一批卡片 →
匹配的定位卡片 → 采集 → 点「聊一聊」→ 留在列表 → 下一张。整轮只导航**一次**
搜索列表页,之后以**零导航投递为主**(卡内直达,路径A)。

**统一序列**:mode 联锁 → 时段 → 冷却期(24h)→ 轮换词(队列与词绑定防串词)→
日额度预检(daily_greeting,默认 10)→ 登录闸门 → **一次**导航搜索列表
(`lp.search_url(词, 城市)`,城市码表外直接拒绝)+ activate + `pace_sleep`
(≥60s)+ `circuit_or_die(列表导航后)`→ 广告遮罩探测 → 持
`~/.job-board/browser.lock` → 逐岗(≤2,`min(max_n, 2)`):

1. **定位卡片**:卡片根 `data-tlg-ext`(URL 编码 JSON)解码 jobId,与总账
   JD链接正则取出的 jobId 比对(`/a/<id>.shtml` 直取、`/job/19<id>.shtml`
   剥 19 前缀);对不上退标题 `same_job` 兜底。找不到 → skip(not_in_list),
   **不翻页、不烧导航预算**(列表 42 卡基本覆盖当前词的待发岗)。
2. **路径A(主,零导航)**:`circuit_or_die(悬停前)` → CDP 悬停卡片中心
   (`Input.dispatchMouseEvent` mouseMoved,button=none,**绝不 press**;坐标取法
   与 real_click 同源,scrollIntoView instant)→ 等 1s 卡内浮现「聊一聊」叶子
   span(无 class,按卡内文本恰等定位;未悬停不渲染,2026-09-14 深夜实证)→
   标记 `[data-send-target]` → `circuit_or_die(点击前,最后一道)` →
   `real_click`(CDP isTrusted=true,白名单唯一目标)→ sleep 3 →
   `circuit_or_die(点击后)` → 弹层判据。卡内文案已是「已沟通/继续沟通」→
   跳过不重复打扰。
3. **路径B(兜底,吃导航预算)**:悬停后卡内无「聊一聊」(no-chat-in-card)→
   预算预检(详情去+回 2 次 ≤ nav_budget 2)通过才 same-tab 导航详情页,走既有
   `div.job-apply-operate a.btn-main` 断言 + 文案去重(SKIPPED_TEXT)+ 标记 +
   点击 + 弹层判据 → 回列表;预算尽 → skip(nav_budget)。卡片消失/DOM 读取
   异常 → 保守记失败,不盲走兜底。
4. **权威回读判据(不凭点击返回 ok 记账)**:站内 IM 弹层
   `div.im-ui-chat-modal-container` 存在且 `childElementCount > 0` → 成功
   (board.mark_sent)。容器零子节点(2026-09-14 实测 60×0,风控后遗)→
   落账「失败(IM 弹层未挂载)」,**不重试、不二次点击**,留人工接管。弹层挂载
   后按 CDP Esc 关闭(非业务键,不点任何按钮;Esc 关不掉时下一岗会自动退化
   路径B,详情去回后列表全新,自愈不硬试),留在列表继续下一张。
5. 岗间长尾 `pace_sleep`(≥60s)。

**导航预算**:整轮岗数 ≤2(`min(max_n,2)`,spec 真发口径);路径B 另有兜底
导航池 ≤2(去+回=1 组,`guard.nav_cap(2)`)——路径A 零导航,正常一轮总导航 =
1(列表);最坏 1+2=3,仍远低于事故水位 ~10。

**广告遮罩即停**:列表页若探测到 `adslot-sdk-dialog-modal`(勘测实证遮罩盖满
视口,补测点 IM 入口即被它挡掉),悬停/点击坐标会落在遮罩上 → **宁停勿冲**,
停下让用户人工关闭后重跑(不点白名单外的广告关闭钮)。

**熔断铁律**:send 路径 `circuit_or_die` 包夹(列表导航后/悬停前/断言后/
点击前/点击后);任何 safe.liepin.com 命中 → 走既有 `record_circuit` + 截图 +
SystemExit,**绝不重试**;熔断即整轮停,后续岗不烧导航预算。

**试水(用户说「可以真发」后的第一次)必须用户在场且明确知晓风险**
(2026-09-13 事故实录:约 10 次导航 + 3 详情页 = 账号级短信拦截,全站连坐)。
试水产生的点击后行为/判据证据(卡内直达是否真等价 a.btn-main、Esc 能否关掉
弹层)回写 `references/` 后才允许小批量。触发 safe.liepin.com 即记录冷却 24h
并向用户报告,不第二次尝试。

## 🔴 硬闸门(不可绕过)

1. **safe.liepin.com 命中即停**:每个动作前后查 hostname,命中立即停止一切
   动作、截图、记录冷却期、报告用户,绝不重试、绝不绕过。
2. **冷却期 24h**:风控解封后 24h 内不跑采集(`state/risk-state.json` 记账)。
3. 未登录 → 停下等用户;永不自动登录、不绕验证码。
4. quiet hours 0:00~7:00 禁跑(`LP_HOURS_OVERRIDE=1` 只有用户当场明确说
   「不要定时,直接执行」才允许,自动化场景禁止)。
5. 动作间隔 ≥60s 随机化;单轮导航 ≤8;单轮详情取样 ≤2;单标签复用。
6. 浏览器点击红线(白名单口径):`real_click` 唯一允许目标 =
   `[data-send-target]`(greet send 真发「聊一聊」:路径A 卡内聊一聊 / 路径B
   详情页聊一聊,双闸门 + circuit_or_die 包夹,先打标记再点);其余一切按钮
   (分页器/卡片/聊一聊原按钮/广告关闭钮/IM 入口/收藏)永不点。
   悬停唤出卡内按钮走 CDP mouseMoved(非点击),也只允许悬停卡片本身。
   probe/dry/collect 全程零点击。
7. 写屏幕阶段持 `~/.job-board/browser.lock`。
8. 阶段机:intent 及以后只由用户口述推进(board 层强制 by_user=True)。

## 干跑模式(默认)

config.json `mode=dry_run`。采集照跑照入账(发送状态「未发送(干跑)」),
看板照常重渲染。`greet.py dry` 干跑预演落「未发送(干跑)」+ 话术列拟稿,
全程不点、safe 熔断继承。真发代码(`greet.py send`)已建但被 mode 联锁锁死:
`mode=dry_run` 时 `--send` 语义的 send 子命令直接拒绝(exit 非零,页面零动作),
只有用户对猎聘单独说「可以真发」、Agent 把 mode 切 real 后才放行(切换记录
追加 `进度记录.md`);改回 dry_run 随时整体停发。

## 参考文档

- `references/liepin-survey-2026-09-13.md` —— 勘测详本(选择器/URL/风控实录唯一来源)
- `../../看板数据/多平台步骤登记.md` 猎聘章 —— 速查
- zhilian-job-hunter/SKILL.md、boss-job-hunter/SKILL.md —— 结构模板与同构教训

## 已知限制(不要假装能做)

1. 「聊一聊」点击后行为未实测(预判开站内 IM 弹层;真发判据已按弹层挂载
   childElementCount>0 固化,试水实证后回写 references)。2026-09-14 深夜已实证
   **悬停可唤出卡内「聊一聊」**(列表页零导航直达的按钮存在性),但**点击本身
   仍未发生**——点击是否真等价于详情页 a.btn-main、Esc 能否关掉挂载后的弹层,
   都待授权试水实证。授权前 send 只在负向联锁层面验证,不真点。
2. **IM 弹层内部结构未勘测**(会话列表/输入框/发送钮),且风控后弹层疑似
   不挂载 —— 回复链待补测后立项,本期无 chat.py。
3. 城市码只实测了上海(020);徐州等待补(补码法见「已犯过的错」2)。
4. 是否存在「投递简历」直投路径未覆盖(3 个详情页样本均未见投递按钮,
   推测投递在 IM 内完成,未验证)。
5. 详情 JD 取的是详情页整页文本(更细的 JD 子选择器未勘测,不猜),含页面噪声。
6. 每页 42 张卡中 pageSize=40 之外多出的 2 张性质未核实(疑似推广位)。
7. 登录页 URL 未实测(已登录不便退出验证)。
8. 风控确切阈值未知(只记录到 ~10 导航 + 3 详情这一个触发点);解封后配额
   是否恢复、是否二次风控未测 —— 所以有 24h 冷却期铁律。
