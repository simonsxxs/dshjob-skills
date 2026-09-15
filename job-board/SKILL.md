---
name: job-board
description: |
  统一求职看板:各找工作平台 skill(BOSS/猎聘/鱼泡…)共用的总账与只读 HTML 看板。
  统一 schema 与阶段机(schema.md),每次写入自动重渲染 `看板数据/求职看板.html`。
  当需要:查看求职进度/岗位清单/沟通记录、给岗位推进阶段(如意向、约面试)、
  标注意向公司/客户公司、查询当日各平台运行仪表时使用。
  不适用于:平台自动化本身(搜岗/打招呼/回复在各平台 skill,如 boss-job-hunter)。
metadata:
  version: "1.0.0"
  agent_created: true
---

# job-board —— 统一求职看板

## 定位

**总账 + 只读视图**,不做任何平台自动化。平台 skill 写账,本 skill 管:
统一字段与阶段机(`schema.md`,唯一真源)、文件锁、写后回读断言、自动重渲染。

```
平台 skill ──写──► board.py(~/.job-board/records.json)──自动──► 看板数据/求职看板.html
```

## 契约(平台接入三步)

1. 按 `schema.md` 调 `board.py api '{"fn":...,"args":{...}}'` 写账
   (返回 `{"ok":true,"data":...}`;`ok:false` 带 error,调用方必须处理);
2. 把自己平台的状态映射进统一阶段机;
3. 跑完一轮 `set_meta` 推送运行仪表(可选)。

跨 skill 调用一律走 CLI,**不做代码级 import**;调用方在自己的 config 里登记
本 skill 路径(如 boss-job-hunter 的 `board.path`),搬家只改那一处。

## 红线

- **看板只读**:页面无按钮/表单/开关/回写通道;新增"查看"交互可以,
  新增"操作"入口不行 —— 用户明确拍板过(2026-09-13)。
- 阶段机 `intent` 及以后**只由用户口述推进**(`update_stage by_user=True`),
  Agent 可建议、用户确认才改。
- 写操作带文件锁;写后回读断言;`备注` 是人工列,永不覆盖。
- 多平台并行写账天然安全(文件锁);**浏览器锁**(`board.py lock acquire/release`)
  是另一把:真实点击/发送等"写屏幕"阶段必须持有,读页面不需要。

## 常用命令

```bash
python3 scripts/board.py stats                                  # 概览
python3 scripts/board.py render                                 # 手动重渲染
python3 scripts/board.py api '{"fn":"update_stage","args":{"rid":"jb_xxx","stage":"interview_set","interview_time":"周五14:00","by_user":true}}'
python3 scripts/board.py lock acquire --wait 30                 # 写屏幕前持锁
```

渲染产物:`<项目根>/看板数据/求职看板.html`(双击打开;纯静态,无服务)。

## 已知限制

- 总账是单文件 JSON,岗位量级在数千以内没问题;上万再考虑换 sqlite。
- 看板是写后快照,跑任务中途打开看到的是最近一次写入时的状态(刷新浏览器即可)。
- 不含任何提醒/通知能力(待办只会在下次打开看板时看到)。
