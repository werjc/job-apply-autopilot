# 全流程工作流与状态机

## 0. 角色与边界

- **用户**：提供账号、私有档案、岗位来源；决定是否自动提交；完成只能由本人完成的验证。
- **Agent**：读取私有工作区、编排流程、调工具、做回读与核验。它不猜、不编、不替用户签名或同意未知条款。
- **专用浏览器**：用户自己的 Chromium + 独立 profile；保存登录态。
- **本技能仓库**：只含公开代码与模板，不保存任何人的真实资料。

## 1. 一次完整的求职循环

```mermaid
stateDiagram-v2
    [*] --> Harvest: 用户提供来源 / 授权 AI 找岗
    Harvest --> Normalize: 原始岗位行
    Normalize --> Dedupe: 标准字段
    Dedupe --> Screen: 去重后线索
    Screen --> Queue: 通过硬门槛
    Queue --> Apply: 取下一岗
    Apply --> Auth: 需要登录
    Auth --> Apply: 登录完成 / 已有会话
    Apply --> Fill: 表单就绪
    Fill --> Verify: 所有必填通过
    Verify --> Human: 预览权限 / 需人工验证
    Verify --> Submit: auto_submit 且自检全绿
    Human --> Submit: 用户授权
    Submit --> Receipt: 成功页 / submissionId
    Receipt --> Log
    Log --> Report
    Report --> [*]
```

### 阶段一：初始化（仅首次）

1. 用 `autopilot.py init` 建私有工作区。
2. 用户填 `profile/candidate.json`、`answers.json`、`policy.json`，放材料到 `materials/`。
3. 用户登记岗位来源（见 `job-sources.md`）。
4. 启动专用浏览器（`browser_launch.py`），用户完成首次登录。
5. 运行 `privacy_scan.py` 确认技能仓库无个人信息；私有工作区永不跟随技能仓库提交。

### 阶段二：采集与归一化

把来源变成统一 schema，见第 2 节。每条岗位保留 provenance（来源名、原始 URL、抓取时间）。未核实字段填 `UNKNOWN`，不要从旧经验补全。

### 阶段三：去重与筛选

见第 3、4 节。产出两类：可排队 `queued`，和带原因的 `skipped` / `closed`。

### 阶段四：取岗与执行

`autopilot.py next` 只返回 `new/queued` 且未过截止日的岗位。每岗严格走 `one-click-apply.md`。一岗结束立即落账，不攒到最后。

### 阶段五：验收与学习

- 证据齐全才写 `submitted`。
- 将站点指纹、有效操作、失败例子写入私有 `adapters/`；可公开的部分先脱敏再贡献。
- 每日/每批报告：投成几家、卡在哪一步、真实证据、待用户处理清单、失败分类。

## 2. 规范数据模型

### 2.1 岗位队列 `data/job_pool.csv`

| 列 | 含义 |
|---|---|
| `lead_id` | 稳定唯一 ID，可用公司+岗位哈希，勿含个人信息 |
| `found_at` | 首次发现日期 ISO |
| `company` | 公司名 |
| `title` | 岗位原文标题 |
| `family` | 岗位族（packaging / ai_app / engineering / marketing / operations / …） |
| `location` | 城市/远程标记 |
| `work_mode` | onsite / hybrid / remote / unknown |
| `seniority` | campus / intern / full_time / unknown |
| `cohort` | 招聘届别，如 2027 |
| `source` | 来源名（对应 sources.json） |
| `source_url` | 岗位原始页面或公告 |
| `apply_url` | 实际投递入口 |
| `deadline` | 官方截止日期 ISO，或 `unknown`；区分展示期 |
| `priority` | `P0/P1/P2`（见优先级） |
| `status` | 状态机（见下） |
| `resume_variant` | 选用的简历版本 ID |
| `blocker` | 当前阻断原因，如 `login:sms`，正常为空 |
| `next_action` | 下一步动作 |
| `notes` | 备注（不存密码/验证码/敏感信息） |
| `applied_at` | 实际投递时间 |
| `current_stage` | 投递后阶段：Applied / Assessment / Interview / Offer / Rejected… |

**状态枚举**：`new` → `queued` → `in_progress` → `submitted`；旁支 `needs_user`、`failed`、`duplicate`、`skipped`、`closed`。`submitted` 只代表有证据的投递，不等同于面试。

### 2.2 投递审计 `data/application_log.csv`

| 列 | 含义 |
|---|---|
| `attempt_at` | 操作时间（带时区） |
| `company` / `title` | 目标 |
| `apply_url` | 投递页面 |
| `channel` | 北森 / Moka / 飞书表单 / 邮箱 / 其他 |
| `status` | draft / submitted / receipt_confirmed / failed / needs_user |
| `evidence` | 成功页文案、submissionId、投递记录原文、回执摘要 |
| `resume_variant` | 实际附件名或版本 ID（不要复制整份简历） |
| `answers_used` | 使用的答案键/口径摘要（不要存证件号等敏感值） |
| `confirmation_url` | 确认页/投递记录 URL（若含 token 先脱敏本地保存） |
| `confirmation_text` | 页面可见确认文本摘要 |
| `notes` | 异常、人工帮助、后续 |
| `idempotency_key` | 防重复落账键，如 `公司|岗位|轮次` |

### 2.3 私有档案

- `profile/candidate.json`：个人事实库（身份、联系方式、教育、经历、项目、技能、求职偏好、简历版本索引）。每条事实应可追溯；不写猜测。
- `profile/answers.json`：网申固定答案（籍贯、政治面貌、家庭联系人、期望薪资等）。敏感值只放本地私有；可按字段标记 `sensitive:true`。
- `profile/policy.json`：执行策略。至少包含：`auto_submit`、`allow_email_otp_autoread`、`daily_limit`、`allow_sensitive_autofill`、`sensitive_fields`。
- `materials/`：简历 PDF、照片、证明等二进制。
- `adapters/`：私有站点适配笔记（见 `adapters.md`）。

## 3. 去重规则

1. **强键**：规范化申请入口 URL（去 tracking 参数）相同 → 重复。
2. **业务键**：规范化公司名 + 岗位名 + 地点 + 招聘届别。公司去后缀（有限公司/集团/股份）但保留能区分子公司的部分。
3. **标题标准化**：全半角、括号、空格、大小写归一；不要用「短岗位名是长串子串」直接判重——中文里不同岗位会互为前缀/包含（例：一个标题包含另一个方向词不等于同岗）。
4. **残片判定**：只有当短名无分隔符且落在长名的某个独立片段时才视为重复，并保留人工复核抽样。
5. **已投库**：投简历前查 `job_pool.csv` 的 submitted 与 `application_log.csv`；站点「立即投递」可打开空白表 ≠ 未投过。
6. **重复提交发现**：若最终提交返回「已投递过」，按 `duplicate` 记入 notes，不反复重试。

## 4. 硬门槛与优先级（默认值，可用 policy 调）

### 硬性跳过候选（先核实再判）

- 岗位/公告明确只招硕博且不含本科；
- 非目标届别 / 已毕业社招要求 N 年经验且用户不满足；
- 纯实习（`title` 含「实习」且无校招正职；不要因正文写「可提前实习」误杀正职）；
- 外包/派遣/兼职（若用户明确排除）；
- 已下线、已截止（官方截止日期早于今天；平台展示期不等于截止日）；
- 重复或已有证据的已投；
- 用户 policy 明确排除的岗位族/地点/薪资/方向。

**专业不对口未必是硬门槛**：在用户选择海投时作为匹配风险与简历版本提示，不自动跳过。学历/届别以岗位原文为准。

### 优先级

| 优先级 | 判据示例 |
|---|---|
| `P0` | 截止 ≤ 3 天或名额紧急；且满足核心方向 |
| `P1` | 方向匹配 + 本科可投 + 截止明确且还有窗口 |
| `P2` | 可投但方向弱相关/地点弱偏好/长期开放 |
| `hold` | 关键事实 `UNKNOWN` 或需用户拍板（如敏感答案缺失） |

同等优先级按「截止日升序 → 方向匹配 → 发现时间新近」排序。

## 5. 异常恢复与可审计性

- 每个改动写前先备份/原子替换；`autopilot.py log` 自带幂等键。
- 遇到未知字段：先查 `answers.json` → 查用户 → 仍无则 `needs_user`，绝不编造。
- 两次写入无效、页面与预期不一致、非本操作触发的弹窗、登录失效：停手记录 blocker，可切换到下一岗（若用户选择失败继续）。
- 不要把验证码、密码、Cookie 值、证件号、完整个人联系方式写进报告。
- 一次任务失败也要写日志：`status=failed`，`evidence` 写具体错误现象，不把技术失败误写为岗位关闭。

## 6. 每日/批次收尾清单

1. 更新 `job_pool.csv` / `application_log.csv`。
2. 对已提交但未收到回执的：列入观察窗（常见几分钟到数小时）；保留成功页证据。
3. 对 `needs_user`：列明需要用户的唯一动作（扫码/短信/补材料/拍板工资等）。
4. 清理无用标签页；保留带草稿/验证态的页。
5. 记录新 adapter；`python scripts/privacy_scan.py .` 仅针对技能仓库，私有工作区绝不提交。
6. 输出简短状态表：每家一行，含证据摘要与下一步。
