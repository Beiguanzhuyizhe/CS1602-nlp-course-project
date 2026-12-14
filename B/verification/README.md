# B 验证资料的适用范围

本目录保留早期批次的核验脚本、日志、人工抽查与对照结果。它们绑定各自的输入和本地运行目录。`check_delivery.py` 等脚本可能重写历史输出，`expand_request.json` 的语境 ID 也来自当时的包。新克隆请按 [B 运行说明](../README.md)测试，第三阶段结果见[实现状态](../IMPLEMENTATION_STATUS.md)。

[原始批次](real_run_summary.json) · [补全来源](enrichment_20261210.json) · [失败恢复](recovery_20261210.json) · [页面视觉检查](visual_review.md) · [人工记录](../reviewed/review_changes.jsonl)

## Verification boundary

Synthetic TEI tests exercise exact offsets, grouped citations, author-year markers,
cross-page coordinates, expansion, cache replay, tampering and portable snapshots.
They do not establish real PDF reading order or human verification.

Real-run review records must distinguish agent inspection from human review.
Never fill a human reviewer name or confirmation without their actual review.
