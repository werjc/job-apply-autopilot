---
name: job-apply-autopilot
description: "面向真实招聘网站的 AI 求职投递工作流。用于自动找岗、接入用户自备岗位源（飞书多维表格/招聘看板/官方页面）、核实与去重、登录与邮箱验证码、识别 ATS 页面结构、自动填表与回读、人工验证协同、提交、回执核验、看板落账与跟进，以及把新站点的适配经验沉淀成可复用 adapter。触发词：自动投递、网申自动化、帮我投简历、批量投递、今天再投一家、填网申、一键投递、秋招海投。"
license: MIT
---

# Job Apply Autopilot

把「找岗 → 核实 → 排队 → 登录 → 填表 → 校验 → 提交 → 核验 → 落账 → 跟进」做成一套可执行、可审计、可扩展的 Agent 工作流。

> **核心承诺**：岗位源由当前用户提供或授权发现；个人资料只从用户自己的私有工作区读取；每一份投递都有证据；每次失败都能解释、能恢复、能沉淀为适配经验。

> **插件披露**：作者实践中优先尝试过可选扩展「一键批量投递简历」（resume-batch-apply v4.7.6），扩展失效或未覆盖时由本技能的 CDP 工具兜底；本技能不包含其源码、也不要求安装。完整权限与替代说明见 `THIRD_PARTY.md`。

## 何时使用

用户说「继续投」「今天再投一家」「按这个表批量网申」「这个网站怎么填」「把这次踩坑记下来」时使用。一次只推进一个明确目标：**首次初始化、接入岗位源、筛选、填表、提交、接续或复盘**。

## 先做三件事（任何一次运行）

1. **确认私有工作区**：没有则 `python scripts/autopilot.py init --dir <PRIVATE_WORKSPACE>`；绝不把真实简历、答案、源表链接或账号信息写进本 skill 目录。
2. **确认岗位源**：只使用用户本次提供的来源。来源不存在时，请用户提供自己的飞书表/看板/导出的 CSV，或明确授权 Agent 从公开渠道找岗。**不内置、不猜测、不借用他人的私有 Base URL。**
3. **确认动作权限**：读取私有 `profile/policy.json` 或问用户本次是「仅填到预览页」还是「自动提交」。`auto_submit=true` 只代表用户已授权本批次自动提交；保持逐岗可追溯、异常即停。

完整证据纪律见 `references/privacy-and-security.md`。

## 资源地图（按需加载）

| 你需要做什么 | 读什么 / 用什么 |
|---|---|
| 全流程状态机、数据模型、筛选与优先级、异常恢复 | `references/workflow.md` |
| 接入用户的飞书多维表格、AI 自己找岗、岗位归一化 | `references/job-sources.md` |
| 登录态复用、邮箱验证码、扫码/短信/图形验证协同 | `references/login-and-verification.md` |
| 适配器模型、控件指纹、动态坐标、Phoenix/通用填写策略 | `references/adapters.md` |
| 北森、Moka、飞书招聘/公开表单、简道云等实战差异 | `references/ats-playbooks.md` |
| 单岗一键投递的逐步执行卡与停止条件 | `references/one-click-apply.md` |
| 邮件投递核对、回执解析、跟进窗口 | `references/email-and-receipts.md` |
| 常见故障：隐藏标签页、超时、弹窗、上传、报错 | `references/troubleshooting.md` |
| 发布前脱敏、密钥边界、公开仓库卫生 | `references/privacy-and-security.md` |
| 初始化/来源登记/取下一岗/落账 | `scripts/autopilot.py` |
| 飞书 Base 只读拉取（可选；用户自备 Base 与授权） | `scripts/feishu_source.py` |
| 归一化线索 JSON/JSONL 入队 | `scripts/import_leads.py`、`templates/leads.example.json` |
| 启动专用浏览器、CDP 唤醒与可信输入 | `scripts/browser_launch.py`、`scripts/cdp.mjs` |
| 读取 IMAP 一次性验证码/回执、SMTP 投递邮件 | `scripts/imap_otp.py`、`scripts/smtp_apply.py` |
| 发布前扫描个人信息与密钥 | `scripts/privacy_scan.py` |
| 通用页面控件/按钮/错误探针、适配器模板 | `scripts/page-probe.js`、`templates/adapter.template.json` |

## 默认工具链

要求：Python 3.10+，Node.js 22+（内置 `WebSocket`），一个 Chromium 系浏览器。无需安装 npm 依赖。

```bash
# 1. 建私有工作区（模板全是占位符）
python scripts/autopilot.py init --dir ./my-private-job-workspace

# 2. 启动专用浏览器配置（登录态留在 profile，不污染日常浏览器）
python scripts/browser_launch.py --port 9222 --profile-dir ./my-private-job-workspace/browser-profile

# 3. 登记用户自备来源
python scripts/autopilot.py add-source --dir ./my-private-job-workspace \
  --name "my-feishu-base" --kind feishu_base \
  --url "https://<TENANT>.feishu.cn/base/<APP_TOKEN>?table=<TABLE_ID>&view=<VIEW_ID>"

# 3b. 有只读 API 权限时导出原始记录；否则用户手动导出 CSV，或授权 Agent 从公开渠道找岗
# 凭据只放当前进程环境变量：JOB_FEISHU_APP_ID / JOB_FEISHU_APP_SECRET（或短期 JOB_FEISHU_ACCESS_TOKEN）
python scripts/feishu_source.py \
  --base-url "https://<TENANT>.feishu.cn/base/<APP_TOKEN>?table=<TABLE_ID>&view=<VIEW_ID>" \
  --out ./my-private-job-workspace/sources/my_feed.raw.json
# Agent 按字段映射归一化（模板 templates/leads.example.json），再入队
python scripts/import_leads.py --dir ./my-private-job-workspace \
  --file ./my-private-job-workspace/sources/normalized_leads.json --source-name "my-feishu-base"

# 4. 看队列里下一岗
python scripts/autopilot.py next --dir ./my-private-job-workspace --limit 10

# 5. 看当前页（先唤醒，再只读结构化探针）
node scripts/cdp.mjs wake --match <HOST_SUBSTRING>
node scripts/cdp.mjs eval --file scripts/page-probe.js --match <HOST_SUBSTRING>

# 6. 可信点击/输入/上传（坐标是 CSS px，每次现取，不缓存）
node scripts/cdp.mjs click 640 480 --match <HOST_SUBSTRING> --wait 800
node scripts/cdp.mjs type "要输入的文本" --match <HOST_SUBSTRING> --selector "#email"
node scripts/cdp.mjs upload --selector "input[type=file]" --file "/abs/path/to/resume.pdf" --match <HOST_SUBSTRING>
```

`cdp.mjs` 的所有子命令与选项：`node scripts/cdp.mjs --help`。

## 单岗投递的执行卡（摘要）

1. **取岗**：从队列取一个可投岗；再次核实仍在招、面向用户届别、非硬性跳过、未重复投递。
2. **预检**：选定简历版本；确认必需答案与附件都在私有工作区；确认浏览器在线。
3. **开页**：优先复用已有标签页；需要新页时只开一个；先观察，不盲点。
4. **过登录墙**：先看是否已登录；需要时按 `references/login-and-verification.md` 走，邮箱取码仅限用户授权，扫码/短信/图形验证与用户协同。
5. **上传简历**：触发站点解析；只看页面可见结果和回读值，不把「input.files 有值」当作上传成功。
6. **读表单**：用 `page-probe.js` 或站点适配器，拿到全部字段的标签、类型、当前值、必填、可见坐标；对未知控件先小步探测。
7. **计划与填写**：只从候选人事实库映射，缺失信息不得编造；敏感字段按用户策略处理；一次填一组并逐个回读。
8. **提交前自检**：必填非空、选项值与标签逐字一致、上传文件名可见、隐私协议确实勾选、按钮未被自家浮层遮挡、无红字校验。
9. **验证**：出现图形/短信/扫码等人工验证时，不绕过；请用户在其浏览器内完成，或按用户明确指示协同点击。
10. **提交**：只有当前权限允许且自检通过才点最终提交。成功后抓取 `submissionId`、确认文案或确认页 URL。
11. **验真**：成功页/投递记录/邮箱回执交叉确认；未确认前不得写成「已投成」。
12. **落账**：`autopilot.py log` 追加投递日志、更新队列状态、保存证据摘要；派生材料和证据只留在私有工作区。
13. **收尾**：关闭本轮临时标签页（保留带草稿或待用户验证的状态页）；把新踩的坑写成 adapter note，而不是硬编码到通用规则。

## 铁律

- **事实不从模型记忆里来**：公司、岗位、链接、截止日、邮箱、姓名、证件号、成绩、薪资都必须来自实际读到的来源或用户提供。缺失写 `UNKNOWN`，不要填「猜一个」。
- **不重复造投递**：投递前查队列与日志；「立即投递」能打开空白表不代表没投过，重复校验可能发生在最终提交时。
- **不做跨站坐标复用**：所有按钮/九宫格/下拉坐标现取；视口变化、滚动后重新读 `getBoundingClientRect()`。
- **不把验证码、Cookie、密码、授权码写入仓库或日志**；只看值/长度做状态判断，敏感字段回显时脱敏。
- **不伪造成功**：没有提交成功页、记录页或回执时，最多写 `unverified` 并说明原因。
- **不替用户海投到未授权账户**；批量模式也逐岗记录、逐岗可停。
- **一次失败要变成资产**：将失败站点、控件指纹、有效操作和反例写进 `adapters/`，下次优先复用。

## 交付验收

一次「帮我投一家」至少交付：

| 项 | 内容 |
|---|---|
| 目标 | 公司、岗位、城市、来源链接、岗位链接 |
| 结果 | `submitted` / `needs_user` / `failed` / `skipped` / `duplicate` |
| 证据 | 成功页文案 + 确认 URL / `submissionId` / 投递记录 / 邮箱回执（有几项写几项） |
| 落账 | `data/job_pool.csv` 与 `data/application_log.csv` 已更新 |
| 后续 | 下一步动作或明确的用户手势（如「请在专用浏览器完成扫码」） |
| 沉淀 | 新站点/新控件是否写入 adapter note |

发布自己的适配经验前先运行 `python scripts/privacy_scan.py .`，并阅读 `references/privacy-and-security.md`。
