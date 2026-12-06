# RC12–RC20 Known Issues

| 编号 | 问题 | 影响 | 状态 |
| --- | --- | --- | --- |
| K1 | 无 DeepSeek 凭据 | 真实模型写作/审稿无法验证 | NOT VERIFIED |
| K2 | Crossref/OpenAlex 网络受限 | 外部文献真实核验无法验证 | NOT VERIFIED |
| K3 | Web `Models.tsx` 类型错误 | `npm run typecheck` 不通过 | 既有问题，未修复 |
| K4 | 前端质量门禁/协作/闭环面板缺失 | 只能通过 API 使用 | NOT VERIFIED |
| K5 | OCR 能力有限 | 扫描 PDF 仅检测，未完整 OCR | PARTIAL |
| K6 | 全量集成偶发临时目录竞态 | 首次运行可能 2 项失败，复跑通过 | 已知 flaky |
| K7 | 后台 DAG 线程清理警告 | 输出 `unable to open database file` 警告 | 不影响结果 |

