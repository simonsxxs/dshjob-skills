---
name: company-miner
description: 目标公司雷达(公开渠道情报层)。基于 job-persona 人设画像,从腾讯官方招聘
  JSON 接口、智联/猎聘静态搜索页、阮一峰周刊"谁在招人"、V2EX 酷工作 RSS 等公开渠道
  批量搜集目标公司+在招岗位+投递联系方式,写进 job-board 总账(platform=web)。
  用户要挖目标公司、找内推邮箱/官方投递入口、扩充非平台求职线索时使用;
  全程零登录、零浏览器、零反爬绕过。
---

# 目标公司雷达(company-miner)

> 项目级 skill,2026-09-15 建(company-miner-v1)。
> 情报层,与平台 skill(BOSS/智联/51JOB/猎聘/鱼泡)互补:平台 skill 开着登录态
> 浏览器做投递沟通,本 skill **纯公开渠道、零登录、零浏览器**。
> 节奏闸门唯一真源 = config.json `limits`,guard.py 直接读。

## 这个 skill 干什么

基于人设画像与偏好(job-persona),从**公开渠道**批量搜集目标公司+在招岗位+
投递联系方式,写进 job-board 总账(platform 统一 `web`)。本期能力边界:

- ✅ **采集** `collect.py`(默认干跑):多渠道串行采集 → 人设匹配 → markdown
  报告,**零落账**。
- ✅ **真落账** `collect.py --commit`(双闸门,见第 2 步):经 `board.py api
  add_job` 写总账(platform=web, stage=discovered),查重 platform+公司+岗位,
  已存在自动跳过,写后回读,看板自动重渲染。
- ✅ **联系方式收集**:weekly/v2ex 帖内邮箱、官网招聘邮箱补全(careers_mail),
  只写进新记录「备注」列(仅创建时写)。
- ❌ 永不登录、永不驱动浏览器、永不绕反爬;遇登录墙/验证码 = 该条丢弃,不硬闯。
- ❌ 不推进岗位 stage:本技能只到 discovered,intent 及以后只由用户口述推进
  (board 层强制)。
- ❌ 不外发任何内容:只采集+落账;用收集到的邮箱投简历是编排层/用户的事。

默认 `dry_run`(只采集+匹配+出报告,零落账);真落账需 config `mode=live`
且 `collect.py --commit` **双闸门**。

## 依赖

1. job-board skill(总账+看板;跨 skill 只走 `board.py api` CLI 契约;路径只登记
   在 config.json `board.path` = `../job-board`。测试用 `JOB_BOARD_DIR` 隔离)。
2. job-persona skill(人设;路径登记在 `persona.path` = `../job-persona`。
   人设真源 `~/.job-persona/profile.json`,经 persona.py CLI 读:
   summary/match-eval/keywords/contact-policy)。
3. 纯 Python3 标准库(urllib/json 等):无浏览器、无登录态、无第三方依赖。

## 🔴 已犯过的错 —— 每次运行都要自查,不许重犯

初版渠道勘测(2026-09-15)实踩的坑,定下本技能的能力围墙:

### 1. 51JOB/电鸭/字节招聘页需 JS 渲染 —— 静态抓取是空壳,不支持就不支持

这三家的岗位数据全靠浏览器端 JS 拉取渲染,标准库 GET 回来只有页面骨架。
**不为它们引入浏览器/JS 引擎**——本技能的存在前提就是零浏览器;
渠道不支持就如实写进「已知限制」,不硬凑。

### 2. 爱企查有验证码 —— 查公司工商信息这条路走不通

试图用爱企查补公司背景,实测带验证码墙。放弃,不绕。

### 3. BOSS直聘/拉勾是 robots/反爬红线 —— 永不碰

robots 禁抓 + 强反爬,是本技能(以及任何免登录采集)的红线。
它们已有各自平台 skill 走登录态浏览器,职责不重叠。

## 第 0 步:启动向导(首次使用)

```bash
cd company-miner # 开发仓内为 dshjob/company-miner
[ -f config.json ] || cp config.example.json config.json   # 如无则从模板复制
python3 ../job-persona/scripts/persona.py completeness     # 人设完整度检查(缺项先补)
python3 scripts/selftest.py                                # 断言式自检,必须全绿
python3 scripts/collect.py --report 首轮干跑.md            # 首轮干跑,只出报告零落账
```

- config.json 是本地配置(不随分发),`config.example.json` 是模板;
  首轮干跑看完报告再决定是否进第 2 步真落账。
- 人设不完整(search_keywords/expect 缺失)会导致搜索词派生退化,
  completeness 检查有缺项先补人设再跑。

## 第 1 步:干跑采集与复核

```bash
python3 scripts/collect.py [--commit] [--channels tencent,zhaopin,liepin,weekly,v2ex] [--limit N] [--report 报告.md]
```

`--commit` 单独带**不落账**(还需 mode=live,双闸门见第 2 步);干跑阶段一律省略。

链路:读 config → 静默/限额闸门 → 搜索词派生(config.search 留空则自动从人设
派生:关键词 = `search_keywords.words`,城市 = `expect.cities`;填了以 config 为准)
→ 逐渠道串行采集(zhaopin/liepin 每轮先查 robots,禁抓即整渠道跳过并记录)
→ `persona.py match-eval` 逐条匹配(pass 进落账候选,edge 待人工确认,exclude 丢弃)
→ careers_mail 补联系方式(对候选逐条补官网招聘邮箱,找不到不猜)
→ dry_run 出 markdown 报告 / live+`--commit` 才落账(见第 2 步)。

复核要点:

- **edge 待确认清单交用户口述处理**:报告里逐条列公司/岗位/原因,用户说「这岗要」
  → 用户口述确认后才随下轮落账(或用户在看板自行改匹配状态);说「不要」或要改词
  → 调人设 match_rules,改完下轮现读现判,四平台同规。
- **岗位 stage 由用户推进**:本技能只到 discovered,后续投递/沟通/面试推进是
  用户与编排层的事。
- robots 被拒的渠道当轮直接跳过,报告写明原因,不重试硬闯。

## 第 2 步:真落账(双闸门)

🔴 两闸缺一不可,任一缺失代码级拒绝:

1. config.json `mode` 由 `dry_run` 改为 `live`;
2. 命令带 `--commit`:`python3 scripts/collect.py --commit`。

落账细节:

- 经 `board.py api add_job`(platform 统一 `web`),查重 platform+公司+岗位,
  **已存在自动跳过**(不重复、不覆盖),新建记录 stage=discovered;
- **写后回读**:写完 get_job 回读核对再计账,不凭调用成功就报完成;
- 日新增上限 = `limits.daily_new_jobs`(100),触顶即停并报告,剩余留给下轮;
- 联系方式只写进新记录「备注」列,仅创建时写,永不覆盖人工内容(备注=人工列);
  单岗位最多 `contact.max_emails_per_job`(2)个邮箱。

## 🔴 硬闸门(不可绕过)

1. **永不登录、永不驱动浏览器、永不绕反爬**;登录墙/验证码 = 丢弃该条。
2. robots.txt 每轮先查;禁抓即整渠道跳过并记录(报告写明原因)。
3. 单站点串行,最小间隔 5 秒(`limits.per_host_min_interval_sec`),宁慢勿冲。
4. 静默时段 0~7 点不跑(`quiet_hours_start`/`quiet_hours_end`)。
5. 日新增上限 100(`limits.daily_new_jobs`),触顶即停。
6. 不采集 HR 个人手机号;只收集公开邮箱/官方投递入口。
7. 联系方式只进新记录「备注」列(仅创建时写)。
8. contact-policy 未确认时,不外发任何内容(本技能自身零外发,
   收集到的邮箱仅供用户/编排层在 contact-policy 确认后使用)。
9. httpget 只打 `allowed_hosts` 域名后缀白名单;careers_mail 额外允许
   来源内容中出现的企业域名(单域名 ≤3 路径,只 GET,总上限 10 域名/轮)。

## 干跑模式(默认)

config.json `mode=dry_run`(默认)。只采集+匹配+出 markdown 报告,
**一条都不写总账**。真落账双闸门 = `mode=live` **且** `collect.py --commit`
(见第 2 步);改回 dry_run 随时整体停写。

## 参考文档

### 渠道清单(2026-09-15 实测)

| 渠道 | 入口 | 形态 | 价值 | 约束 |
|---|---|---|---|---|
| tencent | careers.tencent.com 官方招聘 JSON 接口 | 结构化 JSON | 免登录,结构化最好 | 只读低频 |
| zhaopin | 智联静态搜索页 | HTML | 平台岗位补充 | 受 robots 约束,只抓路径式 URL,被拒即跳过 |
| liepin | 猎聘公开列表 | HTML | 猎头岗位 | 同样 robots 约束 |
| weekly | 阮一峰周刊「谁在招人」issue 评论(GitHub API) | JSON | **联系方式主来源**(直接带投递邮箱/内推码) | api.github.com |
| v2ex | V2EX 酷工作 RSS | XML | 帖内邮箱 | www.v2ex.com |
| careers_mail | 官网招聘邮箱补全 | HTML | 补投递入口 | 只跟随来源内容中出现的企业域名,单域名 ≤3 路径(按 `contact.careers_paths` 试探),找不到不猜 |

渠道开关在 config.json `channels`(六渠道逐个可关);`--channels` 参数可当轮
临时指定采集渠道(careers_mail 由 `channels.careers_mail` 控制,作为匹配后
的补联系方式阶段运行)。

### robots 状态

每轮采集前统一先查 robots.txt。zhaopin/liepin 明确受各自 robots.txt 约束,
禁抓即整渠道跳过并在报告写明原因;tencent/weekly/v2ex 为官方 JSON/RSS 接口。

### match-eval 契约(跨 skill,唯一真源在 job-persona)

```bash
echo '{"title":"AI产品经理","salary":"15-25K","jd":"…","company":"…"}' \
  | python3 ../job-persona/scripts/persona.py match-eval    # → {"verdict","reason"}
```

- verdict 值域:**通过**(pass,进落账候选)/ **边缘**(edge,待人工确认,
  永不自动落账候选之外自行处理)/ **排除**(exclude,丢弃);
- 判定语义/词表唯一真源 = `../job-persona/SKILL.md`「匹配规则」节,
  本技能不复制规则、不实现第二套逻辑;
- 搜索词派生用 `persona.py keywords`(search_keywords/expect 同源)。

### board.py api add_job(跨 skill,中文键)

```bash
python3 ../job-board/scripts/board.py api \
  '{"fn":"add_job","args":{"platform":"web","fields":{"岗位":"…","公司":"…","薪资":"…","城市":"…","JD链接":"…","职位描述":"…","匹配状态":"…","匹配理由":"…","备注":"投递:hr@example.com"}}}'
```

- fields 用中文键(JOB_TEXT_FIELDS 子集:岗位/公司/薪资/城市/地址/JD链接/
  职位描述/匹配理由/匹配状态/来源搜索词/话术/发送状态/发送时间/备注);
- 查重 platform+公司+岗位,已存在返回 created=False 自动跳过;
- 新建记录 stage=discovered;职位描述过短(<30 字)会被拒绝写入(空壳拦截);
- 写后用 get_job 回读核对再计账。schema 详见 `../job-board/schema.md`。

## 已知限制(不要假装能做)

1. 51job/电鸭/字节招聘页需 JS 渲染,本技能不支持(见「已犯过的错」1)。
2. BOSS直聘/拉勾/脉脉/爱企查为红线或墙,明确不碰。
3. 领英中国已停服,无从采集。
4. zhaopin/liepin 只抓静态搜索页的路径式 URL,JS 渲染的深翻/详情层拿不到。
5. weekly/v2ex 是帖子/评论形态,字段口径不统一(薪资/JD 常缺失),匹配以
   标题+正文关键词为准,报告里如实标注缺项。
6. careers_mail 找不到官网招聘邮箱就不补,不猜、不用通用搜索引擎兜底。
