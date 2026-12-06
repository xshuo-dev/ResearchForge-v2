# RC16 架构设计（ARCHITECTURE）

## 阶段目标
RC16 数据分析与实验引擎：真实数据导入、Python 隔离执行、统计分析、图表生成、代码与结果复现。

## 模块
- `runtime/thesis/data_analysis.py`：DataAnalysisService（导入、执行、统计助手、复现）。
- `runtime/thesis/analysis_runner.py`：独立隔离执行脚本（python -I，cwd=run 目录）。
- `runtime/sidecar/store.py`：v28 三表（analysis_datasets / analysis_runs / analysis_artifacts）+ CRUD。
- `runtime/sidecar/server.py`：RC16 HTTP 路由。

## 隔离执行模型
1. 用户代码写入 run 目录 `code.py`，数据集路径写入 `meta.json`。
2. 父进程以 `sys.executable -I analysis_runner.py` 启动子进程，cwd=run 目录，带超时。
3. runner 用 pandas 载入真实数据为 `df`，exec 用户代码，收集 `result` 变量。
4. runner 扫描 run 目录产物，计算 sha256/size，写 `manifest.json`。
5. 子进程环境剥离 KEY/TOKEN/SECRET/PASSWORD/CREDENTIAL 等凭据变量。

## 统计助手（均走真实隔离执行）
- descriptive_statistics：pandas describe。
- correlation：pearson + spearman。
- t_test_independent：scipy Welch t 检验。
- plot_histogram：matplotlib Agg 直方图 → chart artifact。

## 复现
reproducibility_key = sha256(RUNNER_VERSION | dataset.sha256 | code)；rerun 生成新 run，key 一致。

## 约束
- 无法解析的数据拒绝入库，不伪造行列。
- 超时/报错记录为 timeout/error，绝不记成功。
- 产物 sha256 真实计算。
