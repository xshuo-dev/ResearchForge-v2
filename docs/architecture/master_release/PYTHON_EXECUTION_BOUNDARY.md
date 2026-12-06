# RC21-F2 — Python 分析执行安全边界

日期：2026-12-01
适用版本：v1.0.0
结论：**采用方案 A（可信执行模式）**；**不是 OS 级沙箱**，不得在任何界面或材料中如此描述

---

## 1. 威胁模型

| # | 威胁 | 当前缓解 | 残余风险 |
|---|---|---|---|
| T1 | 读取任意文件 | 无 | 可读取运行用户可读的任何文件 |
| T2 | 写入/篡改任意文件 | 无 | 可写运行用户可写的任何路径 |
| T3 | 网络外联与数据外泄 | 无 | 出站连接不受限 |
| T4 | 创建子进程 | 无 | 可派生进程；无进程树配额 |
| T5 | 环境变量泄露凭据 | `_child_env()` 剥离含 KEY/TOKEN/SECRET/PASSWORD/CREDENTIAL 的变量 | 磁盘上的明文凭据仍可读 |
| T6 | CPU 无限消耗 | 调用方超时 + 进程终止 | 无 CPU 配额；fork 炸弹不受控 |
| T7 | 内存耗尽 | 无 | 可耗尽主机内存 |
| T8 | 无限循环 | 超时终止 | 超时前仍占用资源 |
| T9 | 进程逃逸 | 以当前用户身份运行 | 同用户权限，无提权 |
| T10 | 临时文件残留 | 每次运行独立目录，产物入清单 | 运行目录不自动清理 |
| T11 | 跨项目数据访问 | 运行目录隔离（cwd） | 仅逻辑隔离，可越界读取其他项目 |

## 2. 当前实现（真实代码路径）

`runtime/thesis/data_analysis.py::DataAnalysisService.run_analysis`：

```
sys.executable -I <analysis_runner.py>
  cwd     = <project>/analysis/<run_id>
  env     = os.environ 去掉 KEY/TOKEN/SECRET/PASSWORD/CREDENTIAL
  timeout = 调用方指定（默认 30s，统计辅助函数 60–120s）
```

`-I` 同时忽略 `PYTHONPATH` 与 user site-packages。超时或非零退出记录为
`timeout`/`error`，绝不记为成功。

API 返回的 run 记录新增两个诚实字段（本轮改动）：

```json
{ "isolation": "process", "sandboxed": false }
```

`run_analysis` / `get_run` / `list_runs` 三个入口一致返回，防止任一界面误称“沙箱”。

## 3. 实测证据

`tests/integration/test_rc21_python_execution_boundary.py` — **6 passed**（本轮复跑 11.72s）：

| 测试 | 实测结果 |
|---|---|
| 子进程环境不含 `RF_TEST_API_KEY` | 通过（输出 CLEAN） |
| `PYTHONPATH` 模块不可导入 | 通过（BLOCKED） |
| `sleep(10)` + 1s 超时 | 状态 `timeout`，stderr 含 timed out |
| 向运行目录之外写文件 | **成功**（无文件系统隔离） |
| 外联 `api.crossref.org:443` | **成功**（无网络隔离） |
| run 记录声明 `isolation=process` / `sandboxed=false` | 通过 |

后两项是**记录下来的发现**，不是“安全属性通过”。

## 4. 方案比较

### 方案 A：可信执行模式（v1.0.0 采用）

- 明确定位：面向用户自己的分析代码，**不是**不可信代码执行环境；
- 已有：超时、独立工作目录、环境变量剥离、`-I` 隔离、产物哈希；
- 要求：界面与文档显著提示“分析代码以当前用户权限运行”；
- 不承诺：文件系统、网络、内存、进程树隔离。

### 方案 B：OS 级隔离（未采用）

| 方案 | 能力 | 成本/风险 |
|---|---|---|
| Windows AppContainer + Job Object | 文件/网络/内存/CPU 限制 | 需要 restricted token、能力 SID 配置；与 pandas/matplotlib 的临时目录、字体加载冲突需逐一验证 |
| WSL2 容器 | 接近完整隔离 | 引入 WSL 依赖、镜像分发、路径映射；安装包体积与兼容性显著变化 |
| 独立 VM | 最强隔离 | 运维成本高，不适合桌面单机产品 |

本轮未安装任何系统级组件，也未以设计文档冒充隔离验证。

## 5. 产品限制（必须对外一致）

1. 数据分析执行**不是**沙箱；不得在 UI、帮助、营销材料中使用 “sandbox/sandboxed” 描述。
2. 仅应运行用户信任的分析代码；导入他人代码前需人工审查。
3. 多租户托管部署前，必须补充 OS 级隔离或独立执行节点。

## 6. 后续工作（不阻塞 v1.0.0）

- 在数据分析页面展示上述限制（文案层，不改执行语义）；
- 评估 Job Object 内存上限的最小实现与回归；
- 托管场景单独设计执行隔离，不与桌面版混用同一承诺。
