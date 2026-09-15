---
name: job-persona
description: 求职者人设档案(含简历全文与多维求职偏好)的平台无关共享 skill。任一找工作自动化
  skill(boss-job-hunter/智联/51JOB/鱼泡/猎聘)需要人设上下文、简历全文、求职偏好、
  搜索关键词、完整度校验或拟稿规范时使用;用户要查看/更新人设档案、导入简历、
  采集求职偏好、分析搜索关键词时也走这里。
---

# job-persona —— 人设、偏好与回复共享

## 这个 skill 干什么

管一份**平台无关**的求职者人设档案,让各平台找工作 skill 的自动回复都像求职者本人,
让各平台的搜索投递用同一套关键词:

- 人设档案 `~/.job-persona/profile.json`(含简历全文 `resume_text`),唯一真源,
  各平台 skill 不各自存副本
- **多维求职偏好**(2026-09-14 persona-preferences):六组维度——求职方向/薪酬到岗/
  工作方式/职业叙事/雷区/沟通窗口,自动回复的事实口径
- **简历搜索关键词**(`search_keywords`):从简历分析出各平台搜索岗位用的关键词,
  默认用分析结果,用户可确认/补充;多关键词按序轮换投递(词1投完切词2)
- 完整度校验:三要素(background/voice_samples/tone)缺即「不全」,拟稿退回模板兜底;
  偏好缺项另走 `prefs-missing` 独立口径
- 拟稿规范 `references/reply-playbook.md`:语气准绳、禁区、风险词、高风险留人工

## 本 skill 是**项目级**的

装在项目根下(分发包内 = 包根 `job-persona/`;开发仓内 = `dshjob/job-persona/`),
不往用户级装。

## 跨 skill 调用契约(唯一入口 = CLI,不做代码级 import)

平台 skill 在自己的 `config.json` 登记相对路径:

```json
"persona": { "path": "../job-persona" }
```

然后 subprocess 调:

```bash
python3 scripts/persona.py get            # 完整档案 JSON(含 resume_text)
python3 scripts/persona.py summary        # 人设摘要(不含 resume_text,含全部偏好+关键词,进上下文包)
python3 scripts/persona.py completeness   # {"complete","missing","prefs_missing","has_resume"}
python3 scripts/persona.py prefs-missing  # {"prefs_missing":[...],"core_missing":[...]}
python3 scripts/persona.py keywords       # 搜索关键词集 {"words","source","confirmed","note"}
echo "简历全文" | python3 scripts/persona.py set-resume   # 写简历
cat profile.json | python3 scripts/persona.py put         # 整档/部分字段写回(嵌套 dict 就地合并)
```

测试时用 `JOB_PERSONA_DIR=/tmp/xxx` 改数据目录,不碰真实档案。

## 档案字段

见 `scripts/persona.py` 的 `DEFAULT`(字段注释即说明)。三个「像本人」关键字段:

- `voice_samples` 本人话术示例 3~5 条 —— **语气的准绳**,比抽象形容词有用得多
- `tone` 语气风格(如:直接、礼貌、不绕弯)
- `background` 身份背景一句话

六组偏好维度与搜索关键词的字段说明同样见 `DEFAULT` 注释;`completeness` 的
`complete` 布尔**只看三要素**,偏好完整度用 `prefs_missing` 单独看,两者口径分离。

## 偏好采集问卷(对话用,全部可跳过)

Agent 按下表逐组问用户(一次一组,别一口气全问),答案经 `put` 分组落档并回读;
用户不想答的维度跳过,不编造(拟稿规则见 reply-playbook)。每问给示例选项降低成本:

| 组 | 问题(示例选项) | 落档字段 |
|---|---|---|
| A 方向 | 目标岗位有哪些?(AI产品经理/产品运营/…) | expect.roles |
| | 期望城市?(可多个,按优先级排) | expect.cities |
| | 行业上有偏好或想避开的吗?(喜欢AI/SaaS;避开房产中介) | industries |
| | 对公司有偏好吗?(大厂/创业公司/国企外企不限) | company |
| B 薪酬 | 期望薪资口径?(15-20K可谈/面议) | expect.salary(+salary_note) |
| | 在职状态和到岗时间?(在职看机会,一个月内/离职随时) | status / arrive |
| C 工作方式 | 双休/加班怎么看?(必须双休/接受适度加班) | work_style.weekend/overtime |
| | 远程坐班?出差接受吗?(坐班优先,接受短期出差) | work_style.remote/travel |
| D 叙事 | 未来一年的职业目标一句话?(深耕AI产品落地) | career_goal |
| | 有 2~3 条最能打的项目亮点吗?(供自我介绍引用) | highlights |
| E 雷区 | 有绝不对付的条件吗?(单休/无社保/纯电销) | red_lines |
| F 沟通 | 方便接电话/面试的时间窗?(工作日午休和晚7点后) | contact_window |
| G 联系资料 | HR 索要时,允许**自动点平台交换按钮**发送的资料?(多选:简历/微信/手机号;只给匹配通过的岗位,现场可改) | contact_policy.granted(+confirmed) |

单维度更新:用户任何时候说「期望城市改成上海」,只 put 对应组并回读,
不必重跑全问卷。

## 简历搜索关键词分析(Agent 选项)

简历导入(`set-resume`)后,Agent SHOULD 主动做一次关键词分析并请用户确认:

1. `persona.py get` 读简历全文(内容不外显到日志/公开文档)
2. 分析出 **5~10 个**搜索关键词,覆盖三类:岗位名主词(AI产品经理)、
   岗位名变体/相邻词(产品经理/AI应用产品经理)、技能职能词(提示词工程/用户增长);
   顺序 = 轮换投递顺序(主词在前)
3. 给用户过目:可删改、可补充;**默认直接采用分析结果**(`confirmed` 先落 false,
   用户点头后改 true;不确认也不阻塞平台使用)
4. `put` 写入 `search_keywords{words,source,confirmed,note}` 并回读
5. 后续简历更新或用户说「重新分析关键词」时重跑本流程

各平台搜索/投递的轮换消费方式见各平台 skill(multi-platform-realsend 起);
本 skill 只做**唯一真源**:平台不各自存关键词副本。

## 匹配规则(match-rules v2:标题宽门 × JD 严判,人设定规则、平台只执行)

`match_rules` 是投递匹配的**唯一真源**(2026-09-15 v2「jd-gate-matching」,
用户口径:岗位名关键词**拆细宽进**——提高点进详情看 JD 的概率,匹配与否
**由 JD 把关**,JD 匹配了才投):

- `title_gate` 标题宽门词(拆细,四线:产品/运营/AI/猎头招聘)——命中即进
  JD 判定,**不再直接通过**;HRBP 暂不含(待用户定夺)。
- `jd_min_hits` JD 通过阈值(默认 **2**):`jd_include` 强信号命中数 ≥ 阈值
  → 通过(理由=标题词+JD信号);1 个 → 边缘(信号不足);0 个 → 边缘
  (无强信号)。**无 JD → 边缘「待采样」**(下轮采集优先补采,永不自动投)。
- `title_exclude`(标题或公司名命中即排除)/`jd_exclude`(JD 红旗即排除)/
  `title_edge`(未过宽门的总监/首席/专家标边缘)/`salary_floor`(薪资下限
  底线,面议不排除)——排除层永远最优先,先于宽门。
- 判定顺序:`排除 > 宽门+JD严判 > 级别词边缘 > 兜底边缘`;**边缘(含待采样)
  永不自动投**,由平台每轮 send 汇总报用户确认;无宽门词表 → 全边缘(不乱投)。
- v1 老键 title_include/title_combos 读取时自动迁移并入 `title_gate`
  (组合的语境要求取消,语境判断移交 JD 层);put 写回后档案即纯 v2。
- 平台 skill 只经 `persona.py match-eval` CLI 判定(stdin 岗位 JSON),
  不复制规则、不实现第二套逻辑;采集侧另有 `title_gate` 只读预筛
  (智联 collect:命中必点卡读 JD,未命中零点击)。
- 用户随时改词(含投递现场):「把 X 加进宽门/JD 信号」→ Agent `put` 写回 +
  回读 → 四平台下轮即时生效;改完跑平台 `--relabel` 重判存量。

```bash
python3 scripts/persona.py match-rules                       # 查看词表
echo '{"title":"AI产品经理","salary":"9-14K","jd":"…","company":"…"}' \
  | python3 scripts/persona.py match-eval                    # → {"verdict","reason"}
```

## 联系资料授予(contact-policy:人设多选一次,平台点按钮)

`contact_policy` 是「HR 索要简历/微信/手机号时是否自动给」的**唯一真源**
(2026-09-15):用户在**人设阶段多选确认一次**(可任一组合),之后所有
平台的自动化共同遵循,**运行期不再逐条人工确认**。

- 授予动作 = **点击各平台自带的交换按钮**(如智联索要简历卡「同意」),
  联系方式内容由平台账号资料自带 —— **本档案不存微信号/手机号明文**。
- 自动给的三重前提:该项在 `granted` 内且 `confirmed=true` + 关联岗位
  「匹配状态==通过」(`require_match` 默认开)+ 真发双闸门/平台真发授权。
  任一不满足 → 该次索要待人工(reason 记具体缺哪环)。
- 未勾选项/对应按钮未勘测的平台动作 → 待人工;「拒绝」按钮、「拨打电话」
  类、51JOB 岗位卡「立即沟通(微信)」跳转钮永远不点(红线在各平台 skill)。
- 用户反馈闭环:漏岗/误给 → 调的是 `match_rules`(本档案同源),改完
  `--relabel`/下轮采集即按新判定授予。

```bash
python3 scripts/persona.py contact-policy    # granted/require_match/confirmed/生效矩阵
# 设定示例(put 嵌套合并):勾 简历+微信、不勾手机号
echo '{"contact_policy":{"granted":["简历","微信"],"require_match":true,"confirmed":true}}' \
  | python3 scripts/persona.py put
```

## 🔴 规矩

1. **档案只有一份**:`~/.job-persona/profile.json`。任何平台 skill 需要人设都走 CLI 取,
   不复制、不缓存长期副本(prepare 上下文包里的临时快照除外)。
2. **含个人信息**:不输出到日志/公开文档,不进 git,不公开发布 skill 时连着档案带走。
3. **拟稿规则的唯一来源是 `references/reply-playbook.md`**;各平台 skill 只实现
   平台相关的采集/发送机制,不各自发明拟稿规则。
4. 高风险话题(薪资谈判/offer/违约/索要简历联系方式)**任何平台都留人工**,
   不因换平台而放宽;偏好维度未采集时拟稿不编造(反问或待人工)。
5. 关键词分析结果与用户补充都要 `put` 落档,不留在对话里;对话里的关键词
   没落档就不算数。

## 参考文档

- `references/reply-playbook.md` —— 拟稿规范(拟稿前必读)
- `scripts/persona.py` —— 档案读写 + CLI(字段定义在文件头注释)
- `scripts/selftest.py` —— 断言式自测,改完必跑
