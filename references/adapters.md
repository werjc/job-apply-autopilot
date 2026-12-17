# 页面适配器模型与通用控件策略

## 1. 适配器是什么

适配器 = 某类招聘页面的**可复用经验包**：如何识别、如何登录、每种控件怎么操作、如何验证、哪些坑不要再踩。它不是硬编码某一次投递的坐标或答案。

优先级：

```text
页内已安装的受信填报扩展（如公开接口可用）
  > 站点家族适配器（domain + DOM fingerprint）
    > 通用语义探针 + 逐控件试探
      > 请求用户手动协助
```

每完成一个新站点，按 `templates/adapter.template.json` 写一份私有 `adapters/<id>.json`（或 `.md` 笔记）。只有确认无个人数据/租户信息的部分才能提回公共仓库。

## 2. 适配器最小字段

```json
{
  "schema_version": 1,
  "id": "ats-family-or-site",
  "verified_on": "YYYY-MM-DD",
  "scope": "verified pages / limits",
  "match": {"host_suffixes": ["careers.example.test"], "dom_fingerprints": ["[data-testid=apply-form]"]},
  "login": {"detect": "visible text/selectors", "methods": ["session", "email_otp", "qr", "sms"]},
  "controls": {
    "text": "trusted-focus-then-Input.insertText",
    "custom_select": "scrollIntoView -> trusted click -> live rect -> option -> verify text",
    "upload": "DOM.setFileInputFiles then check visible filename"
  },
  "submit": {"precheck": ["required fields", "privacy checkbox", "visible attachment"], "verification": "none|human", "success_signals": ["unique confirmation text/id"]},
  "pitfalls": ["what failed and why"],
  "notes_url": "docs or private note"
}
```

- `verified_on` 与 `scope` 必填。只验证了一个样本就说一个样本，不把单站经验写成全站定律。
- DOM 指纹优先用稳定语义属性（label 文案、role、name、稳定 data 属性）；不把随机 hash class、个人数据或某次坐标写进指纹。
- 适配器里不放密码、cookie、候选人的姓名/证件号、私有 Base token。

## 3. DOM 探测顺序

1. **看状态**：`cdp.mjs eval` 只读 `location.href`、`document.visibilityState`、`document.body.innerText` 摘要（或直接用 `page-probe.js` 的结构化字段），避免每次整页截图。
2. **查已知适配**：域名/路径/DOM 指纹是否命中；命中先按已验证流程，偏离时立即退回探测而非硬点。
3. **通用探针** `scripts/page-probe.js`：输出字段标签、类型、值、必填、坐标、在屏内、附近选择选项、按钮、错误/弹窗。
4. **只对当前需要的字段操作**：先小范围试验一个控件并回读；不要先批量盲填全部。
5. **新增经验**：哪个 selector 有效、选了哪些步骤、页面反馈是什么，写进私有 adapter。

## 4. 可信输入基础：CDP 生命周期、焦点、坐标

### 4.1 先唤醒再操作

后台或不可见标签页里，Chrome 可能丢弃 `Input.dispatchMouseEvent` 和 `Input.dispatchKeyEvent`，但 `Input.insertText` 仍成功 → 典型症状「字能进去、按钮点不动、下拉没反应」。

`cdp.mjs` 所有交互命令前会尝试：

```text
Page.enable, Runtime.enable
Page.setWebLifecycleState({state:"active"})
Emulation.setFocusEmulationEnabled({enabled:true})
```

必要时也可发送 `Page.bringToFront`。这不是绕过风控，只是让正常浏览器输入到达页面。

### 4.2 坐标是 CSS 像素且会漂移

- `cdp.mjs click x y` 的 x/y 对应页面 `getBoundingClientRect()` / `elementFromPoint` 的 CSS px，不是高分屏截图原始像素。若拿截图量坐标，记着除以 `devicePixelRatio`；最好根本不用截图量控件。
- 每次交互前：`el.scrollIntoView({block:"center"})` 后**重新**读 rect；检查 rect 在 `innerWidth × innerHeight` 内。
- 用 `document.elementFromPoint(x,y)` 验证该点确实命中目标或其后代；若是别的固定浮层，先处理遮挡（隐藏自己的填充浮层按钮，或滚动/关闭弹层），不要盲点。
- 页面尺寸可能随响应式布局变化；不要缓存上一次坐标甚至同一轮中的旧 rect。

### 4.3 文本输入

1. 找到输入框：`page-probe.js` 的 label/placeholder 或适配器 selector。
2. `scrollIntoView({block:"center"})` → `el.focus()`（可选 `el.select()` 清空）。
3. 通过 CDP `Input.insertText({text})` 写入。它像输入法插入文本，能触发真实 input 事件。
4. 对受控 React 组件，直接 `el.value = x` 或原生 setter + 合成 input 事件经常只改 DOM，不改组件状态；表现为页面回读仍是旧值/校验仍报必填。优先 CDP 可信逐键/插入。
5. 回读页面可见值或受控状态；不能只看 `input.value`。

### 4.4 按钮与链接

- 先尝试真实点击 `cdp.mjs click x y`。
- 如果元素是受控组件被其他透明层遮挡，确认遮挡者；只移除本任务自己注入的已知非站点浮层（例如已安装扩展的 `#rba-*`），不要删站点自己的保护层/验证码。
- 点击后不要立刻再点；等待页面状态变化（aria-busy、按钮禁用、URL 变化、加载完成）。无变化先读错误/弹窗，不连续重试制造重复提交。

## 5. 控件类型策略

| 控件 | 识别线索 | 稳健操作 | 成功回读 |
|---|---|---|---|
| 原生文本/textarea | `input[type=text]`, `textarea` | 聚焦 + `Input.insertText` | 可见值/校验通过 |
| React/Ant/Phoenix 文本框 | 自定义包装但内部有 input | 同上；不要只设 value | 字段显示值变化 |
| 原生 select | `select` | 优先 CDP 点击展开后选择；或设置后 dispatch input/change（React 可能不认，需回读） | 显示值与选中 option |
| 自定义下拉 | `role=combobox`、`.phoenix-select`、`.ant-select`、`.el-select` | 先滚到控件 → 可信点击开面板 → 读当前可见选项 rect → 点击匹配项（精确文案）→ 必要时点确定 | 字段文本/已选态更新；面板关闭 |
| 网格单选 | 弹层里 radio 行 | 点行首图标而不是文字；看选中态；点面板确定 | 字段值更新 |
| 多选/标签 | checkbox 列表、`role=listbox` | 可信点击；原生 `input.click()` 可能只改 DOM；可尝试组件 handler 但需真实验证 | 勾选 class/状态 + 确定后字段值 |
| radio | 常为 div/span 伪装，或无原生 input | 尝试可信点击；检查 checked class/aria-checked | 单选项高亮且字段有值 |
| 日期 | 输入框/日历弹层 | 点控件打开 → 识别年/月视图类型 → 导航到目标年月 → 点目标日 | 字段显示 `YYYY-MM`/`YYYY-MM-DD` |
| 级联地区/树形单选 | 省/市/区、分类树 | 打开 → 逐级点文字展开 → 叶子/目标节点点行首图标/复选框 → 读「已选 N」→ 确定 | 字段值/完整路径写入 |
| 文件上传 | `input[type=file]`/上传按钮 | 先找对 input（简历/照片/附件可能多个）；CDP 设文件；等待；看页面可见文件名 | 文件名出现在 UI + 必填错误消失 |
| 日期范围/至今 | checkbox + 两个日期 | 按 label 行定位；勾「至今」可能让结束日期禁用；逐字段回读 | 两个控件状态一致 |
| 富文本/contenteditable | `contenteditable=true` | focus + `Input.insertText` 或 `execCommand('insertText')`；必要时清空 | 文本回读（不要粘贴整段敏感内容到日志） |

### 5.1 React 事件补充

- 某些 React 受控复选/单选对合成 DOM 事件不更新 state：真实 CDP 鼠标点击更可能。若必须组件级调用，先确认该站点/版本且只对目标选项操作，如通过元素上的 `__reactProps$*` / `__reactEventHandlers$*` 找到 `onChange`/`onClick` 并调用；这属于高脆弱兜底，调用前后必须回读选中态，绝不能扩展到验证码绕过或任意代码执行。
- 每次只改一个字段；页面可能因前面字段变化重渲染，旧元素引用/坐标全部失效。

### 5.2 日期面板的两种布局

1. **年标签 → 年列表 → 月 → 日**：点字段打开后点年份文本，出现年份列表点目标年，再点月份，最后点日。
2. **箭头翻页**：顶部只有 `prev-year`/`prev-month`/`next-month`/`next-year`，点 `prev-year` 到达目标年，再从 12 月网格或月标签选择。
- 目标年月先由私有事实库确定；月/日中文文案如 `9月`、`1日` 从实时面板读 rect 精确点击。
- 面板常渲染在视口外或下方，先滚动控件到中间再点；打开看 rect 是否 `y < innerHeight`。

### 5.3 长选项列表

- 若虚拟列表只渲染 20 行：不要只改 `scrollTop` 或一次性遍历 DOM 期待全量；使用 `cdp.mjs scroll x y <deltaY>` 发真实滚轮逐屏查找，每屏读可见候选，命中后现取坐标点击。
- 选项匹配必须逐字一致（全角/半角、波浪号、括号）；匹配失败先清掉打开的面板，避免下一次输入落到旧面板。

## 6. 上传与解析

1. 枚举 `input[type=file]`，结合 `accept`、附近 label、顺序确定用途（常见：简历、证件照、成绩单、作品集）。不确定时不要乱填。
2. `DOM.setFileInputFiles` 设绝对路径（支持多文件时逐个/按数组），等待站点上传/解析。
3. 校验：
   - 页面可见附件名/缩略图/删除按钮出现；
   - 必填错误消失；
   - 自动解析出的学校、专业、时间与私有事实库一致（差异要人工确认，不理所应当覆盖）。
4. 某些站方上传控件自管上传逻辑，设完 `input.files` 页面仍显示未上传：先触发 change/input；仍无效则把这一步交用户手动选文件（10 秒）后继续，别反复硬试。
5. 文件命名、版本、内容不要写进公共日志；私有日志只记版本 ID。

## 7. 提交前校验

- [ ] 必填控件都有合法值（页面状态/错误红字为准，不只看 DOM value）。
- [ ] 条件字段（选了某选项才出现）重新扫描，不漏填。
- [ ] 下拉/地区/日期/多选显示值正确，不只选了未点确定。
- [ ] 附件文件名正确且可见；简历版本符合该岗位策略。
- [ ] 隐私协议/声明 checkbox 的 `input.checked` 或 aria-checked 为真（不只看样式）。
- [ ] `elementFromPoint` 命中提交/确认按钮，而不是浮层。
- [ ] 没有需要用户确认的未解弹窗/错误。
- [ ] 提交模式允许（preview_only 则停下交付预览）。

## 8. 成功判定与反例

按可靠度：

1. 唯一确认页（如带 `submissionId` 的 friendly/confirmation URL）+ 正文「投递成功/已成功提交」；
2. 个人中心「投递记录/我的申请」出现该岗位与时间、进度；
3. 招聘方邮箱回执（主题、发件人、时间、岗位匹配）；
4. 仅出现 toast/按钮变灰不算强证据；保存草稿不算提交。

反例：
- 只看到岗位详情写「已投递」但可能是历史投递——核对时间/岗位/轮次；
- API 的 `IsDelivered:false` 可能滞后，不可单独否定成功页/记录；
- 浏览器进程退出不代表失败，先查成功页/记录/邮箱；
- 同一站多个相似岗位要核对岗位 ID/名称，别把 A 岗回执算到 B 岗。

## 9. 适配器更新模板（实战笔记）

```markdown
## <site family / domain> — verified YYYY-MM-DD
- Scope: what pages/hosts tested; what was not tested.
- Fingerprint: stable DOM/text signals.
- Login: session / email OTP / QR / SMS; observed quirks.
- Controls: text / select / date / region / multi / upload.
- Submit: prechecks, verification type, success evidence.
- Failed attempts: what didn't work and why.
- Language/version notes: full-width text, UI version if relevant.
- Redaction check: no candidate data, keys, URLs with tokens.
```
