# Issue #5：阶段性结果，等待真人核验

从 main 8d45214 开始；使用用户提供的 phase3_local/phase3，未改写原包、context ID、quote、模型输出或已有人工记录。

- 固定60候选输入通过 D/baseline.py；原B包 module_b validate 通过。原主干20项B回归通过。
- 修复不同request_id的同范围扩读去重及缩读保护。真实DimeRec用不同ID扩读两次，两个累计包均验证通过，语境数84保持不变、复用同一context ID。详见 real_expansion_checks.json。
- 24项回归通过，增加标题层级、拒绝页眉/表格/公式充当章节、DimeRec章节、重复扩读与缩读测试。
- 新增 module_b.evidence_audit 生成增量审计：固定59有效语境、4隔离语境，原26条有分类，现在57条有候选分类、2条unknown。规则与PDF候选可能错误；57/59仅覆盖，不是人工正确率，更不能据此关闭issue。
- 导出逐次TEI引用标记位置、原段落、物理页、邻近章节和PDF整页回查文本。窗口数与引用次数分开。额外识别到的冲突单列；PDF回查文本与canonical offsets不可混用。
- 为41篇论文生成综述核验清单；未给出伪造的TP/FP/FN。人工分类只是给C的先验，不修改用途/情感。

运行（根目录、全新输出目录）：

```powershell
python -m module_b.evidence_audit --bundle <phase3目录> --out B/work/audit01
python -m module_b.review_form --audit B/work/audit01 --package <phase3目录>/b
python -m module_b.score_evidence_audit --audit B/work/audit01 --review <真人核验JSON> --out B/work/audit01/metrics.json
python -m unittest discover -s B/tests -v
```

本次完整本地产物：原工作区 B/work/evidence_audit08。含 sections.json、review30.json、genre_review.json、occurrences.json、isolated_occurrences.json、pair_occurrence_counts.json、pair_windows.json 和 human_review.html。这些完整原文与个人核验文件不入Git。

剩余：真人固定抽检30条，位置/归属至少28条正确，章节至少27条正确；逐篇核对41篇综述属性并计算TP/FP/FN。还需核对DimeRec物理5/6页、公式16/17、表格行列回看；已导出DimeRec两页及公式编号候选邻文，并复用已有表格行列解析辅助；仍需真人确认，不能声称公式/表格验收已完成。固定样本章节错误需修正规则，再用新目录重跑，保留旧记录。
