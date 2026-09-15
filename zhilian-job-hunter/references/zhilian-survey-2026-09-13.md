# 勘测报告-智联招聘-2026-09-13

- **日期**:2026-09-13
- **工具**:`dshjob/boss-job-hunter/scripts/bridge.py`(会话 `BOSS_WB_SESSION=zhilian-survey`),eval 读 DOM 为主,截图为辅
- **登录态**:已登录「孙祥祥」(首页与 i.zhaopin.com 均确认)
- **可行性一句话**:可行。搜索列表、分栏详情、消息中心、简历页全部只读访问成功,DOM 结构清晰、岗位 ID 可从 `__INITIAL_STATE__` 稳定提取,全程 6 次导航零风控;唯一坑是卡片标题有反爬渲染(innerText 读空,需用 textContent)。
- **勘测纪律**:导航 6 次(上限 8),全部 `--same-tab`,总会话标签 1 个;每次导航后 sleep 20~40s;详情取样 1 个(上限 2);未点任何发消息/投递按钮,未发送任何输入。
- **截图目录**:/tmp/zhilian-survey/(01~08)

---

## 一、登录

**结论:登录态稳定,判据元素为右上角用户名 `span.c-login__top__name`;登录页 URL 未实测(推测)。**

- 已登录判据(实测,首页 eval):页面右上角存在两个含「孙祥祥」文本的元素:
  - `span.c-login__top__name`(顶栏用户名,主判据)
  - `h6.basic-info__name`(首页简历卡片姓名)
  - i.zhaopin.com 系页面(消息/简历/聊天设置)头部则显示文本「欢迎回来 孙祥祥」,可作辅助判据。
- 「消息」入口:`.zp-unread-message.im-message-entry`(href 为 `javascript:;`,JS 跳转,实际消息页为 https://i.zhaopin.com/im,实测可达)。
- 登录页 URL 形态:**未实测(已登录状态不便退出验证,避免触发风控)**。按智联通行结构推测为 `https://passport.zhaopin.com/` 系登录页,标注为推测,待首登流程时验证。
- 证据:eval 输出(`sunxiang: ["span.c-login__top__name", "h6.basic-info__name"]`)、截图 `/tmp/zhilian-survey/01-home-logged-in.png`。

## 二、搜索与列表

**结论:结果页 URL 为 `https://www.zhaopin.com/jobs?jl=<城市码>&kw=<关键词>`;列表为左右分栏,卡片 `.job-card` 每屏 20 条,无限滚动加载。**

- 导航 `https://sou.zhaopin.com/?jl=530&kw=AI产品经理` 后 302 落到规范形态:
  `https://www.zhaopin.com/jobs?jl=530&kw=AI%E4%BA%A7%E5%93%81%E7%BB%8F%E7%90%86`(实测 `url` 命令输出)。
  - `jl` = 城市码(实测 530 = 北京,结果均为北京岗位;首页默认徐州站,说明 jl 参数优先于站点);`kw` = 关键词(URL 编码);`order:11` 出现在 `__INITIAL_STATE__.queryParams` 中(默认排序值,含义未逐一验证)。
- 页面为**左右分栏布局**:`div.job-split-layout` → 左 `.job-split-layout__left`(列表 `.job-list-panel`)+ 右 `.job-split-layout__right`(内联详情 `.job-detail-panel`)。截图 02 实证。
- 列表容器/卡片:`.job-list-panel` > `.job-card`,初始 20 张。
- **翻页方式:无限滚动**。实证:分 4 步滚动并派发 scroll 事件,卡片数 20→40→60→80→100;`__INITIAL_STATE__` 有 `pageSize:20、hasMore:true、loadingMore:false` 字段;页面无页码按钮、无 `p=` 链接、无「加载更多」按钮。
- 筛选条:地铁/薪资/学历/经验/公司性质/融资阶段/公司人数/工作性质/职位类别/公司行业;排序 tab:全部/高薪/最新(截图 02)。
- 列表数据完整镜像在 `window.__INITIAL_STATE__.positionList`(数组,20 条/屏),单项含 `name、salary60、salaryReal、workCity、cityDistrict、education、workingExp、publishTime、applyType、chatWindow、positionURL` 等字段 —— **采集可不解析卡片 DOM,直接读 state**。
- 证据:eval 输出(pageIndex/pageSize/hasMore、queryParams)、滚动实验计数 `[40,60,80,100]`、截图 `/tmp/zhilian-survey/02-search-list-split.png`。

## 三、岗位卡片

**结论:卡片字段选择器齐全;岗位 ID = positionNumber(形如 `CC138117190J40894234105`),卡片 DOM 无 href/data-id,需从 state 或 HTML 正则提取;点击卡片不新开标签,右侧内联切详情。**

- 卡片字段选择器(实测):
  - 标题:`.job-card__title-row`(用 `textContent` 读,如「青松问答机器人评测产品经理 1-1.3万」)
  - ⚠️ 反爬点:`.vue-clamp__text` 的 `innerText`/`aria-label` 读出来是空字符串(截图中标题肉眼可见),必须读 title-row 的 `textContent`
  - 薪资:`.job-card__salary`
  - 技能标签:`.job-card__skill-tags .job-card__skill-tag`
  - 公司名:`.job-card__company-name`(唯一 href,指向 `/companydetail/<companyNumber>.htm`)
  - 地点:`.job-card__location`
  - 选中态:`.job-card--active`
- 岗位 ID 取法(三选一,均已验证):
  1. `__INITIAL_STATE__.positionList[i].positionNumber`(推荐,与卡片一一对应)
  2. 页面 HTML 正则 `/CC[A-Z0-9]*J\d{6,}/g`(实测 20 条命中 20 卡)
  3. state 单项 `positionURL`:`http://www.zhaopin.com/jobdetail/CC138117190J40894234105.htm`
- 点击卡片行为:**不新开标签**。分栏页内 `.job-card--active` 标记选中,右栏 `.job-detail-panel` 内联刷新(state 中有 `selectedJobId` 字段)。独立详情页 URL 形态:`https://www.zhaopin.com/jobdetail/<positionNumber>.htm`(实测导航成功,截图 03)。
- 证据:eval 输出(cardClasses、positionNumbers 8 条样例、item 字段)、截图 02/03。

## 四、打招呼·投递

**结论:「先聊聊」与「立即投递」是两个并列按钮、两条路径;均未点击,行为为只读预判;另有投递招呼语弹窗与独立的招呼语设置页。**

- 分栏右栏按钮(实测选择器):
  - 先聊聊:`.job-detail-summary__prechat`
  - 立即投递:`a-button.job-detail-summary__apply`
  - 旁边还有:收藏 `.job-detail-summary__collection`、分享、举报
- 独立详情页按钮(实测选择器):
  - 先聊聊:`.summary-planes__prechat`
  - 立即投递:`a-button.a--bordered.a--filled`(容器类 `.job-apply-button`)
- DOM 中已存在投递弹窗骨架 `.deliver-greeting-modal`,内含主按钮 `.deliver-greeting-modal__btn--pri`(文案「继续沟通」)—— 预判:点「立即投递」后弹出带招呼语的确认弹窗,投递与沟通在该弹窗内衔接。
- 只读预判(未点):
  - 「先聊聊」→ 大概率打开 IM 会话(跳 https://i.zhaopin.com/im 或弹聊天窗),并自动携带默认招呼语(见下);
  - 「立即投递」→ 弹 `.deliver-greeting-modal`,确认后投递简历(默认投递附件为「孙先生-猎头顾问.pdf」,见简历管理)。
- 招呼语设置页(实测):`https://i.zhaopin.com/im/greeting/setting`,「聊天设置」下两个 tab:**常用语**(`.common-list__item`,已有 4 条)与**招呼语**(说明文案:「发起沟通时,自动向招聘者发送招呼语」;内置 10+ 条模板,各带「设为默认」;支持自定义,模板变量如 `{职位名称}`)。弹窗类 `.phrase-modal`。
- 另注意:搜索页 state 顶层有 `enableChat:false`(当前会话/页面级开关,含义未完全确认);岗位单项有 `chatWindow:1`、`applyType:"1"`。
- 证据:eval 输出(buttons 列表、chatEl/applyEl)、截图 `/tmp/zhilian-survey/03-job-detail-full.png`、`/tmp/zhilian-survey/08-greeting-setting.png`。

## 五、聊天页

**结论:消息页 URL `https://i.zhaopin.com/im`;会话列表/聊天窗/输入框/发送按钮选择器全部拿到;无数字未读角标(只有「新招呼」标签)。**

- URL:https://i.zhaopin.com/im(实测可达,截图 04)。
- 左侧会话列表:
  - 分类 tab:`.im-side-panel-tabs__tab`(全部/未读/新招呼/沟通中/不合适)
  - 会话项:`.im-session-item`(实测 8 个会话);子结构:姓名 `.im-session-item__name`、公司 `.im-session-item__company-name`、岗位 `.im-session-item__job`、薪资 `.im-session-item__salary`、预览 `.im-session-item__preview-text`、时间 `.im-session-item__time`、标签 `.im-session-item__tag`(如「新招呼」)
  - 未读角标:**未见数字 badge**,头部入口仅 `.zp-unread-message` 类,未读以「新招呼」tag 和「未读」tab 体现
- 右侧聊天窗(点开第一个会话后实测,截图 05):
  - 容器:`.im-main-panel__chat`;头部 `.im-chat-header`(HR 姓名 `.im-chat-header__name`、岗位 `.im-chat-header__job-title`、薪资 `.im-chat-header__salary`、城市 `.im-chat-header__city`)
  - 消息:`.im-message`,气泡 `.im-message__bubble`;消息类型按编号区分,实测到 `im-msg-346`(纯文本)与 `im-msg-11`(自定义卡片,如简历索要卡,带 `.im-msg-11__btn` 动作按钮,含「拒绝」`.im-msg-11__btn--refuse`)
  - 输入框:`textarea.im-sender__input`,placeholder「从这里开启对话…」
  - 发送按钮:`.im-sender__send-btn`(文案「发送」);常用语面板另有 `.im-common-word-panel__send`
  - 未选中会话时空态文案:「与您进行过沟通的HR都会在左侧列表中显示」
- 会话列表真实内容(实证):多个猎头新招呼,预览文本「[新招呼] 我想要一份你的简历,你是否同意?」
- 证据:eval 输出(classes、input、sendBtns、sessionCount:8)、截图 `/tmp/zhilian-survey/04-im-page.png`、`/tmp/zhilian-survey/05-chat-window-open.png`。

## 六、风控信号

**结论:全程零风控。**

- 6 次导航(搜索→详情→IM→简历→搜索→招呼语设置)后均检查 URL 与页面文本,`safe./verify/intercept/安全验证/滑块/拖动` 关键字全部未命中(每次 eval 的 `risk: []`)。
- 页面内未见任何频次/次数提示文案(如「今日沟通上限」类)。
- 唯一疑似反爬点:卡片标题 `.vue-clamp__text` innerText 读空(见第三节),属渲染层反爬,不构成阻断。
- 会话始终保持 1 个标签,未新开;无异常跳转、无强制登出。
- 证据:各次 eval 的 risk 字段输出、`tabs` 命令最终输出(1 个 tab)。

## 七、在线简历与求职意向

**结论:简历页 `https://i.zhaopin.com/resume`,12 个分段;求职意向在简历页内联编辑(最多 3 份);当前可见性为「简历及联系方式」(对招聘方完全公开)。**

- URL:https://i.zhaopin.com/resume(实测,截图 06)。
- 分段结构(页面锚点导航实证):基本信息 / 个人优势 / 求职状态 / 求职意向 / 工作·实习经历 / 教育经历 / 项目经历 / 培训经历 / 语言能力 / 专业技能 / 获得证书 / 附件(右侧「简历管理」)。
- 当前简历要点:孙祥祥,男 29 岁 徐州 工作 1 年;求职状态「在职-看看机会」;在线简历 2026-09-08 更新(设为默认);附件「孙先生-猎头顾问.pdf」(2026.02.25 上传,标记「默认投递」)。
- 求职意向(只读查看):
  - 位置:简历页「求职意向 必填」段,内联展示与编辑(「添加求职意向」入口,弹窗类 `job-intention-campus-modal` 已在 DOM 中)
  - 当前:全职期望(1/3)—— 期望职位「招聘专员/助理」、薪资「4000-7000元/月」、城市「徐州」、行业「不限行业」
  - 字段即:期望职位/期望薪资/期望城市/期望行业,最多 3 份
- 简历公开/隐藏状态(实证):`.encryption-privacy` 面板显示「招聘方主动查看权限 —— 当前:**简历及联系方式**」(即完全公开);可选档位(弹窗 DOM 实证):简历及联系方式 / 仅简历(不含联系方式)/ 均不可见,另可单独「屏蔽猎头」「屏蔽企业」。只读未改。
- 证据:eval 输出(sectionTitles、permissionNode、mgmtSection、zp-resume-info 文本)、截图 `/tmp/zhilian-survey/06-resume-page.png`、`/tmp/zhilian-survey/07-resume-visibility.png`。

---

## 与 BOSS 的关键差异

| 维度 | 智联 | BOSS(参照既有勘测) |
|---|---|---|
| 列表交互 | 左右分栏,点卡片右栏内联出详情,不开新标签 | 列表卡片点击开详情 |
| 岗位 ID | positionNumber(`CC...J...`),卡片 DOM 无 href/data-id,靠 `__INITIAL_STATE__` 或 HTML 正则提取 | 卡片 DOM 直接带 data 属性/链接 |
| 卡片标题 | 反爬渲染,`.vue-clamp__text` innerText 读空,须用 title-row `textContent` | 标题可直接读 |
| 分页 | 无限滚动(每屏 20,滚动加载) | 页码翻页 |
| 沟通/投递 | 「先聊聊」「立即投递」双按钮并列,是两条独立路径;投递有招呼语弹窗;招呼语有独立设置页(i.zhaopin.com/im/greeting/setting) | 以「立即沟通」单入口为主 |
| 消息中心 | 独立域 `https://i.zhaopin.com/im`,会话带「新招呼」标签,无数字角标 | 站内 /web/geek/chat |
| 数据通道 | 全量列表+详情镜像在 `window.__INITIAL_STATE__`,可绕开 DOM 解析 | 主要解析 DOM |
| 简历可见性 | 三档(全公开/仅简历/均不可见)+屏蔽猎头/企业 | 对 BOSS/猎头可见性开关 |
| 搜索 URL | `www.zhaopin.com/jobs?jl=<城市码>&kw=<关键词>`(sou.zhaopin.com 会 302 到此) | zhipin.com/web/geek/job?query=... |

## 未勘测清单

1. 登录页 URL 与扫码登录流程(已登录不便退出验证;推测 passport.zhaopin.com 系,未实证)。
2. 「先聊聊」点击后的真实行为(弹聊天窗 or 跳 IM 页)—— 红线不点,仅预判。
3. 「立即投递」点击后的完整流程(招呼语弹窗字段、确认步骤、成功后反馈)—— 红线不点。
4. 城市码对照表(仅实测 jl=530=北京;徐州等目标城市码未取)。
5. 详情页第二样本(限额 2,主动留余量,只取样 1 个)。
6. 聊天内换电话/微信/发简历卡片的具体消息类型与按钮(仅读到 im-msg-11 简历索要卡)。
7. 求职意向编辑弹窗的全部字段与校验(未打开编辑弹窗)。
8. `order=11` 等排序参数取值含义、`enableChat:false` 的触发条件。
9. 沟通频次上限文案(本次未见到,不代表没有;需在实际沟通场景中观察)。

---

## 八、2026-09-14 消息泡实证(建设期 probe,chat.py collect 依据)

- **工具**:zhilian-job-hunter/scripts/bridge.py(会话 `ZL_WB_SESSION=zhilian-survey` 复用勘测登录态),real-click 点开会话(浏览性质)+ eval 只读 dump。
- **点开会话必须先 `bridge.activate()`**:标签页在后台时 real-click 坐标正确(命中「王梅」会话项)但**面板不开**(右侧停在 `.im-main-panel__empty` 空态);`Page.bringToFront` 激活后同一点击正常打开 `.im-main-panel__chat`。与「已犯过的错」10(懒加载节流)同根:CDP 事件只派发给激活中的标签页。
- **消息行 = `.im-main-panel__timeline-inner` 的直接子代**(class 以 `im-message` 开头)。
  🔴 **`.im-message` 会嵌套重复**:气泡内组件根又渲染一个 `.im-message`(实测 3 条消息 `querySelectorAll('.im-message')` 数出 6 个,内层链条 `im-message__bubble-inner > .im-message > .im-msg-rich`)。全局选 `.im-message` 必双计,必须只取 timeline-inner 直接子代。
- **方向判据 = 气泡修饰符 `.im-message__bubble--me`**(我方消息;实测我方文本卡与附件简历卡都带)。
  HR 消息气泡无 `--me`。我方消息尾部回执「送达/已读」在独立元素 `.im-message__receipt` 里,
  位于 `.im-message__bubble-inner` **之外** —— 取 `.im-message__bubble-inner` 的 textContent 天然不含回执,不用剥离(对比 BOSS 要手工剥状态词)。
- **时间**:`.im-message__time`(直接子代,仅一批消息的首条带)。
- **系统提示**:`.im-message--tip`(文本在 `.im-message__toast`,如「该职位正在热招,系统自动向你推荐」);历史分隔行 `.im-main-panel__history-tip`(「以下是90天内的聊天消息」)不是消息,跳过。
- **消息类型**(`[card-type]` 属性,实测):
  - `text` / `303`(.im-msg-text / .im-msg-rich):纯文本(我方/HR 问候)
  - `11`:HR 索要简历卡,正文「我想要一份你的简历,你是否同意?」带「拒绝/同意」按钮 —— **永不自动点**;采集时剥掉按钮文案,标 `[索要简历卡]`
  - `177`:我方附件简历卡(.im-msg-177,如「孙先生-猎头顾问.pdf」),标 `[附件简历]`
- **聊天窗头部**(`.im-chat-header`,实测字段):
  `.im-chat-header__name`(HR 姓名,title 属性全称)、
  `.im-chat-header__meta-text`[0]=公司 [1]=HR头衔(⚠️ **textContent 会截断**,如「东微电子ORIENTAL MATERIALS M」,`title` 属性才是全称)、
  `.im-chat-header__job-title` / `__salary` / `__city`;
  岗位已下线时头部出现「职位已下线」字样。
- **会话列表现状**(2026-09-14):10 个会话,tab「新招呼·4」;HR 首消息几乎全是索要简历卡
  (「我想要一份你的简历,你是否同意?」)→ 按红线全部「待人工」,不草拟。
- 实证会话样本:王梅(中国平安人寿保险/人事专员)、敖女士(东微电子/人事专员,含我方历史消息+附件简历卡)。

## 真发判据实证(2026-09-14 23:06,首岗试水,multi-platform-realsend)

- 点击「先聊聊」**立即发出账号默认招呼语**,随后弹出 `.deliver-greeting-modal`
  (发送确认弹窗,主按钮「继续沟通」进聊天页;导航离开即弃,无需点任何按钮)。
- 实际默认招呼语模板:「您好，请问{职位名称}职位还在招人吗？方便介绍一下
  岗位的细节要求吗？」({职位名称} 自动填充,礼貌合规,无联系方式)。
- **权威判据固化**:READBACK 的 `modal_visible=true` 实证等价于「招呼语已发出」
  ——证据链:单岗点击后 IM 会话列表 10→11,新会话=目标岗位,预览=招呼语,
  时间戳 23:06 与点击吻合。双保险判据:IM 会话列表出现该公司会话。
- 招呼语设置页:`i.zhaopin.com/im/greeting/setting` 左侧导航「招呼语」
  (懒加载,需点左侧项;`greeting-list__item` 40+ 模板,默认选中态 DOM 不可读,
  实际默认以试水回读为准)。

## 列表页锚定真发补证(2026-09-15 09:0x,新链路实战)

- **投递后按钮状态**:「立即投递」成功后,右面板 apply 按钮文案变为「**继续沟通**」
  (=已投递/已沟通信号,可作去重与事后核验锚点);prechat 变空。
- 🔴 **弹窗可见性判断坑**:`offsetParent` 对 position:fixed 的
  .deliver-greeting-modal 恒为 null,不能用作可见性判据;正确=
  `display!=='none' && getBoundingClientRect().width/height>0`。
- 🔴 **点卡竞态坑**:读卡片列表与 real_click 之间列表会重渲染,按序号点击会点错卡
  (面板标题核对能拦住但整岗失败);定位+标记必须同一次 JS 原子完成(按标题前缀)。
- 崩溃恢复教训:点击发出后回读阶段崩溃 ≠ 没投;按执行序列补记+按钮状态复核。

## IM 会话列表行为补证(2026-09-15,用户实测;collect 处理逻辑按此重写)

- **处理顺序**:先「未读」页签,处理完再切「全部」。
- 🔴 **未读即消失**:未读页签里点开过的会话会从该页签列表消失
  (未读列表边处理边缩短 ⇒ 列表序号在两次扫描之间必漂移)。
- 🔴 **「全部」重排**:排序不固定,出现/处理未读都会触发列表重排。
- ⇒ chat.py 任何会话点击 = 先重扫当前列表 → 按姓名+公司在同一次 evaluate
  里原子定位并打 `data-chat-target` 标记 → real_click;两板块(未读/全部)
  用已处理身份键(姓名+公司+岗位)去重。页签点击同样走标记白名单。

## 联系资料交换卡实证(2026-09-15,contact-policy 只读勘测,零按钮点击)

- 索要简历卡(card-type=11,行 class `im-message im-message--custom`)按钮族
  `.im-msg-11__btn`:
  - 「同意」= **`.im-msg-11__btn--agree`**(授予动作点击目标)
  - 「拒绝」= `.im-msg-11__btn--refuse` —— 🔴 永不点(红线,断言守卫)
- 我方附件简历卡(card-type=177):正文 = 简历文件名(实测「孙先生-猎头顾问.pdf」)。
  **「同意」的权威回读判据 = 消息流新增 177 卡**(点前/点后计数对比)。
- 其他卡型:131(约聊文本卡,无按钮)、text(纯文本行)。
- 🔴 微信/手机号**交换卡未见到样本**:智联现网会话中没有可实证的结构,
  索要微信/手机号一律人工(reason=交换卡未勘测);出现样本后补本节再放开。
- 授予执行链(contact-policy):偏好勾选(人设 granted)×匹配状态==通过×
  真发双闸门 → 标记 --agree → real_click → 177 回读 → 落账。

## 列表卡片标题不渲染文本(2026-09-15 下午站点热更改,当天上午还正常)

实测(徐州 jl=637 搜索列表,重导航后依旧):

- `.job-card__title-row` 的 textContent = **薪资**(如「4000-5000元」),不再含岗位名
- `.job-card__title-clamp`/`.job-card__title-main` 空壳(vue-clamp 不落文本,title 属性也空)
- 卡片全部文本 = 薪资+技能标签+公司+地址,**无岗位名**;岗位名只存在于
  `__INITIAL_STATE__.positionList` 和右栏面板
- 右栏面板不受影响:`.job-detail-panel` 的 `.job-detail-summary__title` 文本
  =「岗位名 薪资」(same_job 核对仍可靠),面板其余结构同前

**定位对策(身份式)**:公司名互含找候选卡(`.job-card__company`,公司全名;
薪资数字一致者优先排序,≤3 张)→ 点卡 → 面板标题核对终审。实证:10 张卡
对 state 前 6 条逐一跑候选定位,全部命中;同公司双卡(上海普芮克×2)靠
薪资排序+面板核对消歧,补采 5/5 成功、真发 2 条链路通过。
