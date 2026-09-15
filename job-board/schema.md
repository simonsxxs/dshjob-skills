# job-board 统一 schema(唯一真源)

> 各平台 skill 按本文件写账;改字段先改这里,再改 board.py 与渲染。

## 总账文件

`~/.job-board/records.json`:`{"jobs": [...], "chats": [...], "meta": {}}`
(与 state.json 同思路:不放 skill 目录,迁移不受影响。)

## jobs[](岗位记录)

| 字段 | 类型 | 说明 |
|---|---|---|
| `_rid` | str | 行 id,`jb_<uuid8>` |
| `platform` | str | 平台:`boss` / `liepin` / `yupao` …(预留) |
| 岗位 / 公司 / 薪资 / 城市 / 地址 | str | 与采集口径一致(中文字段名,对齐历史总账) |
| 匹配理由 | str | 命中关键词 / Agent 人岗复核结论 |
| 匹配状态 | str | 关键词匹配判定(match-rules):通过/边缘/排除;边缘永不自动投,旧记录空值按边缘处理 |
| 来源搜索词 | str | 轮换投递的来源关键词(multi-platform-realsend);旧记录为空则看板不显示该条目,不回填 |
| JD链接 | str | 裸 URL |
| 职位描述 | str | JD 全文(已折兼容字形) |
| 话术 / 发送状态 / 发送时间 / 备注 | str | 发送状态值域:`未发送(干跑)` `待发送` `已发送` `失败` `已达上限`;备注=人工列,自动流程永不覆盖 |
| `stage` | str | 阶段机,见下 |
| `star` | bool | 意向公司星标(用户口述设置) |
| `is_client_co` | bool | 客户公司(用户合作过/认识的,猎头背景;命中自动提示) |
| `interview_time` | str | 面试时间(stage=interview_set 时填) |
| `events` | list | `[{"t":"YYYY-MM-DD HH:mm:ss","x":"事件"}]` 时间线 |
| `created_at` / `updated_at` | str | |

## 阶段机(stage 值域)

```
discovered 发现 → greeted 已打招呼 → replied HR回复 → intent 有意向
→ interview_set 已约面试(带 interview_time) → interviewed 面试完成
→ offer → closed 结束
```

- `discovered/greeted/replied`:由平台事件自动推进(采集/打招呼成功/新 HR 消息);
- `intent` 及以后:**只接受用户口述推进**(看板无任何修改入口);
  Agent 可从 HR 消息识别邀约信号并**建议**,用户确认才改;
- `closed` 用于结束(不合适/已拒/岗位下架),可附加 event 说明原因。

## chats[](会话记录)

| 字段 | 说明 |
|---|---|
| `_rid` / `platform` | 行 id `jc_<uuid8>` / 平台 |
| 公司 / 岗位 / 城市 / HR | 会话定位:platform+公司+HR |
| 消息内容 | 累积文本,一行一条,带方向标记 `[HR]` `[我]` `[系统]` |
| 最后消息时间 / 回复状态 / 回复时间 / 备注 | 回复状态值域:`未回复` `草拟` `已回复` `已发简历(按钮)` `已交换联系方式(按钮)` `待人工` `失败` |
| `linked_job_id` | 关联的 jobs._rid(回复范围闸门:对不上只采不回) |

## meta{}

按平台分键的运行仪表:`meta.boss = {"daily": {...}, "mode": "", "updated": ""}`。
由平台 skill 在跑完一轮后推送(`set_meta`),看板「自动求职」页展示。只读展示,无控制。

## 浏览器锁

`~/.job-board/browser.lock`:写阶段(点卡/打招呼/发回复)必须持有,读阶段不需要。
O_EXCL 创建即得锁;残留锁 >10 分钟可抢占;持锁方崩溃由下一轮抢占恢复。
