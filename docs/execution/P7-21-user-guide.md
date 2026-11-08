# ResearchForge 使用手册（P7-21）

面向：第一次拿到安装包的研究者。全文以本机真实界面为准，截图见 `evidence/screenshots/`。

## 1. 安装

1. 运行 `ResearchForgeSetup.exe`。它会装到 `%LOCALAPPDATA%\ResearchForge`，并把
   `uninstall.cmd` 与 `install-manifest.json` 一起放进安装目录。
2. 安装目录里同时有 `ResearchForgeSetup.exe`，`--uninstall` 就是卸载入口；
   `uninstall.cmd` 只是把这条命令写好给你用。
3. 本机账户若不允许写注册表（受限账户/受管机器），安装器会在日志里写
   `registry entry was refused: ...`，其余功能正常；此时卸载用 `uninstall.cmd`。

## 2. 四个工作区

界面右上角有四个入口，互不重叠：

| 入口 | 用途 | 会不会调用模型 |
| --- | --- | --- |
| 本地执行 | 跑一条命令或一个 Agent 回合，看事件流 | 命令模式不调用；Agent 模式调用并消耗 Token |
| 深度科研 | 启动 LangGraph 六阶段研究流水线，人工审核后写报告 | 调用（可用 `RF_RESEARCH_LITERATURE=off` 关闭文献检索） |
| 论文工作室 | 章节、文献、证据、校对、导出 Word | 不调用（引用核验走 Crossref） |
| 扩展中心 | 安装/启用/停用 Skills、MCP、插件 | 不调用 |

## 3. 第一条命令（不需要 API Key）

1. 点「本地执行」→「新建项目」，写一个名字。
2. 命令框输入 `python -c "print(6 * 7)"`，审批选「执行前审批」。
3. 「启动本地任务」→ 右侧出现 `approval.requested` → 点「批准」→ 看到 `task.completed`。
4. 事件面板里每条事件都有 `call_` 前缀的 id，可点开看原始参数。

**注意**：命令必须是白名单程序（`python`/`python3`/`py`），不接受 shell 管道与重定向，
这是有意为之——`&&`、`|`、`>` 都会被拒绝并给出理由。

## 4. 一次 Agent 回合（需要 DeepSeek API Key）

1. 在启动应用的那个终端里设置 `DEEPSEEK_API_KEY`（应用只从环境变量读，不写配置文件）。
2. 执行方式选「Agent 任务」，写下任务；审批模式建议保持「执行前审批」。
3. 事件里的 `token.usage` 显示 prompt/completion/reasoning；**成本显示「未知」是正常的**，
   因为价格表里没有该模型的映射时不显示 0。

## 5. 深度科研流水线

1. 在项目目录放一个 `dataset.csv`（需要 `group` 与一个数值列）。
2. 打开「深度科研」，把「数据集（项目内相对路径）」填成 `dataset.csv`。
3. 「开始运行」→ 到 `review` 阶段会停住，界面显示问题与真实指标。
4. 点「批准」→ 写出 `metrics-*.json`、`result-*.png`、`report-*.md` 到项目 `research/` 目录。
5. 报告里的每个数字都能在「报告数字核验」里对上；对不上的会标 `mismatch`。

## 6. 论文工作室

1. 「论文工作室」→「新建工作区」，选本科或硕士。
2. 章节正文写在编辑器里，保存后服务端扫描图注与引用。
3. 「文献」页可以检索 Crossref；「证据」页登记无来源断言；「校对」页列出问题
   （例如「图 9 尚未绘制」）；「导出」页生成真实 `.docx`，并显示 sha256。

## 7. 扩展

「扩展中心」安装的是**已签名目录**里的扩展。安装 ≠ 授权 ≠ 启用：
装上只是文件到位，首次启用会单独要授权，第三方脚本类扩展在隔离级别不足时会被拒绝
（见发布说明第 4 节）。

## 8. 卸载

1. 运行安装目录里的 `uninstall.cmd`（或 `ResearchForgeSetup.exe --uninstall --silent`）。
2. 它只删自己的程序目录与快捷方式，**不动**你的项目目录与工作文件。
3. 数据库在 `%LOCALAPPDATA%\ResearchForge\state`，卸载不会删除；需要的话手动删。

## 9. 出问题怎么反馈

- 先看 `%LOCALAPPDATA%\ResearchForge\state\sidecar.log`（宿主控制台日志）。
- 界面里每条失败事件都带错误类型与消息，截图 + 该事件 id 是最有用的反馈。
- 不要把 API Key 贴进反馈；日志已被脱敏，但你贴的截图不一定。
