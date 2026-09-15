# 猎聘(liepin.com)只读勘测报告

- **日期**:2026-09-13
- **工具**:kimi-webbridge(经 `dshjob/boss-job-hunter/scripts/bridge.py` 封装),会话 `liepin-survey`
- **登录态**:已登录「孙先生」(手机号 151****5002,见风控页)
- **总体判断**:猎聘的搜索→列表→详情的**只读采集链路结构清晰、字段齐全,完全可自动化**;但**风控极其敏感**——本次仅做约 10 次页面导航 + 打开 3 个详情页,即触发**账号级短信验证拦截**(safe.liepin.com),全站所有页面(含首页、搜索页)和所有 API 均被重定向到验证页。后续 skill 的浏览节奏必须比 BOSS 保守得多,且「聊一聊」打招呼链路的真实行为本次未能验证(见第 4、5 节)。
- **截图**:/tmp/liepin-survey/01-home.png(首页)、02-search-list.png(搜索结果列表)、03-job-detail-headhunter.png(猎头职位详情)、04-job-detail-company.png(企业职位详情)、05-risk-intercept.png(风控拦截页)

---

## 1. 登录

**结论:**
- 已登录的稳定判据(首页与所有内页通用):
  - 右上角用户块:`div#header-quick-menu-user-info`(class `ant-dropdown-trigger`),内含 `span.header-quick-menu-username`,文本为用户名(当前「孙先生」),另有 `img.header-quick-menu-user-photo`(头像)。
  - 无「登录/注册」链接(已登录时 `a` 标签中检索 `登录|注册` 为 0 条)。
- 登录页 URL:**未实测(推测)**。已登录状态全站无登录入口链接;按猎聘惯例推测为 `www.liepin.com` 登出后跳转的登录页(可能为 passport 系子域),本次未验证。
- 未登录时形态:**推测**——`#header-quick-menu-user-info` 用户块应替换为「登录/注册」按钮,投递/聊一聊动作会弹登录框。

**证据(eval 输出摘录):**
```json
"sunChain": [
  {"tag":"SPAN","cls":"header-quick-menu-username ellipsis-1"},
  {"tag":"DIV","cls":"ant-dropdown-trigger","id":"header-quick-menu-user-info"},
  {"tag":"LI","cls":"header-menu-item header-quick-menu-login-item"},
  {"tag":"UL","cls":"header-quick-menu-login"}]
"loginLinks": []
```
截图 01-home.png。

## 2. 搜索与列表

**结论:**
- 搜索 URL 形态:`https://www.liepin.com/zhaopin/?key=<关键词URL编码>&dq=<城市码>`。
  - **城市必须是数字码,中文城市名无效**:实测 `dq=上海` 返回「非常抱歉!暂时没有合适的职位」,`dq=020`(上海)正常出结果。城市码沿用猎聘区号体系(上海=020,北京=010 待验证)。
  - 点分页后 URL 变为完整形态,暴露全部筛选参数:`city=020&dq=020&pubTime=&currentPage=1&pageSize=40&key=...&suggestTag=&workYearCode=&compId=&compName=&compTag=&industry=&salaryCode=&jobKind=&compScale=&compKind=&compStage=&eduLevel=&ckId=...&skId=...&fkId=...&scene=page&sfrom=search_job_pc`(实测完整 URL 见 tabs 输出)。
- 翻页:**ant-design 分页器**(`.ant-pagination`,非无限滚动),页码 li 为 `.ant-pagination-item-N`,当前页 `.ant-pagination-item-active`,本词共 20 页。
  - **URL 参数 `currentPage` 可直接控制页码,从 0 开始**:实测 `currentPage=2` 直接导航 → 分页器激活第 3 页、首卡 jobId 变化。注意 `curPage` 参数无效(实测不生效),正确参数名是 `currentPage`。
- 每页条数:URL `pageSize=40`,实测每页渲染 **42 张**卡片(40 + 2,多出的 2 张疑为推广/置顶位,未深究)。
- 列表容器:`div.job-list-box`;卡片容器:`div.job-card-pc-container`(实测页面 42 个)。
- 首页搜索框直接搜索:**本次未走通**——向输入框注入值 + 回车/点击「搜索」按钮(`span[class*=search-btn]`)均未触发跳转(React 受控组件,合成事件不够)。后续 skill 建议直接拼 URL 导航,不模拟首页搜索。

**证据:**
```json
// dq=020 直接导航
{"url":"...zhaopin/?key=AI产品经理&dq=020","title":"【上海招聘信息_上海人才网招聘信息】-猎聘"}
// 点第2页后
{"activePage":"2","firstJobId":"79677707"}
// currentPage=2 直接导航
{"activePage":"3","firstJobId":"84471501","cards":42}
// 分页器
"pagerInfo":{"items":[{"cls":"ant-pagination-item ant-pagination-item-1 ant-pagination-item-active"}...
  {"cls":"ant-pagination-item ant-pagination-item-20","txt":"20"},{"cls":"ant-pagination-next"}]}
```
截图 02-search-list.png。

## 3. 岗位卡片

**结论:**
- 卡片容器 `div.job-card-pc-container`,结构分左右两区:
  - 左:`div[class*=job-detail-box]`(class 含稳定片段 `job-detail-box`),内嵌一个 `<a target="_blank" rel="noreferrer">` 包住职位名、城市、薪资、经验、学历;
  - 右:`div[class*=job-card-right-box]` → `div[class*=recruiter-info-box]`(稳定片段 `recruiter-info-box`):招聘者头像、姓名·身份、在线时间。
- 卡片字段(以「AI产品经理 @上海」首卡实测):岗位名(如「AI产品经理」)、城市(「【上海-杨浦区】」,含区)、薪资(「18-25k」/「30-60k·16薪」,**明码文本,无字体反爬**)、经验(「3年以上」)、学历(「学历不限/统招本科/硕士」)、公司名(常为脱敏名如「某上海互联网公司」,部分为实名如「NIO蔚来」)、公司行业+融资+规模(「互联网50-99人」)、招聘者(「白女士·猎头顾问」,身份有 猎头顾问/HR/人事/人力资源经理/招聘HR 等)、在线时间(「9分钟前在线/2天前在线/当前在线」)。**列表卡片无「发布时间」字段,只有招聘者在线时间。**
- 字段选择器注意:卡片内层 class 几乎全是构建哈希(`_40108RMa4s` 等,前缀 `_40108` 每次部署可能变),**稳定锚点只有语义片段**:`job-card-pc-container`、`job-detail-box`、`job-card-right-box`、`recruiter-info-box`、`job-list-box` + `ellipsis-1`。字段定位建议按文本序/正则,不要按哈希 class。
- **岗位 ID 最稳取法**:卡片根元素 `data-tlg-ext` 属性是 URL 编码 JSON,解码后含 `jobId`、`jobKind`、`ckId/skId/fkId`。实测:`"jobId":"79863997","jobKind":"1"`。
- **两种详情页 URL,由 jobKind 决定**:
  - `jobKind=1`(猎头职位,实测 42 张中 28 张)→ `https://www.liepin.com/a/<jobId>.shtml`;
  - `jobKind=2`(企业直招,14 张)→ `https://www.liepin.com/job/19<jobId>.shtml`(**注意前面拼「19」前缀**,实测 jobId=84471501 → /job/1984471501.shtml;jobId=66283789 → /job/1966283789.shtml)。
  - 列表 `<a>` 的 href 已带完整追踪参数(pgRef/ckId/skId/fkId/curPage 等),直接取 href 最省事。
- 点击行为:`<a target="_blank">` → **新标签页打开详情页**(非 BOSS 式右侧面板)。

**证据:**
```json
"cardTarget":"_blank","cardRel":"noreferrer"
"attrs":{"tlgExt":"...%22jobId%22%3A%2279863997%22%2C%22jobKind%22%3A%221%22..."}
{"total":42,"kinds":{"1":28,"2":14}}
[{"jobId":"84471501","kind":"2","href":"https://www.liepin.com/job/1984471501.shtml"},
 {"jobId":"79677323","kind":"1","href":"https://www.liepin.com/a/79677323.shtml"}]
```

## 4. 打招呼·投递

**结论:**
- 详情页主按钮只有一个:**「聊一聊」**(两种详情页 /a/ 与 /job/ 实测均如此),选择器 `div.job-apply-operate a.btn-main`,带 `data-selector="chat-chat"`。旁边是「收藏」(`a.favor-box`)。
- 右侧招聘者卡片 `section.recruiter-container` 内另有一个「聊一聊」:`a.btn-chat`(href `javascript:;`)。
- 按钮自带完整上下文参数,实测 `data-params`(已解码)含:
  `{"jobId":"84471501","jobKind":"2","recruiterId":"9f41...","imId":"2ebf...","imUserType":"2","recruiterName":"李女士","encodedUserId":"...","userId":"..."}` —— 带 imId/imUserType,**预判点击后直接打开站内 IM 聊天窗(嵌入 im-ui 弹层),而非 BOSS 式「点一下即发出打招呼语」**;首条消息大概率仍需在聊天窗里手动发送(未实测,标注推测)。
- **未见「投递简历/立即投递」按钮**:两个详情页全文检索「投递」仅命中导航里的「我的投递」。推测(未验证):猎聘 C 端流程是「聊一聊→聊天中发简历/交换联系方式」,投递动作在 IM 内完成;也可能部分职位类型才有直投按钮,本次样本(3 个详情页,第 3 个被风控)未覆盖。
- **本次全程未点击任何「聊一聊」**,点击后行为(弹窗/直发/是否先弹简历确认)未实测,属只读红线。

**证据:**
```json
"mainTxt":"聊一聊"
"boxHtml":"<div class=\"job-apply-operate\"><div class=\"apply-box\">
  <a class=\"btn-main\" data-selector=\"chat-chat\" data-params=\"{&quot;jobId&quot;:&quot;84471501&quot;,...&quot;imUserType&quot;:&quot;2&quot;...}\" ..."
"allBtns":[{"cls":"btn-main","txt":"聊一聊"},{"cls":"favor-box","txt":"收藏"}]
```
截图 03、04。

## 5. 聊天页

**结论:**
- **猎聘没有独立聊天页 URL**(与 BOSS `/web/geek/chat` 不同):详情页/搜索页 DOM 中无指向 IM 页面的 `<a>`;沟通入口是**全站嵌入的 IM 浮标组件**:
  - 入口:`div.im-ui-basic-entry`(含「有新消息」标题 `.im-ui-basic-entry-title`);
  - **未读角标:`em.im-ui-basic-entry-unread-count`**(实测文本「1」);
  - 聊天弹层容器:`div.im-ui-chat-modal-container`(未打开时为空/隐藏)。
- 会话列表数据源 API 已确认:点 IM 入口时页面请求 `https://api-c.liepin.com/api/com.liepin.im.c.contact.get-contact-list`(从风控拦截页 backurl 获得)。另有未读数轮询 API `com.liepin.im.c.chat.unread-count`(同样从 backurl 获得)。
- **会话列表结构、聊天窗结构、输入框与发送按钮选择器:未勘测到**——点击 IM 入口触发 contact-list API,该请求当时已被风控拦截,页面被重定向到验证页,弹层未渲染出来。
- 详情页右侧浮动栏还有「邀请应聘/我的投递/我的收藏」入口:`div.sider-bar-item-box p.item-title-box`(点击行为未测)。

**证据:**
```json
{"tag":"DIV","cls":"im-ui-chat-modal-container","vis":false}
{"tag":"EM","cls":"im-ui-basic-entry-unread-count","vis":true}
// 点击入口后 URL 被重定向:
"https://safe.liepin.com/v/intercept/verifysms?...backurl=https://api-c.liepin.com/api/com.liepin.im.c.contact.get-contact-list"
```

## 6. 风控信号

**结论(本次最重要发现):**
- **触发经过**:勘测序列 = 首页加载 → 3 次搜索 URL 直接导航(含 1 次 `dq=上海` 空结果)→ 点分页 + 2 次 `currentPage` 直接导航 → 打开 /a/ 详情(正常)→ 打开 /job/ 详情(正常)→ 打开第 3 个详情页(/job/1966283789.shtml)时,被重定向到:
  `https://safe.liepin.com/v/intercept/verifysms?euuid=...&backurl=<被拦截的API>`
- **拦截是账号级、全站生效**:此后任何新导航(首页 c.liepin.com、搜索页 www.liepin.com/zhaopin/)全部被重定向到同一验证页;已加载标签页里的后台 API 轮询(IM 未读数)也被拦截并连累所在标签页跳转。
- 验证页内容:标题「安全中心-风险提示」,文案「**账号行为异常**……猎聘安全中心发现您的账号存在异常访问行为,为了保障您的账号安全,请进行短信验证」,显示当前账号 151****5002,要求「获取验证码→验证」。按红线未做任何绕过尝试,如实截图(05-risk-intercept.png)。
- **未见任何前置频次提示文案**(如 BOSS 式「今天沟通次数过多」),猎聘是无预警直接硬拦截。
- 对 skill 的直接影响:猎聘的浏览配额极小(本次约 10 次导航 + 3 个详情页即触发),**采集节奏必须非常慢、单轮详情页打开数要设硬上限**,并且每步都要检测 `location.hostname === 'safe.liepin.com'` 作为熔断信号——一旦命中立即停止一切动作并交还人工(短信验证只能用户本人完成)。

**证据**:tabs 输出显示 4 个标签页先后被重定向至 safe.liepin.com,backurl 分别为 `...get-intention-tips-for-c`、`c.liepin.com/`、`www.liepin.com/zhaopin/`、`...im.c.contact.get-contact-list`、`...im.c.chat.unread-count`;截图 05。

## 7. 在线简历与求职意向

**结论:**
- 简历相关 URL(从已加载首页 DOM 的 `<a>` 提取,可信):
  - 编辑简历:`https://c.liepin.com/resume/edit`(锚文本「编辑简历」)
  - 谁看过我:`https://c.liepin.com/resume/viewed-log`
  - 简历可见性设置:`https://c.liepin.com/account?key=whoCheckMyResume`(锚文本「设置」,与「谁看过我」同区块)
- 简历隐藏状态确切表述(首页顶部 `div.ant-alert-message`):「**你的简历已隐藏,当前猎头无法查看你的简历并联系你**」+ 操作链接「取消隐藏」。
- 求职期望展示:首页期望卡片显示当前期望职位「技术/研发总监」,容器 `[class*=switch-title]`(哈希后缀),条目 `[class*=switch-title-item]`,当前激活项带 `[class*=switch-title-item-active]`;「编辑求职期望」入口为同区块内文本节点(实测类名 `switch-title-right--XzIyN`,哈希会变,建议按文本定位)。
- **「编辑求职期望」表单字段:未勘测到**——点开即触发 API 请求并被风控重定向,表单未渲染。期望职位/城市/薪资等字段结构需解封后补测。

**证据:**
```json
"resumeLinks":[{"t":"编辑简历","h":"https://c.liepin.com/resume/edit"},
 {"t":"6\n\n谁看过我","h":"https://c.liepin.com/resume/viewed-log"},
 {"t":"设置","h":"https://c.liepin.com/account?key=whoCheckMyResume"}]
"banner":{"cls":"ant-alert-message","txt":"你的简历已隐藏，当前猎头无法查看你的简历并联系你"}
```

---

## 与 BOSS 的关键差异

| 维度 | BOSS(zhipin.com) | 猎聘(liepin.com) | 对 skill 复用的影响 |
|---|---|---|---|
| 列表形态 | 无限滚动,滚一批出一批 | antd 分页器,`currentPage`(0 起)可直接拼 URL | scroll-load/scroll-probe 逻辑作废,改为按页导航,反而更简单 |
| 详情形态 | 右侧详情面板,不跳页 | 卡片 `target=_blank` 新标签页开详情 | card-click→读面板 的动线作废;需管理多标签页(本次 bridge 每次 nav 都新开标签) |
| 岗位 ID | URL/卡片 data 直取 | 卡片 `data-tlg-ext`(URL 编码 JSON)含 jobId+jobKind;URL 分 /a/(猎头)与 /job/19+id(企业)两族 | 需新增 jobKind 分支与 19 前缀规则 |
| 薪资 | 字体反爬(PUA 私有区),须 decode_salary | **明码文本**,实测直接可读 | 薪资解码链路在猎聘侧不需要(勿照抄) |
| 打招呼 | 「立即沟通」点击即发招呼语 | 「聊一聊」,按钮 data-params 带 imId,指向站内 IM 弹层;行为未实测 | 沟通动线不能照抄,需补测 |
| 聊天 | 独立页 /web/geek/chat | 无独立页,全站嵌入 `im-ui-*` 浮标+弹层;API 在 api-c.liepin.com | tab-chat 选页逻辑作废,改为页面内弹层操作 |
| 卡片 class | 语义 class 较多(li.job-card-box 等) | 大量构建哈希 class(`_40108xxx`),仅少量语义片段稳定 | 选择器必须按稳定片段+文本正则重写 |
| 风控 | 有频次提示、较温和 | **无预警直接账号级短信验证拦截**,极低频只读浏览即触发,全站+API 连坐 | 需要 safe.liepin.com 熔断检测 + 极保守速率 + 人工解封流程 |

## 未勘测到 / 不确定清单

1. **登录页 URL 与未登录形态**(推测,未实测;需登出或开无痕验证,本次未做)。
2. **「聊一聊」点击后的真实行为**(弹 IM 窗?是否自动发消息?是否有简历确认弹窗?)——只读红线未点;仅由 data-params 里的 imId/imUserType 推测为 IM 弹层。
3. **是否存在「投递简历」直投路径**——样本 3 个详情页均未出现「投递简历」按钮(第 3 个被拦截未渲染),不排除其他职位类型有直投。
4. **聊天弹层内部结构**(会话列表、消息气泡、输入框、发送按钮选择器)——IM 入口 API 被风控拦截,弹层未渲染。
5. **「编辑求职期望」表单字段**(期望职位/城市/薪资等)——点开即被拦截。
6. **「我的简历」编辑页内部结构**(/resume/edit 的分段、期望职位位置)——URL 已确认,页面结构因全站拦截未能打开。
7. **风控的确切阈值与解封后行为**——只记录到「约 10 次导航 + 3 详情页」这一触发点;短信验证需用户本人完成,解封后配额是否恢复、是否有二次风控,均未测。
8. 每页 42 张卡片中 pageSize=40 之外多出的 2 张性质(疑似推广位,未核实);城市码表(仅实测上海=020)。
9. 首页推荐位卡片与搜索页卡片的选择器是否一致(首页推荐位未做结构提取,风控发生后首页已不可达)。

---

## 补测(2026-09-14 解封后)

补测条件:短信验证解封后当日,会话 `liepin-survey`(已登录孙先生),全程仅 1 次主动导航(首页→回首页 1 次;另有点「编辑求职期望」入口引发的 SPA 跳转 1 次,非 nav 命令),每个动作间隔 25~45 秒随机 sleep。截图存 /tmp/liepin-survey/,编号 10~16。**全程未再触发风控**(每次动作后检查 hostname 与安全验证关键词,均阴性)。

### 1. IM 弹层结构 —— 未测到(被广告弹窗拦截,按规矩未重试)

- 点了一次 IM 浮标 `div.im-ui-basic-entry`,但点击瞬间页面存在**全屏广告弹窗**「金卡超值购」(`div.adslot-sdk-dialog-modal`,内容嵌 iframe `wow.liepin.com`),遮罩盖满视口,点击落在遮罩上,IM 弹层未渲染(`.im-ui-chat-modal-container` 保持 0 子节点、46×0)。截图 10。
- 关闭广告后弹层仍未出现。按「点一次没反应就放弃,不重复点」的规矩**没有第二次点击**,故会话列表/聊天窗/输入框/发送按钮选择器**仍未测到**。
- 重要发现:**该广告每次进首页都会弹出**(回首页导航后再次出现,截图 16),后续测 IM 必须先处理广告(关闭钮:`i.adslot-sdk-dialog-close-bottom`,截图 11 为关闭后状态)。
- 浮标与未读角标(静态 DOM 实测,无需点开):
  - 浮标:`div.im-ui-basic-entry.im-ui-basic-entry-c`,32×32 SVG 气泡图标,位于视口右下角(本次坐标 x≈1671, y≈661,CSS 视口 1710×812);浮标文案节点 `.im-ui-basic-entry-title`,当前文本「有新消息」。
  - 未读角标:`em.im-ui-basic-entry-unread-count`,红底(rgb(255,0,0))白字 12px,圆角 10px,16×16,位于图标右上角(x≈1691, y≈657);当前显示数字 **1**;无未读时的形态未测到(当前恰好有 1 条未读)。

### 2. 求职期望表单 —— 已测到

- 首页入口:`div.switch-title-right--XzIyN`(哈希后缀,稳定片段 `switch-title-right`),文本「编辑求职期望」,位于「技术/研发总监」标题行右侧。
- 点击后**不是弹窗,而是 SPA 跳转**到 `https://c.liepin.com/resume/edit?completeJobWant=1`,并在「求职期望」段内展开内联编辑表单。截图 13(落地态)、15(表单展开态)。
- 表单为 antd 结构,标题 `h2.edit-title`「编辑求职期望」,容器 `#jobWant-section`(`div.job-want-container`),查看态为 `div.job-want-view-item`(点它即进编辑态)。
- 字段(共 5 项,无「工作性质」字段):
  | 字段 | 当前值 | 控件 |
  |---|---|---|
  | 期望职位(必填) | 技术/研发总监 | ant-select 多选 `.ant-select` |
  | 期望地点(必填) | 上海 | ant-select(`.city-large`) |
  | 其他感兴趣的地点(选填) | 空(请选择) | ant-select |
  | 期望行业 | 全部行业 | ant-select |
  | 期望薪资 | 1k - 2k × 12个月(期望年薪 1.2万-2.4万) | 三个数字下拉 |
- 按钮:`button.btn-cancel`(取消)/ `button.btn-submit`(确定)。本次只点**取消**,表单关闭、未保存,URL 残留参数 `editType=&editId=`。

### 3. 简历编辑页结构 —— 已测到(借上一步跳转,0 额外导航)

- URL:`https://c.liepin.com/resume/edit`(带 `?completeJobWant=1` 参数进入),截图 14。
- 顶部:中文简历/英文简历两个 tab(纯查看,未点);右上「预览/下载简历」「刷新简历」「简历优化」。
- 分段(`div.resume-section`,标题 `div.section-title`,添加钮 `div[data-nick="resume-add-icon"]`):
  - 基本信息(首个 section):孙先生,41,工作16年2个月,上海,在职-看看新机会,151****5002,si****xx@qq.com,微信 1920*****01;有「编辑」入口
  - 优势亮点:未填写
  - 求职期望:技术/研发总监 | 1k-2k×12薪 | 上海 | 全部行业
  - 工作经历:某医药有限公司 2007/05-至今 BD总监(全国市场BD工作,观望看看)
  - 科研经历 / 论文成果 / 项目经历:空
  - 教育经历:复旦大学 2006/09-2010/06 博士|免疫学(统招 985/211)
  - 资格证书 / 技能标签:空;语言能力:普通话;附加信息 / 附件简历 / 个人作品:空
- 右侧栏:中文简历完整度 70%;「简历待完善项」(基本信息必填缺失 1 项、优势亮点未填写)。
- **可见性设置入口**:右栏「简历隐私」旁的「设置」`span`(纯文本 span,无语义 class);下方显示「谁可以联系我 = 企业招聘方」「屏蔽公司 = 已屏蔽 0 个」。本次未点开设置。
- 与 BOSS 比对要点:猎聘简历无 BOSS 的「个人优势」长文(对应「优势亮点」,当前空);期望薪资低得异常(1k-2k×12),疑似占位值,自动化填期望时不能照抄此值。

### 4. 「聊一聊」预判复核(未点)

- 首页推荐位卡片:`div.job-card-pc-container`(哈希后缀 `job-card-pc-container--XzIzY`,稳定片段 `job-card-pc-container`),与搜索页卡片不同族。截图 12、16。
- 卡片静态 DOM 中**无「聊一聊」按钮**:本次 eval 全页未找到任何 `a.btn-main` 或文本含「聊一聊」的节点;但截图 12 中第二张卡(半导体化学品总经理)曾显示橙色「聊一聊」按钮 → 推断按钮**悬停浮现**(或仅部分卡片有),未悬停验证(省动作)。点击后的行为仍未实测,与主报告「未勘测清单 #2」一致。
- 首页推荐内容会刷新(两次截图卡片不同),推荐位无分页器。

### 遗留未测(照实登记)

1. IM 弹层内部结构(会话列表/输入框/发送按钮)——连续两次尝试窗口期都被广告和风控占掉,仍为空缺;下次测前必须先关广告弹窗。
2. 「简历隐私-设置」点开后形态(未点,纯读红线)。
3. 中文/英文简历 tab 切换(未点)。
4. 无未读时 `em.im-ui-basic-entry-unread-count` 的形态(display:none 还是节点移除)。

## 补测二轮(2026-09-14,IM 弹层)

- 真入口勘正:「我的沟通」= `div.im-ui-basic-entry-title`(首页右侧栏);
  `div.im-ui-basic-entry` 是 display:none 的空壳,不是入口。
- IM = Module Federation 微前端(fe-im-pc remoteEntry)。
- 关广告 → 可信点击真入口 → 弹层容器 60×0、0 子节点不挂载;
  推测风控后 IM 后端仍限制本账号(被拦的正是 contact-list API)。
- 结论:不硬试。用户日常手动能打开消息后再补测;猎聘 skill 采集/打招呼
  可先行,聊天回复链待 IM 补测。

## 补测三轮(2026-09-14 深夜,列表页卡内「聊一聊」直达,全程零点击)

- **条件**:搜索列表页 `/zhaopin/?key=…&dq=020`(当前标签页已在列表),
  勘测手段 = CDP `Input.dispatchMouseEvent`(type=mouseMoved,button:none)
  悬停 + eval 读取,**全程零点击、零导航**。
- 列表 42 卡 `div.job-card-pc-container`;**卡片根 `data-tlg-ext`(URL 编码
  JSON,含 jobId/jobKind)= 岗位定位锚**(本晚实读 jobId=84666029)。
- **卡内直达已实证**:CDP mouseMoved 悬停卡片中心 → **1 秒内**卡内浮现可见
  `<span>聊一聊</span>`——叶子 span **无 class**,定位按卡内文本**恰等**
  「聊一聊」。点击它预期等价于详情页 `a.btn-main`(行为判据沿用:IM 弹层
  `div.im-ui-chat-modal-container` 挂载且 childElementCount>0;**点击本身本次
  未发生**,等价性留真发试水实证)。
- **未悬停时卡内无「聊一聊」文本**(DOM 不渲染或隐藏)→ 自动化必须
  **先悬停再找**,不能上来就 querySelector。
- 对 send 的落点(列表页锚定,2026-09-14 用户口径:搜索出列表 → 定位卡片 →
  点「聊一聊」→ 留在列表 → 下一张):
  - 路径A(主,零导航):悬停卡片中心 → 等 1s → 卡内按文本恰等找「聊一聊」
    叶子 span → 标记 → 真点 → 弹层判据;
  - 路径B(兜底):悬停后卡内无「聊一聊」→ 详情页 `a.btn-main`
    (已实证选择器)算 1 组导航预算(去+回)走既有断言+点击+判据;
  - 悬停唤出的卡内文案若已是「已沟通/继续沟通」= 已联系过,跳过。
  详见 skill 的 SKILL.md「第 4 步:真发」。

## IM 弹层复测(2026-09-15,用户告知账号风控已解除后)

- 前置全过:登录正常(孙先生)、无广告弹窗、无 safe.liepin.com 拦截、
  「我的沟通」入口 `div.im-ui-basic-entry-title` 可见可点(real-click 已派发)。
- 🔴 **IM 弹层仍未挂载**:`im-ui-chat-modal-container` 仍为 60×0、0 子节点,
  与 2026-09-14 风控期表现一致;无新页签、无路由跳转。按纪律没有第二次点击。
- 推断:账号级短信拦截虽解除,IM 后端(contact-list)对本账号可能仍限;
  或弹层挂载依赖真实用户手势之外的条件。**验证路径:用户手动点一次
  「我的沟通」,能开则回报 Agent 补测自动化路径;不能开 = 平台侧仍限。**
- contact-policy 通用性结论:猎聘交换按钮(索要简历/微信)结构**仍无法勘测**,
  猎聘沟通链接入以 IM 弹层挂载为前提(不变)。
