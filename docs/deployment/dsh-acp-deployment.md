# DSH ACP 执行器部署

## 概述

ResearchForge 通过 DSH（DeepSeek Harness）的 ACP（Agent Communication Protocol）执行器调用真实模型。本文档说明如何在部署环境中安装和配置 DSH ACP。

## 安装

```bash
npm install -g @deepseek-ai/dsh-acp@0.0.1-rc.1
```

安装后 `dsh` 命令全局可用。该包自带 `acp` profile（`dsh --profile acp`），无需额外配置 profile 文件。

## 启动方式

```bash
dsh --profile acp
```

该 profile 启动一个 ACP 兼容的 Agent 进程，ResearchForge 的 Python 侧通过 [runtime/thesis/acp_adapter.py](../../runtime/thesis/acp_adapter.py) 的 `_aconnect` 建立 JSON-RPC over stdio 连接。

## Windows 注意事项

Windows 上 npm 安装的 `dsh` 是一个 `.cmd` shim，Python `subprocess` 无法直接调用 `.cmd` 文件。适配器已内置处理：

```python
# runtime/thesis/acp_adapter.py 中的 _aconnect
subprocess.Popen(
    ["cmd", "/c", "dsh", "--profile", "acp"],
    ...
)
```

如果部署在非 Windows 平台，直接 `["dsh", "--profile", "acp"]` 即可。

## DSH_HOME 隔离建议

生产环境建议为 ACP 执行器设置独立的 `DSH_HOME`，与桌面版 profile 分开：

```bash
# Linux/macOS
export DSH_HOME=/var/lib/researchforge/dsh-acp
dsh --profile acp

# Windows PowerShell
$env:DSH_HOME = "C:\ResearchForge\dsh-acp"
dsh --profile acp
```

隔离的好处：
- 桌面版和 ACP 执行器使用不同的凭据和 profile，互不干扰
- ACP 执行器的日志和状态可独立清理

## 验证

部署后运行集成测试验证真实握手：

```bash
.venv\Scripts\python.exe -m pytest tests/integration/test_dsh_acp_real.py -v
```

该测试在隔离的 `DSH_HOME` 中启动真实 `dsh --profile acp` 进程，完成 ACP 握手和 session 创建，验证端到端连通性。

## 环境变量

| 变量 | 说明 |
|---|---|
| `DSH_HOME` | DSH 配置目录（可选，默认 `~/.dsh`） |
| `DEEPSEEK_API_KEY` | DSH 调用模型所需的 API Key（必须由部署方提供） |

## 故障排查

| 现象 | 排查 |
|---|---|
| `WinError 2` | Windows 上未通过 `cmd /c dsh` 包装，或 `dsh` 未安装到 PATH |
| ACP 握手超时 | 检查 `DSH_HOME` 权限，确认 `dsh --profile acp` 能独立启动 |
| 模型调用失败 | 确认 `DEEPSEEK_API_KEY` 已设置且额度充足 |
