# 常见招聘 ATS 实战手册

> 这些都是从真实校招页面总结的**经验起点**，不是厂商官方接口文档。前端会改版、不同公司可深度定制；每次以当前页面回读为准。若指纹不匹配，退回 `page-probe.js` 通用流程，不硬套旧坐标/旧类名。

## 1. 北森 Phoenix（`*.zhiye.com` / `*.hotjob.cn` 等）

**验证程度：高**（多站真实投递验证过校园招聘/社招页面）。不同客户站 UI 主题/字段不同，但 Phoenix 控件骨架高度相似。

### 1.1 入口与岗位发现

- 校园招聘列表常见 `https://<tenant>.zhiye.com/campus/jobs`，详情 `/campus/detail?jobAdId=<GUID>`，投递后 `/form`、`/form/friendly?...submissionId=...`、`/personal/deliveryRecord`。
- 列表是 SPA，首屏 DOM 只渲染部分。可优先使用页面自身 UI 搜索/筛选；如需要全量读取，可在页面上下文 `fetch` 站内公开职位 API（仅用于读取岗位，带 cookie 同上）：
  ```js
  await fetch('/api/Jobad/GetJobAdPageList', {
    method: 'POST', credentials: 'include',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({PageIndex: 0, PageSize: 100, LangType: 'zh_CN', Category: ['2'], KeyWords: '关键词'})
  }).then(r => r.json())
  ```
  - `Category`（校招/社招分类）可能必填；具体值需从当前站点核实。`Count` 与 `Data.length` 对照分页。接口路径/参数非正式承诺，改版则回到 UI 探针。
  - 详情 URL 常需 GUID `jobAdId`，而非列表里的数字编号。`IsDelivered` 可能滞后，不单独作成功/失败判据。
- 详情/列表返回的学历、专业、届别要用原文核实。某些岗位名称对多个专业开放但最终岗位表另有门槛。

### 1.2 登录（每站独立账号）

1. 详情点「立即投递」→ 登录弹层/页，可能是二维码默认 tab。
2. 切「邮箱验证/邮箱登录」：小图标或 tab 常是受控组件，先可信点击；无效时可调用组件自己的点击 handler，并用页面文本确认已切到邮箱 tab。
3. 输入邮箱 → **勾选隐私政策** → 点「获取验证码」。
4. 可能弹图形九宫格/滑块：按 `login-and-verification.md` 与用户协同；这是前端弹层，点获取码无请求不代表按钮坏了，先确认是否有验证弹层。
5. 读取邮箱验证码 → 填入 → 登录/注册。
6. 首次可能跳到 `/login/setPwd`：用户未授权设置密码时点击「跳过」。登录成功后再回详情页点「立即投递」，进入带 `jobAdId` + `userId` 参数的 `/form`。不要手工拼无参数表单 URL。

### 1.3 表单结构

- 字段单元 `.form-item`（不同站可能 `.form-item__label` 缺失）。标签取控件前第一个非空文本节点或 legend；检查星号/required class。
- 常见自动回填：上传 PDF 简历后站点解析姓名/电话/邮箱/学校/专业/学历/起止时间/照片等。**解析结果必须与事实库比对**，尤其专业名、时间、GPA、毕业年份。
- 常见待补：学习形式、籍贯/户口、生源地、入学时间、GPA、专业排名、英语等级、身高体重等（以该岗实际显示为准）。

### 1.4 Phoenix 控件配方

| 控件 | 识别 / 操作 / 回读 |
|---|---|
| 简单下拉 | 控件 `.phoenix-select`（可能含 `.phoenix-select__input`）；滚到视口中间→可信点圆心→选项常在 `[class*=common-unmodeled-layer__layerContent]` 纯文本行→精确点选项→回读字段 innerText/可见值双写 |
| 单选网格 | 面板多列选项行 `.list-item-container`；行首图标 `SPAN.icon-container`（常见位置=文字 x−约23px，**须现算**）；点图标→底部「已选 1/1」→点面板底部「确定」(`.phoenix-button__content`)才写入 |
| 三级地区 | 容器 `.area-selector-container`；点省名文字展开市→点市名文字展开区县→点区县行首图标选中（点文字可能只展开不选中）→底部「已选地区 N/…」→确定。只选到省/市取决于组件上限，回读完整字段值 |
| 分类树单选 | 面板左/右树，先点大类展开子项，目标行点行首 icon，已选计数更新→确定 |
| 多选（checkbox list） | 选项 `li.phoenix-selectList__listItem`，内部 checkbox；普通 `input.click()` 可能只改 DOM。优先可信点击；必要时调用组件 onClick 并检查 `--checked` 类；确认选择后再点面板「确定」 |
| radio 组 | `.phoenix-radio` 可能是无原生 input 的 div/span；可信点击或 `element.click()`，成功看 `phoenix-radio--checked`/aria-checked；重新读取选项，不凭坐标缓存 |
| 日期 | 两种日历布局见 `adapters.md`；`prev-year`/年标签定位目标年月，再点目标日；回读显示值 |
| 文件上传 | 多个 `input[type=file]` 对应简历、证件照、附件等；按 label/accept 对位。`DOM.setFileInputFiles` 后检查页面显示的文件名/缩略图；若页面仍显示未上传，交用户手点 |
| 长选项列表 | 只渲染部分行；用真实滚轮 `cdp.mjs scroll` 找目标，再 click |
| checkbox/隐私 | 检查 `input.checked` 或真实 class，不只看父 label 样式；如自定义组件不响应，优先可信点击 |

### 1.5 预览、提交、成功与落账

- 点「预览并提交」或类似按钮；部分站点再进预览页需勾隐私、点「确认投递」。
- 点击 footer 按钮前用 `elementFromPoint` 查是否被扩展浮层（例如受信填写器的悬浮按钮）挡住；只隐藏本任务自己的干扰浮层，不动站点模态。
- 提交后可能弹易盾九宫格等；完成验证后等待跳转。
- 成功页常见 `/form/friendly?...submissionId=<id>`，正文「投递成功…」。记录 `submissionId`、URL、岗位名、志愿序号。
- 再从 `/personal/deliveryRecord` 核对岗位与进度；回执邮箱可能另行发送或延迟，不能只用 API `IsDelivered`。
- 投递名额限制：某些站「每个人最多投 N 个/还可投 N 个」；投前确认本轮岗在额度内，别把前一岗的额度算错。

### 1.6 北森常见反例

- 隐藏窗口下只能输入不能点击 → 唤醒 lifecycle。
- 预览页按钮点不动但无红字 → 被填充扩展自己的悬浮按钮遮住；`elementFromPoint` 可证实。
- 下拉选了没写入 → 忘了点面板确定 / 只点文字没点图标 / 后续滚动使坐标漂移。
- `input.files` 有文件但页面仍必填 → 控件走自管上传，让用户手选。
- 重复投递提示 → 查旧台账/回执，按已投处理；不要因「立即投递」能打开空白表就误判漏投。

## 2. Moka 校园招聘（`app.mokahr.com` 及企业自定义域名）

**验证程度：中低（登录/入口层观察；不同企业租户表单差异大）**。Moka 是 SPA，企业校招页路径如 `https://app.mokahr.com/campus-recruitment/<tenant>/<id>#/jobs` 或自定义域名。

- 岗位列表/详情加载依赖 JS；先导航/等待页面稳定再读；若接口可读，只使用当前页自身正常会发的公开请求（不要伪造授权头）。
- 登录常见手机号/邮箱验证码、密码；可能会先弹验证或风控滑块。手机短信默认归用户手动；邮箱 OTP 需用户授权读信。
- 在自动化中观察到：「获取验证码」点击无倒计时不一定是没点到，可能是隐藏验证控件/风控未过/请求被拦。先看页面是否出现验证层，不要反复狂点。
- Moka 表单字段与控件实现随租户定制，**不要假设所有 Moka 都是同一套 DOM**。使用 `page-probe.js` 扫描，通用文本/下拉/日期/上传策略；每次验证一个控件。
- 若登录反复失败/验证过不去：记 `needs_user`（要求人工登录），登录态在 profile 中保留后 Agent 再接手。

## 3. 飞书招聘 / 飞书公开表单

### 3.1 飞书招聘职位站（`*.jobs.feishu.cn` 等）

- 职位列表/详情为飞书招聘 SPA；可直接读可见文本和链接。部分页面求职者登录/投递需手机验证码，验证码可能位于嵌入的验证中心 iframe（第三方域）。这类跨域验证 Agent 常无法直接代收，应引导用户在页面手动完成。
- 校园招聘与社招入口常分开；确认页面的届别与岗位类型后使用。

### 3.2 飞书公开表单（`feishu.cn/share/base/form/...` 或自定义域名）

**验证程度：中**（公开问卷类表单观察到可全自动；不同表单控件可能有差异）。

- 文本题常见 `[contenteditable="true"]` 富文本区域：先 `focus()`，用 `document.execCommand('insertText', false, text)` 写入，再读回文本；直接设 `innerText` 可能不触发组件状态。
- 单选/多选选项按可见文本精确匹配后点击；选项状态读 `aria-checked`/class/可见高亮。
- 文件题可能是 `input.attache-upload` 或隐藏 file input；`cdp.mjs upload` 设文件后等待上传成功 UI。
- 提交按钮可能在视口外：先滚到可见，再按新 rect 点击；提交后可能有「当前问卷仅能提交一次」二次确认，需再点最终「提交」并核对成功页/文本。
- 只提交用户授权的一份；公开表单通常不允许修改/重复提交，提交前逐题回读。

## 4. 其他自研/小众ATS

- **简道云/自定义表单**：常见无统一登录或自建登录；纯文本可能一次设值即成功，但下拉/日期/地区仍可能依赖真实事件。回到 `page-probe.js`，逐类试验；不因一个站成功就推断全平台。
- **Workday / Greenhouse / Lever / Taleo 等**：本技能不假设已验证；需要按通用能力现场生成适配笔记。许多有账号注册、邮箱/短信验证、多步表单、附件解析与 EEO/隐私问题；逐步保存草稿、避免长表单超时。
- **企业微信公众号/小程序入口**：浏览器自动化常受验证码/登录限制，按用户手势路径交给用户打开再接手，或记录 `needs_user`。
- **短信登录墙**：不绕过短信本身；记录 blocker `login:sms`，用户手动登录后复用会话。

## 5. 未知站点的通用起手式

```bash
node scripts/cdp.mjs tabs --match <host>
node scripts/cdp.mjs wake --match <host>
node scripts/cdp.mjs eval scripts/page-probe.js --match <host>
```

根据探针：

1. 若出现登录/验证：按登录文档先过。
2. 找简历上传 input，上传正确版本，等待解析。
3. 根据字段 label/类型生成填写计划；优先能稳定映射到 `candidate.json/answers.json` 的字段。
4. 每填 1–3 项重新扫描可见字段/错误，处理条件字段。
5. 自检后按授权提交；成功凭证据落账并写 adapter。
