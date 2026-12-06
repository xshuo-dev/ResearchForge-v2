# RC16 API 契约（API_CONTRACT）

## HTTP 路由（/v1 前缀）
| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | /projects/{id}/analysis/datasets | 列出数据集 |
| POST | /projects/{id}/analysis/datasets | 导入数据集（body: {filename, kind?, data(base64), created_by?}） |
| POST | /projects/{id}/analysis/run | 运行分析（body: {dataset_id, code, timeout?, created_by?}） |
| POST | /projects/{id}/analysis/stats | 统计助手（body: {stats_kind: descriptive/correlation/ttest/histogram, ...}） |
| GET | /projects/{id}/analysis/runs?dataset_id= | 列出运行 |
| GET | /projects/{id}/analysis/artifacts?run_id= | 列出产物 |

## 服务层
- import_dataset / get_dataset / list_datasets
- run_analysis / get_run / list_runs / list_artifacts / rerun
- descriptive_statistics / correlation / t_test_independent / plot_histogram

## 数据模型
- analysis_datasets: dataset_id/name/kind/path/sha256/rows_count/columns
- analysis_runs: run_id/dataset_id/code/code_sha256/status/result/stdout/stderr/elapsed_ms/reproducibility_key/runner_version
- analysis_artifacts: artifact_id/run_id/kind/path/sha256/size_bytes

## 错误
- DataAnalysisError（空数据/不支持类型/解析失败/空代码/文件缺失）
