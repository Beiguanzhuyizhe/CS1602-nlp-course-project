# A 模块交付索引

当前主干交给 B 的是[两篇代表作及 60 条候选](A/runs/lin_zhouhan_sources_20261210/handoff.json)。在仓库根目录执行 `python D/baseline.py` 即可核对版本。52 篇有全文地址线索，下载、解析和正文核验在后续环节统计。

| 需要做的事 | 入口 |
|---|---|
| 安装、验证、重跑 A | [A 运行说明](A/README.md) |
| 查看数字和未验收事项 | [A 实现状态](A/IMPLEMENTATION_STATUS.md) |
| 对接字段、区分新旧输入 | [交接约定](A/docs/HANDOFF.md) |
| 理解 38 → 49 → 52 的变化 | [来源补全](A/docs/FULLTEXT_ENRICHMENT.md) |
| 查最初的 477 条扫描记录 | [原始发现报告](A/runs/lin_zhouhan_final/raw/discovery_report.html) |
| 重放完整调查 | [D 运行说明](D/README.md) |

原始 `lin_zhouhan_final/raw/handoff.json` 只用于回放发现和重建补全。组内完整离线包、密钥和盲标材料另行按权限管理。
