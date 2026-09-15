# AGENTS.md —— dshjob(多平台找工作自动化)

> 本文件面向 AI 编码智能体,默认中文。读者假定对本项目一无所知。
> 用户级全局协作指令在 `~/.kimi-code/AGENTS.md`(阶段审批边界、铁律优先级等),与本文件互补。

## 一、项目是什么

**dshjob 是自包含的产品包**:指挥层(本文件 + 各技能 SKILL.md)+ 技能包 + 看板配置,
用户解压后包内容即项目根,直接交给任意 AI 智能体使用。本包**不是传统代码工程**
(没有 package.json / 构建系统),由三类内容组成:

1. **技能包**(本包根下各目录):用纯 Python 3 标准库脚本,
   通过本机 kimi-webbridge(Kimi 浏览器扩展,daemon 在 `127.0.0.1:10086`)驱动
   **用户真实的 Chrome**,在五个招聘平台做求职自动化:
   - `boss-job-hunter` —— BOSS 直聘(zhipin.com),最早建成,全流程已跑通
   - `zhilian-job-hunter` —— 智联招聘(zhaopin.com)
   - `job51-job-hunter` —— 前程无忧 51JOB(51job.com)
   - `yupao-job-hunter` —— 鱼泡直聘(yupao.com,蓝领站)
   - `liepin-job-hunter` —— 猎聘(liepin.com,风控最严)
   - `company-miner` —— 目标公司雷达(情报层):基于 job-persona 从公开渠道
     (腾讯招聘 JSON 接口/智联与猎聘静态页受 robots 约束/阮一峰周刊谁在招人/
     V2EX 酷工作 RSS/官网招聘邮箱)搜集目标公司+岗位+投递联系方式,经
     job-board CLI 落账(platform=web);永不登录、永不驱动浏览器、永不绕反爬,
     默认 dry_run 零落账
   - `job-board` —— 统一总账与只读 HTML 看板(**不做平台自动化**)
   - `job-persona` —— 平台无关的求职者人设档案(简历全文 + 拟稿规范)
2. **OpenSpec 变更管理**(`openspec/`,仅开发仓有,分发包不含):每个功能一个
   change-id(proposal/specs/design/tasks),已实现的能力反向沉淀到 `openspec/specs/`。
3. **过程文档与留证**(`留证/` 按平台分子目录,仅开发仓有,分发包不含):勘测报告、
   验收报告、写回记录、验证报告、截图证据、采集中间产物等,全部中文命名;
   `进度记录.md` 等核心文档留在开发仓根目录。

总目标与验收标准见 `GOAL-多平台自动化.md` 和 `验收文档-多平台自动化.md`,
BOSS 单平台的原始方案见 `方案.md` 与 `openspec/project.md`
(以上均为开发仓文件,分发包不含)。

## 二、运行时架构

- **浏览器接管(双后端,2026-09-15 mcp-chrome-backend)**:连接用户真实 Chrome、
  复用其登录态。各平台 skill 用 `scripts/bridge.py` 封装,config `webbridge.backend` 切换:
  - `kimi`(默认):kimi-webbridge daemon(`127.0.0.1:10086`)。daemon 连不上时
    自动兜底切 mcp-chrome(只在这一种情况切——daemon 没起来=什么都没做,
    不存在双写;kimi 业务报错不切);`kimi-only` 可显式禁兜底。
  - `mcp-chrome`:开源 fork(`dshjob/vendor/mcp-chrome/`,MIT,上游 hangwin/
    mcp-chrome)扩展 + npm 原版 `mcp-chrome-bridge` 服务端(HTTP
    `127.0.0.1:12306/mcp`,由扩展 Native Messaging 连接自动拉起)。fork 仅
    加一个 `chrome_cdp_send` 工具(裸 CDP 通道,域白名单 Input/Page/Runtime/
    Emulation),服务端 `tools/call` 按名透传不校验,故 npm 包零改动即用。
    **所有调用带 own tabId**(bridge 记住自己开的标签页),用户的标签页
    从协议层摸不到,串页事故根因消除。
    自有页一律放**自动化专用后台窗口**(窗口内未激活的标签会整段丢弃 CDP
    输入,2026-09-15 PoC 实证;专用窗口不抢焦点,内部 chrome_switch_tab 激活,
    绝不碰用户窗口)。会话为**全机长寿命共享**(~/.dshjob-mcp-session;服务端
    单例 DELETE 不解绑的绕开;卡死自动复位宿主,每进程至多一次)。
  - 真实点击一律走 `bridge.py real-click`(CDP `Input.dispatchMouseEvent`,
    `isTrusted=true`;MCP 后端经 `chrome_cdp_send` 落地);读页面状态只用 `eval`。
  - synthetic `click`(`isTrusted=false`,content-script dispatchEvent)是风控
    破绽,**禁止**用于任何写操作;MCP 后端直接拒绝该动作。采集降级时才可用
    `--click-mode synthetic`(仅 kimi 后端)。
- **不抢用户输入/屏幕(2026-09-15 用户指令,全平台铁律)**:协议级 CDP 输入
  (isTrusted=true)本就不碰物理鼠标键盘;各平台 bridge.activate() 已无操作化
  (不再 Page.bringToFront 置前窗口,那曾是全链路唯一抢屏原语;「不激活点击
  落空」旧结论系捆绑误判,2026-09-15 后台实验证伪);MCP 后端建标签一律
  `background:true`。配套**防串页闸门** ensure_own_tab(bridge):读写/点击前
  确认会话标签属本平台 allowed_hosts(config 真源;MCP 后端按 own tabId 探测,
  标签被关则按域名找回或新开平台首页),仍不行整轮停(宁停勿冲,绝不导航/
  点击用户自己的标签);用户停留在 chrome:// 系统页时 kimi 扩展无法执行任何
  动作,自动化自动等待,属正常安全行为。
- **落账**:所有平台的岗位/沟通记录统一进 job-board 总账
  `~/.job-board/records.json`,每次写入自动重渲染 `看板数据/求职看板.html`。
  boss-job-hunter 另有 feishu / excel 存储后端(见其 `config.json` 的 `storage.mode`)。
- **人设**:拟稿统一用 job-persona 档案 `~/.job-persona/profile.json`
  (含简历全文 `resume_text`),各平台 skill 不各自存副本。
- **运行状态**:各平台 skill 的运行状态/断点续跑落盘
  (如 `~/.boss-job-hunter/state.json`);浏览器锁 `~/.job-board/browser.lock`,
  **写屏幕阶段必须持锁**,只读不需要。
- **依赖**:Python 3 标准库为主;仅 boss-job-hunter 的 excel 存储后端需要
  openpyxl。无包管理器、无构建步骤。

## 三、代码组织与模块划分

每个平台 skill 结构同构(以 boss-job-hunter 为模板,详见其 `方案.md` 第五节):

```
dshjob/<平台>-job-hunter/
├── SKILL.md            # 主流程文档,事实来源;含「已犯过的错」清单
├── config.json         # 配置与限额,guard.py 直接读(分发包内为脱敏模板,搜索词留空待用户填)
├── references/         # 平台实测勘测:URL/选择器/风控词表/聊天页结构等
│                       # ⚠️ 事实唯一来源,未勘测的页面结构不猜、不写死
└── scripts/
    ├── bridge.py       # webbridge HTTP 调用封装
    ├── guard.py        # 风控检测 + 日限额 + 时段闸门 + 长尾间隔
    ├── <平台缩写>_parse.py  # 卡片/JD 解析(薪资解码、字形归一等)
    ├── collect.py      # 采集:搜索→读卡片→详情核对→入总账
    ├── greet.py/apply.py/chat.py  # 打招呼·投递·聊天回复链(平台而异)
    ├── store.py        # 落账(经 job-board)
    └── selftest.py     # 断言式自测,必须全绿
```

跨 skill 引用只登记一处:各平台 `config.json` / SKILL.md 里的 `board.path`、
`persona.path` 相对路径,搬家只改那一处。

`job-board` 的关键契约:`scripts/board.py`(stats / render / api / lock 子命令)、
`schema.md`(统一字段与阶段机,唯一真源)、`set_job_fields` API(白名单字段 +
写后回读断言,四平台 dry 落账共用)。

## 四、跨平台调度(智能体怎么派活)

- **先定平台**:用户点名平台 → 直接进对应 skill;没点名时按需求判断
  (蓝领/普工类岗位 → 鱼泡;中高端/猎头职位 → 猎聘),判断不了就列出
  「平台 × 能力」表让用户选,**不擅自多平台并跑**。
- **一个会话只跑一个平台**:各平台的风控节奏、限额、状态断点互相独立,
  换平台先收尾(断点落盘)再切。浏览器锁 `~/.job-board/browser.lock`
  (写屏幕阶段必须持有)天然阻止两个平台同时操作浏览器。
  company-miner 例外:纯 HTTP 采集、不驱动浏览器、不占浏览器锁,
  可独立运行,不受本条约束。
- **统一记账与汇报**:任何平台采集/拟稿后都落 job-board 总账;汇报进度
  一律用 `job-board/scripts/board.py stats` + 看板,不逐平台各报一套口径。
- **授权不跨平台**(铁律第 1 条):某平台的「可以真发」只对该平台有效,
  新平台真发要重新单独授权。当前五平台全部默认 dry_run。
- **平台能力速览**(确切能力以各 SKILL.md 为准):BOSS 全流程最完整
  (采集/打招呼/聊天回复);智联 采集/打招呼拟稿/聊天采集与草拟回复;
  51JOB 采集/投递拟稿;鱼泡 采集/打招呼拟稿;猎聘 采集/打招呼拟稿
  (风控最严,导航间隔 ≥60 秒,动作前后 circuit_or_die)。
- **不设总指挥 skill**:跨平台派活规则集中在本节(所有智能体必读
  AGENTS.md,天然生效),不另建调度 skill;待 ≥2 个平台真发链路上线、
  调度规则膨胀后再评估立项。

## 五、铁律(任何改动都必须遵守)

1. **零静默改动**:发消息、打招呼、投递、写回简历都是真实写操作,必须用户拍板;
   各平台**首次真发需用户针对该平台单独说「可以真发」**,授权不跨平台套用。
2. **默认 dry_run**:真实写操作一律默认干跑(只筛选 + 拟稿 + 落账
   「未发送(干跑)」),切真发需用户单独明确同意。
3. **宁停勿冲**:每个操作前过闸门(登录闸门 → guard gate:时段/额度/风控词);
   命中安全验证 URL(`/zp/verify`、`security-check` 连字符)或封禁强特征词
   (「账户存在异常」「被限制访问」「永久封禁」等)一律**整轮停**,不绕验证码。
4. **写后回读断言**:写总账/飞书后必须回读并断言具体字段非空,
   `ok:true` ≠ 数据对了。
5. **不自动登录**:首次登录(扫码/验证码)由用户本人完成,智能体只检测等待。
6. **单列表页原则**:全局只留一个职位列表标签页。
7. **追加文档只用 append/Edit,不整写覆盖**;`进度记录.md` 只追加。
8. 换口径重写表格先清场,绝不增量追加;历史记录不跨存储后端迁移。

硬闸门默认值(`看板数据/闸门配置.json` 及各平台 config):日打招呼上限 10、
日浏览 400(硬顶 800)、quiet hours 0:00~7:00、打招呼间隔 45~120 秒长尾、
单会话 45~90 分钟。**真实教训**:日看 1434 张卡曾被限制访问 3 天。

## 六、开发工作流(增改功能的固定节奏,仅开发仓适用)

> 本节面向开发仓维护者;分发包没有 `openspec/` 与 `留证/`,包内用户遇到
> 平台改版/断言失败按 README「常见问题」处理并反馈作者,无需走本流程。

本项目用 OpenSpec 管理变更(`openspec/`),新平台/新能力走六步:

1. **只读勘测**:不点任何写操作按钮,产出 `留证/<平台>/勘测报告-<平台>-<日期>.md`
   + 截图(同目录),选择器/结构写进该平台 skill 的 `references/`。
2. **简历与求职意向对齐**:与 BOSS 标准(job-persona 档案)逐项比对,差异交用户
   选定来源;**写回平台是写操作,需当场单独授权**。
3. 用户确认勘测报告 → 写 spec(`openspec/changes/<change-id>/` 四件套)。
4. 用户回复 `批准执行:<change-id>` 后才建设,结构对标 boss-job-hunter,
   复用三大底座(总账/人设/浏览器锁),默认 dry_run。
5. **独立子智能体只读验收**(按 `验收文档-多平台自动化.md`),出逐项
   通过/不通过 + 证据,循环到全过,产出 `留证/<平台>/验收报告-<平台>-<日期>.md`。
6. 补 `看板数据/多平台步骤登记.md` 对应章节 + 追加 `进度记录.md`。

「可以、继续、你看着办」不能代替复杂变更的实施授权;发布/真发类操作需
`批准执行` 之外的单独授权(详见全局 AGENTS.md 第三节)。

## 七、测试与验证

- **自测(每个平台 skill 必过)**:
  ```bash
  cd <平台>-job-hunter        # 分发包内即根;开发仓内为 dshjob/<平台>-job-hunter
  python3 scripts/selftest.py     # 必须全绿;不依赖浏览器
  ```
  新脚本建成必须 `ast.parse` / 真跑一次——selftest 只读文本查不出语法错误
  (51JOB apply.py 踩过此坑)。每次改脚本都要给 selftest 补断言。
- **OpenSpec 校验**:对 change 目录跑 openspec validate(按项目 openspec 工具约定)。
- **端到端 dry_run**:真实浏览器跑一轮干跑,看板可见记录、页面零消息发出;
  文件存在/语法通过 ≠ 可用。
- **真发验收必须人工核对**飞书表/看板与页面实际,不能只看日志。
- 运行仪表:`python3 job-board/scripts/board.py stats`(开发仓内为
  `dshjob/job-board/...`);手动重渲染 `.../board.py render`。

## 八、文档约定

- `看板数据/多平台步骤登记.md`:各平台按钮/步骤/选择器的**唯一真源**(速查目录),
  每平台固定七节(登录/搜索与列表/岗位卡片/打招呼·投递/聊天页/风控信号/
  在线简历与求职意向);界面变动先改这份,再同步平台 skill 的 references。
- 命名约定:`<类型>-<平台>-<日期>.md`,类型 ∈ {勘测报告, 验收报告, 写回记录,
  验证报告};报告、截图与采集中间产物统一放 `留证/<平台>/`(BOSS/51JOB/智联/
  鱼泡/猎聘,跨平台的放 `留证/全局/`),不再平铺项目根目录(2026-09-14 起)。
- `进度记录.md`:只追加(append),不整写覆盖。
- `openspec/project.md`:各 capability 状态表,新 change 要遵守其中的关键事实。

## 九、安全注意事项

- **账号安全是最高优先级**:风控等级按平台递增(猎聘最严,约 10 次导航即
  账号级短信拦截,已实录一次);猎聘脚本动作前后必须 `circuit_or_die`,
  导航间隔 ≥60 秒。
- **高风险内容一律留人工**:薪资谈判、offer、违约、索要联系方式类回复不自动发送。
- 「拨打电话」类按钮永不自动化。
- 密钥/Token 不进代码、不进 Git;飞书 base token 等只在各 skill 的本地
  `config.json` 中(本机使用)。
- 本机可能存在 `HTTPS_PROXY` 代理,运行期间不要中途切换网络线路。
- 同一账号不与其他采集工具并行跑(单会话会被互踢)。

## 十、常见坑(已犯过的错,节选)

- `_security_check=1_<ts>`(下划线)是正常追踪参数;`security-check`(连字符)
  才是封控页。
- 真实页面用「**账户**」不是「账号」,旧封禁词表因此全部漏检过。
- BOSS 点「立即沟通」**点击即发出**账号预设招呼语(非打开输入框)。
- 鱼泡 class 名日更,断言要靠 ID 锚点 + 文本兜底,不能只靠 class。
- 详情核对防张冠李戴:URL 含 jobId 且标题一致才取 JD。
- 各平台「已犯过的错」完整清单在各自 SKILL.md,动手前先读。
