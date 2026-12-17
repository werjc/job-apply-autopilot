# 隐私、安全与公开发布卫生

## 1. 两条隔离带

```text
公开技能仓库（本仓库，可发布到 GitHub）
  通用 SKILL.md / references / scripts / 占位模板
  ← 绝对禁止 ← 真实个人数据、岗位源、凭据

用户私有工作区（每人生成在自己的磁盘，推荐私有 backup，不提交公开）
  profile/candidate.json  个人事实
  profile/answers.json    固定答案/敏感信息
  profile/policy.json     授权策略
  materials/              简历、照片、证书
  sources/                自己的岗位源 URL 和映射
  data/                   队列与投递日志
  adapters/               私有站点经验（脱敏后才可贡献）
  reports/                证据、截图、日报
  browser-profile/        Cookie/登录态
```

- `autopilot.py init` 在私有工作区写入独立 `.gitignore`，但**不要把技能仓库目录当工作区**，也不要把工作区放进技能仓库子目录。
- 技能包里任何模板/文档不使用真实姓名、学校、电话、邮箱、证件号、成绩单、简历、照片、内推码、内推人、Base URL、授权码。
- 示例邮箱只用 `example.com / example.test` 等保留域；占位符用 `__SET_LOCALLY__`、`<WORKSPACE>`、`<TENANT>`。

## 2. 凭据边界

| 凭据 | 存放/读取 | 绝不 |
|---|---|---|
| 邮箱 IMAP/SMTP 密码/授权码 | 用户自己设置环境变量或系统密钥管理器，进程运行时注入 | 不写入脚本、`.env` 提交、README、日志、聊天回复；不打印 |
| 招聘站密码/短信码/邮箱 OTP | 用户在专用浏览器输入；OTP 当次用完即弃 | 不存 Cookie/密码到仓库；OTP 不写 report/application_log/adapter |
| 手机扫码/短信登录 | 用户本人在浏览器操作 | 不请用户把密码发到公开渠道；不接第三方代收短信 |
| 浏览器 Cookie/登录态 | 专用浏览器 profile（本地未跟踪） | 不导出 Cookie 文件、不提交 storage-state/HAR |
| 第三方 API key | 用户环境变量/密钥管理器 | 不硬编码、不贴到 issue/PR/截图 |
| Git push 凭据 | 系统 Git credential helper/SSH key | 不写进 remote URL/仓库文件/日志；不回显 |

## 3. 自动化隐私原则

- **最小读取**：探针只读完成任务所需的字段；不抓取页面无关内容/其他用户数据；邮箱只读本人并窗口限制。
- **最小输出**：报告/日志存摘要与证据，不转贴含证件号/密码/Cookie 的整页 HTML；截图只私有、非必要不截。密码框值必须脱敏。
- **最小持久化**：验证码、一次性验证 token 用后不落盘；敏感答案只在私有工作区/密钥存储，不写进 `answers_used` 原文。
- **最小权限**：`policy.json` 默认 `auto_submit=false`；`allow_email_otp_autoread=false`；只对用户明确授权的账户/轮次/站点生效。
- **简历/附件**：只从私有路径读取上传；不要把文件内容或绝对用户路径贴到公开 issue；匿名测试用合成占位文件。
- **删除/清理**：公开仓库历史中一旦出现密钥或隐私，仅新 commit 删除不够；需要重写历史或重新建仓库并吊销泄露凭据（若已暴露）。普通删除个人文件前确认不在 git 跟踪中。

## 4. 发布前检查清单

1. **确认仓库目录**：只有本技能文件；没有从私有工作区复制来的 PDF/DOCX/XLSX/JPG/CSV/HTML 快照。
2. **文字扫描**：
   ```bash
   python scripts/privacy_scan.py . --json
   ```
   退出码 0；无 findings。若模板中有 `you@example.com` 允许的保留域应通过。
3. **人工扫描敏感语义**：本人/他人姓名、学校、公司特有信息、内推码、真实 Base/表 ID/token、用户名路径、截图文字、测试数据、Git 作者邮箱。工具是底线，不替代人工。
4. **检查 Git 跟踪与历史**：
   ```bash
   git status --short
   git ls-files
   git log --stat --oneline
   ```
   若是从别的仓库复制文件/提交历史，确认没有带入旧历史、旧 remote、作者真实邮箱/凭据。新仓库从首 commit 就干净。
5. **检查 Git 配置**：提交作者名/邮箱是否愿意公开；不想暴露可设该仓库 `user.email` 为 GitHub 提供的 noreply 地址/匿名昵称；不要在 public URL 中含 token（如 `https://<token>@github.com/...` 会泄漏到 remote/config/log）。
6. **验证 `.gitignore`**：`.env`、`profile/`、`materials/`、`data/`、`sources/`、`adapters/`、截图、浏览器目录被忽略。
7. **CI/扫描**：推送后确认 GitHub secret scanning / push protection 无告警；若开了 Actions，CI 跑 tests + privacy scan。
8. **不清泄露日志**：若 privacy scan / git 历史发现真实密钥或手机号，不在 issue/commit message 里复述具体值；改为报告「file:line + 类别」。

## 5. GitHub 发布安全步骤（不给凭据回显）

- 使用 GitHub CLI 已登录态或系统 credential helper 完成 `repo create`/`git push`，无需在对话中展示 token。
- 若使用 Personal Access Token 做 API，放在进程环境变量中由脚本读取；不回显、不写文件、不拼进 remote URL、不输出请求头。
- **禁止**为了公开发布把本地私有 `.env`/授权码/简历当作附件上传；不要在 issue/PR/Release notes 放真实截图。
- 推送后最终验证：公开页面可见的仓库树只含预期通用文件；`git ls-files` 与远端内容一致；访问匿名 raw/API 检查 README 无隐私。

## 6. 账号与合规

- 只操作用户本人账户或已明确授权代办的账户；不同人的私有岗位源不共享。
- 遵守招聘网站条款与风控；人机验证由账号本人完成，不绕过、不批量注册假账号、不伪造身份/材料。
- 自动化失败/异常时停下写 blocker；不要把海投当无限重试攻击站点。
- 本仓库不含任何招聘站官方凭据/内部密钥；所有第三方接口使用均有被更改可能，上线前自行核实。
