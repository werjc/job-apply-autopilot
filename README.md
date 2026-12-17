# Job Apply Autopilot

**给 AI Agent 用的一站式求职投递技能**：从岗位源到投递回执，把「自动投递」做成可审计、可恢复、可扩展的工作流。

[![skills](https://img.shields.io/badge/Agent%20Skill-SKILL.md-111827)](SKILL.md)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![deps](https://img.shields.io/badge/runtime-Python%203.10%2B%20%7C%20Node%2022%2B-blue)](#环境要求)
[![privacy](https://img.shields.io/badge/privacy-public--safe%20by%20design-0f766e)](references/privacy-and-security.md)

> 本仓库只有通用方法、模板与工具。**不包含任何真实简历、姓名、电话、邮箱、证件号、Cookie、Token、邮箱授权码或私有招聘表链接。**

> **插件披露**：作者在实践中优先尝试过可选浏览器扩展 **一键批量投递简历（resume-batch-apply）v4.7.6**，不生效或未覆盖的站点用本仓库的 CDP 工具兜底。本仓库不包含该扩展源码、不强制安装；它请求的权限与角色见 [THIRD_PARTY.md](THIRD_PARTY.md)。

---

## 能做什么

| 能力 | 说明 |
|---|---|
| 岗位源接入 | 当前用户提供自己的飞书多维表格 / 看板 / CSV / 官方招聘页；也可授权 AI 自行搜索公开岗位源。**没有内置任何人的私有源。** |
| 找岗与筛选 | 统一岗位模型、硬性跳过规则、去重、截止日期、优先级与每日队列 |
| 登录与人机验证 | 专用浏览器持久登录态；可选 IMAP 一次性验证码；扫码 / 短信 / 图形验证与用户协同，不绕过站点验证 |
| 多 ATS 适配 | 北森 Phoenix、Moka、飞书招聘/公开表单、简道云、通用 HTML 表单；扩展优先 → 站点适配器 → 通用探针兜底 |
| 自动填表 | 标签/控件识别、可信点击与输入、下拉/级联/日期/多选/上传、逐字段回读 |
| 一键投递 | 单岗端到端：预检 → 登录 → 解析简历 → 填表 → 自检 → 提交 → 证据核验 → 落账 |
| 回执与跟进 | 邮箱回执解析、投递记录交叉验证、状态机与跟进窗口 |
| 越用越准 | 每次踩坑沉淀为 adapter note / JSON；坐标永不跨站复用 |
| 隐私优先 | 私有工作区与技能包物理隔离；发布前静态扫描；敏感字段默认脱敏 |

---

## 架构一览

```mermaid
flowchart LR
    S["用户自备岗位源\n飞书 Base / CSV / 官方页 / AI 搜索"] --> N["归一化与核实"]
    N --> D["去重 / 硬门槛 / 优先级"]
    D --> Q["私有队列 job_pool.csv"]
    Q --> A["单岗执行器<br/>one-click apply"]
    P["私有档案\n简历 · 事实库 · 答案库 · 附件"] --> A
    B["专用 Chromium<br/>持久登录态"] <-->|"CDP mjs"| A
    A --> L["登录 / 人机验证协同"]
    A --> T["页面探针 + 站点适配器"]
    T --> F["填表 / 回读 / 校验"]
    F --> V{"用户授权模式"}
    V -->|"preview_only"| H["交给用户确认"]
    V -->|"auto_submit + 自检通过"| SUB["提交"]
    SUB --> E["成功页 / submissionId / 投递记录 / 邮箱回执"]
    E --> G["落账 application_log.csv"]
    G --> W["adapter note 沉淀"]
    W -. 下次优先复用 .-> T
```

### 三层页面适配

1. **浏览器扩展 / 页内填充器**：若已安装可信的简历填写扩展（作者用过 **resume-batch-apply v4.7.6**，见 [THIRD_PARTY.md](THIRD_PARTY.md)），先探测其公开接口是否可用，速度最快；它只是可选加速层。
2. **站点适配器**：按域名 + DOM 指纹识别 ATS 家族，读取 `adapters/` 的私有适配记录，套用对应控件策略。
3. **通用探针 + CDP 兜底**：`page-probe.js` 读取控件/按钮/错误；`cdp.mjs` 发可信鼠标键盘与上传事件。任何新坑回写适配器。

---

## 快速开始

### 环境要求

- Python 3.10+（仅标准库）
- Node.js 22+（内置 `WebSocket`）
- Chrome / Chromium / Edge（建议用一个独立的 profile 跑投递）

### 1. 安装为 Agent Skill

把仓库放到你的 Agent 的 skills 目录（以常见客户端为例，路径按你的客户端文档调整）：

```bash
# Claude Code / 类似客户端：~/.claude/skills/<skill-name>
git clone https://github.com/<YOUR_GITHUB_USERNAME>/job-apply-autopilot.git ~/.claude/skills/job-apply-autopilot

# 或放在项目内
git clone https://github.com/<YOUR_GITHUB_USERNAME>/job-apply-autopilot.git .agents/skills/job-apply-autopilot
```

任何能读取 `SKILL.md` 的 Agent 都可使用；也可以直接把本仓库目录交给 Agent 并说「按 SKILL.md 帮我配置自动投递」。

### 2. 初始化「私有工作区」

**不要把真实资料写在本仓库目录里。** 另建一个目录：

```bash
python scripts/autopilot.py init --dir ~/my-private-job-workspace
```

生成：

```text
my-private-job-workspace/       ← 建议单独私有保管，见自带 .gitignore
├── workspace.json              # 浏览器端口、提交策略、每日限额
├── profile/
│   ├── candidate.json          # 个人事实库（占位符起步）
│   ├── answers.json            # 网申固定答案（占位符起步）
│   └── policy.json             # auto_submit / 邮箱验证码授权 / 敏感字段策略
├── materials/                  # 简历 PDF、证件照、成绩单等（只放本地）
├── sources/sources.json        # 你登记的岗位来源
├── data/job_pool.csv           # 岗位队列
├── data/application_log.csv    # 投递审计
├── data/follow_up.csv          # 跟进
├── adapters/                   # 你的站点适配笔记
└── reports/                    # 日报、证据摘要
```

编辑 `profile/candidate.json`、`answers.json`、`policy.json`，把对应简历/附件放进 `materials/`。模板里所有 `__SET_LOCALLY__` 都需要真实值；没有的信息保持 `UNKNOWN`，Agent 不会编造。

### 3. 添加岗位来源（必须由你提供）

**方式 A：飞书多维表格（如你关注某个公开校招汇总表）**

在浏览器登录飞书后，把**你自己的** Base URL 交给 Agent，或登记：

```bash
python scripts/autopilot.py add-source --dir ~/my-private-job-workspace \
  --name "my-campus-feed" --kind feishu_base \
  --url "https://<TENANT>.feishu.cn/base/<APP_TOKEN>?table=<TABLE_ID>&view=<VIEW_ID>"
```

仓库不会内置任何真实 Base URL，也不会默认向第三方发送请求。抓取流程见 [references/job-sources.md](references/job-sources.md)。

**方式 B：让 AI 自己找**

对 Agent 说：

> 按 job-apply-autopilot，不接我的私有表；请自己在官方校招官网/公开渠道找符合我档案的 2027 届岗位，先给我候选表和来源链接，核实后再投。

**方式 C：官方 API 拉取（可选）**：如果你的飞书自建应用已获授权读取这张表，可只在当前进程设置只读凭据，再用脚本导出原始记录：

```bash
export JOB_FEISHU_APP_ID='<your-app-id>'
export JOB_FEISHU_APP_SECRET='<your-app-secret>'
# 或使用短期 JOB_FEISHU_ACCESS_TOKEN；不要把任何 token 写进仓库
python scripts/feishu_source.py \
  --base-url "https://<TENANT>.feishu.cn/base/<APP_TOKEN>?table=<TABLE_ID>&view=<VIEW_ID>" \
  --out ~/my-private-job-workspace/sources/my_feed.raw.json
```

原始导出仍是飞书字段结构，先由 Agent 按你的字段映射归一化成线索 JSON（格式见 `templates/leads.example.json`），再导入：

```bash
python scripts/import_leads.py --dir ~/my-private-job-workspace \
  --file ~/my-private-job-workspace/sources/normalized_leads.json \
  --source-name "my-campus-feed"
```

没有开放 API 权限也完全可以：在飞书里手动导出 CSV/XLSX，或者把当前已登录的页面交给 Agent 只读抓取，或直接把招聘官网/公开渠道交给 Agent 搜。**不要因为抓不到别人的私有表而卡住：让用户提供自己的来源，或者授权 AI 自己找公开岗位。**

**方式 D：导出 CSV / 官方页面 / 招聘看板**：提供文件路径或公开接口文档；Agent 把原始表归一化成统一线索格式后，用 `import_leads.py` 写入私有队列。导出文件里可能有真实联系人/内推码，保留在私有工作区，别提交。

### 4. 启动专用浏览器

```bash
python scripts/browser_launch.py --port 9222 \
  --profile-dir ~/my-private-job-workspace/browser-profile
```

- 给 Agent 的 CDP 端点：`http://127.0.0.1:9222`
- 第一次扫码/登录由用户在这个浏览器完成，登录态留在专用 profile。
- 可选安装你自己的简历填写扩展；安装后重载页面再用。命令行 `--load-extension` 在新版 Chrome/Edge 已不可靠，建议用浏览器扩展页「加载已解压的扩展程序」。

### 5. 开始投递

可以直接对 Agent 说：

- 「按 job-apply-autopilot，读取我的私有工作区，从队列里投下一家。」
- 「把这次遇到的北森控件/这个新网站整理进 adapter。」
- 「今天再投一家 AI 应用岗，自动提交权限只限这一轮。」
- 「只填到预览页，别提交。」

或命令行辅助：

```bash
python scripts/autopilot.py next --dir ~/my-private-job-workspace --limit 5
node scripts/cdp.mjs tabs --match zhiye.com
node scripts/cdp.mjs wake --match zhiye.com
node scripts/cdp.mjs eval scripts/page-probe.js --match zhiye.com
```

---

## 工具速查

### `scripts/autopilot.py` — 私有工作区与队列

| 命令 | 用途 |
|---|---|
| `init --dir PATH` | 从空白模板建私有工作区（拒绝覆盖已有配置） |
| `add-source ...` | 登记/更新用户自备岗位源（URL 只存私有工作区，不进公开仓库） |
| `sources --dir PATH` | 列出已登记来源 |
| `next --dir PATH --limit N` | 按优先级/截止日给出下一批可排队岗位 |
| `log --dir PATH --company ... --title ... --status submitted --evidence "..."` | 幂等追加投递审计并同步队列状态 |

### `scripts/feishu_source.py` / `scripts/import_leads.py` — 自备岗位源接入

- `feishu_source.py`：只读拉取用户自己的飞书多维表格（Bearer token 或自建应用 tenant token 从环境变量读取），输出原始记录到私有路径；不内置任何真实 Base URL。无 API 权限时改用手动导出。
- `import_leads.py`：把归一化后的线索 JSON/JSONL 写入 `data/job_pool.csv`，自动跳过重复的「公司 + 岗位」，逐条报告无效行；字段模板见 `templates/leads.example.json`。

### `scripts/browser_launch.py` — 专用浏览器

探测本机 Chrome/Chromium/Edge，按给定端口与 profile 启动并等待 CDP 就绪；已运行时直接复用。

### `scripts/cdp.mjs` — 轻量 CDP CLI（Node 22+）

| 子命令 | 作用 |
|---|---|
| `tabs` / `info` | 列出标签页（别名 `list`） / 查看端点信息（别名 `version`） |
| `wake` | `Page.setWebLifecycleState(active)` + `Emulation.setFocusEmulationEnabled(true)`，修复后台/隐藏标签页丢弃可信输入 |
| `eval <file.js>` 或 `eval --file F --expr JS` | 在页面主世界求值，自动 wake 解冻，支持 `--await`、返回 JSON；超时可设 |
| `click <x> <y>` | 可信左键/中键/右键点击，可设 `--count`、`--modifiers`、`--wait`；自动 wake |
| `type <text>` | 可选 `--selector` 聚焦、`--clear` 清空，再用 `Input.insertText` 写入；不打印输入内容 |
| `key <name>` | `Enter` / `Tab` / `Escape` / 方向键等可信按键 |
| `scroll <x> <y> <deltaY>` | 真实滚轮事件（虚拟长列表必需）；自动 wake |
| `upload <selector> <file>` | `DOM.setFileInputFiles` 设置文件并回读 `input.files`（只作输入层证据，站点是否接受仍看可见 UI） |
| `screenshot <file>`（别名 `shot`） | 仅用于人工验证/故障留证；日常状态优先读文本，省 token 又少暴露隐私 |
| `new URL` / `close ID` / `send --method ...` | 新开/关闭标签、发原始 CDP 命令（进阶） |

### `scripts/page-probe.js` — 通用页面探针

一次返回：URL/标题/可见性/视口、字段（标签、类型、当前值、必填、勾选态、坐标、是否在屏内、附近文字）、按钮、对话框和可见错误。密码框值始终脱敏。它只是**读**；不做任何提交。

### `scripts/imap_otp.py` — 只读邮箱一次性验证码/回执

只用环境变量读取凭据：

```bash
export JOB_IMAP_HOST=imap.example.com
export JOB_IMAP_USER=you@example.com
export JOB_IMAP_PASSWORD='<app-password-from-keyring>'

python scripts/imap_otp.py --sender "noreply@" --subject "验证码|verification" --minutes 10
```

使用 `BODY.PEEK[]`，不改变已读状态；默认只输出摘要和候选码，不落盘。仅用于用户本人邮箱。

### `scripts/smtp_apply.py` — 邮件投递（可选）

默认**只做预览不发送**；必须显式 `--send` 才发。凭据来自 `JOB_SMTP_*` 环境变量，草稿核对收件人、主题、正文文件、附件后才允许发送。

### `scripts/privacy_scan.py` — 发布前脱敏扫描

```bash
python scripts/privacy_scan.py .
```

扫描 GitHub/OpenAI/AWS 等常见密钥前缀、私钥头、真实邮箱、手机号、身份证号模式、本机用户路径及二进制文档（PDF/图片/Office）残留。退出码非 0 表示有发现；报告中不打印完整密钥。

---

## 沉淀下来的核心实战经验

这些不是纸上谈兵，而是从大量真实校招网申里换来的规则：

1. **隐藏标签页会丢可信点击/按键**：`document.visibilityState === 'hidden'` 时，`Input.dispatchMouseEvent` / `dispatchKeyEvent` 可能全部被丢弃，而 `Input.insertText` 仍可写文本，表现为「能打字、点不动」。先 `wake`：`Page.setWebLifecycleState({state:'active'})` + `Emulation.setFocusEmulationEnabled({enabled:true})`。
2. **坐标永远现算**：滚动、视口、弹层都会让 rect 漂移。点击前 `scrollIntoView({block:'center'})`，重读 `getBoundingClientRect()`，检查目标在 `innerHeight` 内且 `elementFromPoint` 命中预期控件/未被自家浮层遮挡。
3. **React 受控组件不认所有合成动作**：原生 setter + `input` 事件在 Phoenix 文本框可能只改 DOM 不改状态；改用 `focus()` + `Input.insertText`。多选 checkbox 的 `input.click()` 可能不更新 React state，需要真实点击或组件级 handler，并回读已选态。
4. **下拉/日期/地区/树形选择**：点选项图标或点击面板「确定」的步骤因组件而异；回读口径是页面可见文本与表单状态的**双写值**，不是 `element.value`。
5. **上传成功看可见结果**：某些站点 `DOM.setFileInputFiles` 后 `input.files` 有值但页面仍显示「必填」。文件名出现在附件列表 + 必填红字消失才算成功；否则邀请用户手动选文件（10 秒）。
6. **「立即投递」不等于没投过**：有些站去重发生在最终提交时，会返回「已投递过该职位」。填表前先查队列/回执；收到重复提示按已投处理并记录证据。
7. **成功判定优先级**：成功页/唯一确认码 → 投递记录页 → 邮箱回执。某些接口的 `IsDelivered` 字段会滞后或不更新；浏览器还开着/关着都不算证据。
8. **邮箱验证码自动读取**：只用 IMAP 只读 + `BODY.PEEK[]`，限制发件人/主题/时间窗；验证码短时有效、不写日志/仓库，超时重新获取。
9. **人机验证与人工手势**：扫码、手机短信、图形验证属于账号本人验证。Agent 可以把页面带到需要验证的位置、整理提示或等待用户完成；不绕过、不接第三方打码。带状态页绝不复开，避免验证通过态/草稿丢失。
10. **新站先记指纹**：域名、登录方式、控件类名、无效尝试、有效操作、验证日期写进私有 `adapters/`；下次同域优先适配器，绝不跨站复制坐标。

更多细节见 [references/adapters.md](references/adapters.md) 与 [references/troubleshooting.md](references/troubleshooting.md)。

---

## 真实能力边界

- **不是万能外挂，也不是 100% 无人值守**：招聘站改版、人工验证、短信、单岗名额上限、专业/届别门槛都需要实时判断。技能提供的是可复用方法 + 工具 + 状态管理，不是承诺任何站永远一次成功。
- **自动提交默认关闭**（`policy.json` 的 `auto_submit=false`）。打开后仍逐岗自检，异常、技术失败或需要人机验证时立即停手或转交用户。
- **不内置第三方招聘站凭据**。`imap_otp.py` / `smtp_apply.py` 只读环境变量，不存密钥文件；`.env` 被 `.gitignore` 忽略。
- **不保证兼容所有 ATS**：已沉淀的真实站点经验见 [references/ats-playbooks.md](references/ats-playbooks.md)，未知站点走通用探针并随时准备人工协同。

---

## 参与贡献

欢迎提交经脱敏的新 ATS 适配记录、通用控件策略或 bug 修复。贡献前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md) 并运行：

```bash
python -m unittest discover -s tests -v
python scripts/privacy_scan.py .
```

**严禁**在 issue、PR、测试数据、截图中提交真实简历、联系方式、账号、Cookie、Token、授权码、私有招聘源链接。详见 [SECURITY.md](SECURITY.md)。

## 许可

[MIT](LICENSE)
