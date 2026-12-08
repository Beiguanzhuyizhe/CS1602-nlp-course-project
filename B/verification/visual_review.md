# 真实 PDF 初步视觉抽查（非真人验收）

2026-12-08，检查者 Codex agent。使用 PyMuPDF 栅格化并查看整页；记录见 selected_review.json，PNG 见 previews/。未填 human_confirmed。

| 样本 | 物理页 | 观察 | 真人状态 |
|---|---:|---|---|
| selected_review[0] | 4 | Scientific Reports 单栏 attention 段落可见，规范原文起始内容相符 | pending |
| selected_review[1] | 5 | DimeRec 图文公式混合页，user interests 段落和组引用可见；公式字符需谨慎 | pending |
| selected_review[2] | 28 | BIRD 附录 B.13 段落及 RATSQL、RESDSQL 等组引用可见 | pending |

尚待真人核对：引用编号至书目映射、双栏/跨页阅读顺序和完整原文准确度。此记录不替代任务书中的人工定位核验。

## 真人核验补充

2026-12-08，刘怡博在聊天确认三个样本的页码与参考文献对应正确。样本0通过；样本1接受额外上下文；样本2接受并指出上标显示差异。结构化记录见 ../reviewed/review_changes.jsonl。上表 pending 是此前 agent 抽查时的历史状态，以真人核验记录为当前状态。其余语境及未覆盖版式仍不能声称已逐条人工核验。
