# BOSS 直聘求职端(geek 端)结构档案

> 2026-09-11 用 kimi-webbridge 实地勘测(未登录状态)。
> **BOSS 前端改版时原则上只改这个文件。**
> 未登录时读不到的部分,标注为「待登录后补」。

## 一、URL

| 用途 | URL |
|---|---|
| 职位搜索列表 | `https://www.zhipin.com/web/geek/jobs?query=<关键词>&city=<城市编码>` |
| 推荐流 | `https://www.zhipin.com/web/geek/recommend` |
| 沟通/消息 | `/web/geek/chat` |

- 关键词要 `encodeURIComponent`(中文直接拼会被拒)
- 不传 `city` = 用页面当前定位城市
- 列表页判定:`location.pathname.startsWith('/web/geek/jobs')`

⚠️ **正常列表页 URL 会自带 `?_security_check=1_<时间戳>`**,这是访问追踪参数,**不是**风控信号。详见 risk-control.md 第三节。

### 🔴 列表是无限滚动,不是分页(2026-09-11 实测)

**页面上没有任何分页控件**:`.pagination` / `.page` / `[class*=pagination]` / `a.next` 全部为 0。
是**整页滚动触发懒加载**。

| 项 | 实测值 |
|---|---|
| 滚动容器 | **`document`(整页滚动)**,不是某个内层 div |
| 卡片容器 | `div.job-list-container > ul.rec-job-list`(卡片全挂在这一个 ul 下) |
| 加载指示器 | `div.loading-wait`,位于 `div.job-list-container` 内,是 ul 的**兄弟节点** |
| 无「到底了」标记 | `[class*=no-more]` / `[class*=finished]` / `[class*=list-end]` / 文本「没有更多」均为 0 |
| 卡片选择器 | `li.job-card-box`(滚动后数量累积,不重置) |
| **「AI产品经理 @ 徐州」实际总量** | **300 张**(2026-09-11 逐轮实测:15 → 30 → … → 300 后彻底不再加载) |

#### ⚠️ 判「到底」的三个坑(都真踩过,一共误判两次)

**坑 1:只看「卡片数不增」**
首屏 15 张之后,要滚到**接近真实底部**才触发下一批。中间那几轮"没涨卡"并不等于到底。
→ 必须同时看几何位置。

**坑 2:「滚不动 + 不涨卡,连续 2 轮(等 1.5~2.5s)」仍然会误判** ⭐
2026-09-11 干跑**自报 150 张就 `at_bottom:true`**,而实测总量是 **300 张** —— **漏采一半岗位**。
原因:BOSS 每批 15 张,批次间隔期间 `scrollY` 不增、卡片也不增,
2 轮 × 2.5s ≈ 5s 的耐心正好卡在"下一批还在路上"的空档。

修法(三条一起做,缺一条都还会误判):

1. **必须贴到真实底部**:`y >= scrollHeight - innerHeight - 容差`,不是"没动就算到底"
2. **每轮补一次贴底**:`window.scrollTo(0, documentElement.scrollHeight)`
   —— 懒加载靠 `IntersectionObserver`,停在 90% 处**永远触发不了**下一批
3. **等待加长到 2.5~4.0s,且连续 3 轮稳定才判死**

**坑 3:轮数默认值太小**
旧默认 `max_rounds=8 × 300~600px` 在 4.7 万像素高的列表上只够滚 **5%**,
调用方循环次数不够就必然漏采。现默认 120。

#### 判定结果怎么用:`at_bottom` 才是唯一诚实信号

`scroll-load` 返回的 `at_bottom`:
- `true` = 这个城市采完了
- `false` = **轮数用尽,提前退出,不是采完** —— 别把"没报错"当成"采完了"

想知道某列表**实际**有多少张卡:`bridge.py scroll-probe`(一路滚到底并报出真实总数)。
排查"到底采全没有"时先跑它,拿真实总量和采集量对账。

**对设计的影响 —— 参考项目的「跳页守卫」要换掉**:

参考项目 `collector.js` 里是 `goNextPage()`(点下一页按钮 → 查风控 → 随机等 8~15 秒)。
本项目**没有下一页按钮**,要换成**滚动加载守卫**:

1. 每轮滚动前先跑 `guard.py check-page`(同参考项目的跳页守卫逻辑)
2. 分次小步滚动(`window.scrollBy`,每次 300~900px,间隔随机 0.7~1.6 秒),
   **不要一步 `scrollTo(0, 999999)`** —— 一次性到底在行为层是明显异常
3. 按上面三条判到底,别用"连续 2 轮卡片数不增"那种简陋判据
4. 连续 3 次加载失败 → 保护性暂停

⚠️ **滚动加载会消耗浏览额度**。15 → 300 张 = 多读了 285 张卡,
必须计入 `daily_browse`。不要以为"没点按钮就没消耗"。

## 一·B、职位详情面板(JD 正文 + 工作地址)

**卡片上没有 JD 正文,`area` 也只到区级**(如「徐州·鼓楼区·和信广场」),
完整地址和 JD 都在**右侧详情面板**里。

| 内容 | 选择器 |
|---|---|
| 面板根 | `.job-detail-box` |
| 岗位名 / 薪资 | `.job-detail-header .job-name` / `.job-detail-header .job-salary` |
| 操作按钮 | `.job-detail-header .job-detail-op a.op-btn`(收藏 / **立即沟通**) |
| **JD 正文** | `.job-detail-body p.desc` |
| **工作地址** | `.job-detail-body .job-address .job-address-desc` |
| 地址标题 / 地图 | `.job-address-title`(「工作地址」)/ `.map-box-wrapper`(静态地图图) |
| HR 信息 | `.job-boss-info` |

#### 🔴 面板读的是「当前选中」那条

不点卡片就读 = 读到**上一个岗位**的 JD。所以顺序必须是
`card-click <序号>` → 等渲染 → `detail` → **核对面板标题 == 卡片标题**。
`bridge.py detail` / `boss_parse.same_job()` 已实现;**不一致就是没切过去,JD 张冠李戴,比取不到更糟**。

#### 🔴 点卡片必须用 `card-click`,不能用 `real-click "li.job-card-box"`

卡片实测布局(368×134):

```
LI.job-card-box [0,0 368x134]
  DIV.job-info [0,0 368x94]
    A.job-name      [24,17 255x22]   ← 点它 = 整页跳转 /job_detail/xxx,列表页没了
    SPAN.job-salary [279,16 65x24]
    UL.tag-list     [20,56 328x22]   ← 点它会触发「按标签筛选」
  DIV.job-card-footer [0,94 368x40]
    A.boss-info          [24,102 130x24]
    SPAN.company-location [238,105 106x18]
```

**卡片正中心正好压在标题链接上**。`card-click` 默认取 fx=0.55 / fy=0.85
→ 相对坐标 ≈ (202,114),落在 footer 的空白中段,避开了标题链接和标签。

#### ⭐ JD 正文带「兼容字形」反爬(2026-09-11 实测)

BOSS 的反爬字体不止用在薪资上。JD 里的「人工」「应用」在 DOM 里实际是
`⼯`(**U+2F2F KANGXI RADICAL WORK**)、`⽤`(**U+2F64 KANGXI RADICAL USE**)——
康熙部首,字形靠字体渲染几乎一样,**码位完全不同**。

后果:写进飞书/数据库后肉眼看是对的,但**搜索和复制都搜不到**;
字符集混用本身也是"这段数据是脚本抓的"的旁证。

处理:`boss_parse.fold_compat()` 只折兼容区(`U+2E80–2FFF` / `U+F900–FAFF` / `U+FE30–FE4F`)。
⚠️ **不要**整段上 `NFKC`:那会把中文全角标点「,」「()」压成半角,排版全乱。
`fetch_jobs()` / `fetch_detail()` 内部已自动折过,不用手写。

## 二、城市编码

373 城完整编码表在 `scripts/boss_cities.json`(取自 BOSS 官方 `cityGroup.json`)。
用 `hunter_state.build_queue()` 查;**查不到的城市必须报错跳过,绝不静默按当前城市跑**
——参考项目踩过这个坑:面板显示跑临沂,实际跑的是徐州。

常用值:北京 `101010100` / 上海 `101020100` / 广州 `101280100` / 深圳 `101280600` /
杭州 `101210100` / 成都 `101270100` / 武汉 `101200100` / 西安 `101110100` / 徐州 `101190800`。

## 三、选择器

### 列表页卡片(2026-09-11 实测有效,与参考项目一致)

| 目标 | 选择器 |
|---|---|
| 卡片 | `li.job-card-box` |
| 岗位名 | `.job-name`(是 `<a>`) |
| 薪资 | `.job-salary` |
| 公司名 | `.boss-name` |
| 工作地点 | `.company-location` |

卡片内部结构实测:
`DIV.job-info > DIV.job-title.clearfix > A.job-name + SPAN.job-salary`,
`UL.tag-list`,`DIV.job-card-footer > A.boss-info > DIV.boss-logo + SPAN.boss-name + SPAN.company-location`

### 右侧详情面板

| 目标 | 选择器 |
|---|---|
| 详情容器 | `.job-detail-box` |
| **「立即沟通」按钮** | **`a.op-btn.op-btn-chat`**(父级 `div.job-detail-op.clearfix`) |
| 收藏按钮 | `a.op-btn.op-btn-like` |
| 职位描述正文 | `.job-detail-body` / `P.desc` |
| 举报 | `a.link-report-new` |
| 未登录时的薪资遮蔽 | `.zp-hide-salary` / `.zp-hide-salary-text` |

⭐ **`a.op-btn-chat` 是参考项目从来没有的信息**——它全程"只看不点",`selectors.js` 里没有任何沟通按钮。本 skill 的打招呼功能依赖它。

**优先用无障碍树而不是 CSS**:webbridge 的 `snapshot` 返回带 `@e` 引用的语义节点,
比 CSS 类名抗改版。实测「立即沟通」在无障碍树里是 `role: link, name: 立即沟通`。

```bash
python3 scripts/bridge.py find "立即沟通"        # 按名称找,拿到 @e 引用
python3 scripts/bridge.py real-click "a.op-btn-chat"   # 或直接用 CSS
```

### 页面其他元素

| 目标 | 选择器 / 文本 |
|---|---|
| 登录态容器 | `.user-nav`(含「登录/注册」= 未登录) |
| 当前定位城市 | `.cur-city-label` |
| 空结果标志 | 文本含「没有找到相关职位」 |
| 搜索框 | 无障碍树 `textbox` / name `搜索职位、公司` |

### 薪资字段(字体反爬 ⚠️ —— 不解码必错)

BOSS 用自定义字体 `kanzhun-mix` 把**数字**渲染成 Unicode **私有使用区(PUA)**字符。
DOM 里 `textContent` 拿到的是 `0xE031`~`0xE03A`,肉眼看字形才是 `0`~`9`。

| 项 | 值 |
|---|---|
| 列表卡片 | `li.job-card-box .job-salary` |
| 详情面板 | `.job-detail-box .job-salary` |
| 字体 | `kanzhun-mix, kanzhun-Regular` |
| 伪元素 | `::before` / `::after` 均为 `none`,**没有**隐藏的兄弟节点 |

实测样本(2026-09-11,逐条与截图核对一致):

```
猎头主管      57401 . 45 . 57394 . 57395 . 75                      →  8-12K
产品运营总监   57394 . 57393 . 45 . 57394 . 57398 . 75              →  10-15K
机电工程师     57394 . 57398 . 45 . 57396 . 57393 . 75 . 183 . 57394 . 57396 . 34218
                                                                   →  15-30K·13薪
```

注意 `45`=「-」、`75`=「K」、`183`=「·」、`34218`=「薪」都是**正常字符,原样保留**
(这些码位是**十进制**)。

**映射是线性的**:`码位 - 0xE031 = 数字`

```
57393(0xE031)→0   57394(0xE032)→1   57395(0xE033)→2   57396(0xE034)→3
57397(0xE035)→4   57398(0xE036)→5   57399(0xE037)→6   57400(0xE038)→7
57401(0xE039)→8   57402(0xE03A)→9
```

- **已封装**:`scripts/boss_parse.py` 的 `decode_salary()` / `unknown_pua()`
- **直接用**:`python3 scripts/bridge.py jobs`(输出的薪资已解码)

⚠️ 映射可能随 BOSS 改版或会话轮换。解码遇到「在私有区但超出已知范围」的字符会输出 `?`,
并由 `unknown_pua()` 报出 —— 出现这种情况**先人眼核对,不要继续写表**。
宁可标问号,也不要静默产出一个看着像工资的错数字。

## 四、登录后实测(2026-09-11 22:00 起)

### ✅ 已实测确认

| 项 | 实测值 |
|---|---|
| 登录后 `.user-nav` | 「消息 简历 孙先生」,`img` ≥ 1(有头像) |
| 薪资可见性 | `.zp-hide-salary-text` = 0,薪资正常渲染 |
| 列表卡片数 | 15 张 / 页 |
| **「立即沟通」按钮** | `a.op-btn.op-btn-chat`,父容器 `div.job-detail-op.clearfix` |
| 按钮 href | `javascript:;` —— **是 JS 绑定点击,不能靠导航代替** |
| 按钮 `ka` 属性 | `cpc_job_list_chat_<岗位ID>`,**只属于当前详情面板选中的岗位**,不是逐卡片的 |
| 收藏按钮 | `a.op-btn.op-btn-like`(零风险,适合用来验证真实点击链路) |
| 岗位 ID 来源 | 卡片 `a.job-name` 的 `href` → `/job_detail/<id>.html` |
| 实测按钮位置 | 视口约 (1275, 232),104×34 |

### ✅ 打招呼链路:已全量实测(2026-09-11 22:05,由用户手动点一次 + agent 实时读 DOM)

#### 🔴 头号结论:「立即沟通」= **点下去就把招呼语发出去了**,不是打开输入框

点击后弹出的不是聊天窗,而是一个**事后确认框**:

```html
<div class="greet-boss-dialog">
  <div class="greet-boss-layer"></div>
  <div class="greet-boss-container">
    <div class="greet-boss-header">
      <h3>已向BOSS发送消息</h3>
      <span class="close"><i class="icon-close"></i></span>
    </div>
    <div class="greet-boss-body">
      <p class="greet-con">占用您百忙之中的一点时间，关注贵公司很久了，和我的职业规划很吻合，想和您聊聊</p>
      <span class="warm-tip">如需修改打招呼内容，请在【消息通知-设置招呼语】页面修改</span>
    </div>
    <div class="greet-boss-footer">
      <a href="javascript:;" class="default-btn cancel-btn">留在此页</a>
      <a href="javascript:;" class="default-btn sure-btn">继续沟通</a>
    </div>
  </div>
</div>
```

| 项 | 值 |
|---|---|
| 弹窗选择器 | `.greet-boss-dialog`(z=900),遮罩 `.greet-boss-layer`(z=910) |
| 标题 | `.greet-boss-header h3` = 「已向BOSS发送消息」 |
| 招呼语原文 | `.greet-con`(见上,这是**账号级预设**,不是本次动态生成的) |
| 提示 | `.warm-tip` = 「如需修改打招呼内容，请在【消息通知-设置招呼语】页面修改」 |
| 关闭弹窗 | `.greet-boss-footer a.cancel-btn`(「留在此页」) |
| 进聊天窗 | `.greet-boss-footer a.sure-btn`(「继续沟通」)→ **整页跳转** `/web/geek/chat` |

**这条决定了产品形态**:招呼语内容 BOSS 不让我们逐条定制。
点一次「立即沟通」发的就是账号里预设的那一条,文案由
【消息通知-设置招呼语】这个设置页决定(全局一条,不随岗位变)。

所以要发**按岗位定制**的话术,只有一条路:两条工序 ——
① 点「立即沟通」(发出预设招呼) ② 点「继续沟通」进聊天窗 → 写字 → 点发送。
等于每个岗位发 2 条消息、且第 1 条内容不可控。

#### 聊天页结构(`/web/geek/chat`)

| 目标 | 选择器 | 备注 |
|---|---|---|
| 输入框 | `div.chat-input[contenteditable=true]` | **不是 textarea**;空时内部是 `<br>` |
| 发送按钮 | `button.btn-v2.btn-sure-v2.btn-send` | 空输入时带 `disabled` 类;有内容后自动去除 |
| 消息列表 | `ul.im-list > li.message-item` | |
| 我方消息 | `li.message-item.item-myself` | |
| 对方消息 | `li.message-item.item-friend` | ⚠️ 见下方坑 |
| 送达状态 | `i.message-status.status-delivery` → 送达 | **发送成功的权威判据** |
| 已读状态 | `i.message-status.status-read` → 已读 | |
| 快捷键提示 | 页面文案「按Enter键发送,按Ctrl+Enter键换行」 | |

⚠️ **坑(实测踩到)**:「你与该职位竞争者PK情况」这张系统卡片
**也伪装成 `li.message-item.item-friend`** 混在消息列表里,但它**没有
`i.message-status`**。遍历时若不按状态节点过滤,会把系统卡片当成
"我方已发出的消息",从而**误判发送成功**。过滤规则:`li.message-item`
且 `querySelector('i.message-status')` 非空。

#### 写入文本的方式(关键)

| 方式 | 结果 |
|---|---|
| webbridge 的 `fill` | ✗ 输入框不是 input/textarea |
| 直接设 `innerText` / `textContent` | ✗ 不触发框架 input 事件,**发送按钮不会解禁** |
| **CDP `Input.insertText`** | ✓ 等价真实输入,发送按钮随即可用 |

必须先**真实点击聚焦**(`real-click .chat-input`),再 `Input.insertText`,
否则文字会落到失焦的旧元素上。长文本应**分段写入**(8~18 字/批,随机间隔),
一次性灌入长文本在内容风控看来更像脚本。

清空输入框:`document.execCommand('selectAll')` + `execCommand('delete')`,
会触发原生 input 事件,发送按钮随之回到 `disabled`。

#### 已删掉的待确认项

- [x] 点「立即沟通」之后发生什么 → **立即发送预设招呼语 + 事后确认框**
- [x] 聊天输入框的选择器 → `div.chat-input[contenteditable=true]`
- [x] 发送按钮的选择器 → `button.btn-send`(空输入时 `disabled`)
- [x] 是否有默认招呼语、能不能自定义 → 有,账号级预设,在【消息通知-设置招呼语】改
- [x] `/web/geek/chat` 消息页结构 → 见上表
- [ ] 「今日沟通次数已达上限」的提示文案 —— 尚未命中(没触发到上限,不猜)


## 五、参考项目的字段读取经验(仍适用)

- 公司名在卡片上是**截断显示**的(带 `...` 或 `…`),完整名称要去公司主页的工商信息取
  (`html.match(/企业名称：<\/span>([^<]+)</)`)——但那是获客需求,找工作用不到,仅备查
- 判断详情是否刷新完成:等详情面板里出现该岗位名前 10 个字
- 列表无限滚动;连续 3 次滚动无新增卡片 = 采完
- 读页面文本用 `textContent` 而不是 `innerText`:后者会强制页面重排,卡片多时很卡
