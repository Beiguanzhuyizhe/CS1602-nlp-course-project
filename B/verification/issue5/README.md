# Issue #5  引用位置、章节与综述核查

最新重跑见 summary.json。固定包 41/41 篇定位，59 条有效语境中 58 条有章节分类，4 条冲突另计。早期 57 条仅作过程记录。

## 初次运行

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

## 全文结构修复后的增量交付（B-01保持暂停）

新增 section_structure、genre_evidence、layout_evidence。推断模块不读取人工标注、context ID答案表或作品ID答案表。使用全文标题树、罗马编号、唯一引用短语和原始XML祖先节；区分表格模型编号与结构标题，以及综述中介绍的方法与原创方法章节。

- 固定59条恢复58条分类、1条unknown。对原30条已观察标注，一致数从14提高到25；原始成绩和两份原始标注均保留。此为开发后同样本一致性，不是独立测试准确率。
- 位置与归属人工30/30；规则定位覆盖41/41个解析成功候选。二者口径分别报告。
- 导出59次去重结构化引用，逐一校验marker及原句的canonical切片；4条固定冲突语境单列。DimeRec公式16/17未进入有效引用次数。
- 134页邻页回查、44个表格候选网格（含表头/原始空列）、DimeRec物理5/6页与16/17公式编号邻文已生成。表格数字和公式候选本身不自动归给目标论文。
- 41篇均整理标题、摘要/首页与组织结构证据，当前37篇研究论文候选、4篇综述候选；其中《Analysis of Text-to-SQL Benchmarks》兼有原创分析，不能只当纯综述。以非盲agent文献核查作对照，旧标题规则TP2/FP0/FN2、新规则TP4/FP0/FN0，分母41。该对照不是独立人工金标精确率，正式genre验收仍待参考集确认。
- 35项回归通过。表格回归验证表头与数值列对应，保留检测器输出的空列，不压缩到错误列。

本地增量交付目录：原工作区 B/work/b02_delivery_v2。manifest为 B_metadata_overlay，按同hash的phase3原包context_id左连接；原始quote、ID、页码范围和C用途/情感输出不改。它是附加元数据包，不可冒充完整B全文包。个人标注、全文、页面回查大文件均未提交Git。

剩余5条章节分歧已附原PDF标题和定位到本地 B/work/b02_adjudication_v2/human_review_highlighted.html，需按物理章节口径裁决。例如METHOD、METHODOLOGY、EXPERIMENT下的引用，不能只因为描述了既有方法就自动把章节改为background。未擅自覆盖用户标注，issue仍不能宣称达到27/30。

完整可复现命令沿用上述 audit/review/score CLI，新版本输出包含 location_coverage.json、page_layout_backlinks.json、dimerec_pages_5_6.json、isolated_baseline_contexts.json。输出目录必须全新。独立真人综述金标缺失时TP/FP/FN正式项保持null，不伪造“零漏判”。


### 可复现增量包导出

```powershell
python -m module_b.export_metadata --audit <audit目录> --package <phase3目录>/b --out <全新元数据包目录>
```

会核验上游完整B包、原文不变、逐次引用与原句offset后，导出manifest和context_metadata.jsonl。已在本机 B/work/b02_metadata_package01 跑通。不得把此侧包当作完整全文包；C/D需持有同一hash的phase3/b并按context_id连接。输出仅是章节、类型和位置提示，不能覆盖C的用途或评价结论。


## 固定30条人工裁决完成

收到5条明确的人工修订后，保持原始标注及历史分数不变，单独合并并重算：章节30/30，位置与引用归属30/30。此前原始14/30、修正规则后对原标注25/30均保留。这是同一固定样本的裁决后成绩，不是独立盲测准确率。

最新本地元数据快照为原工作区 B/work/b02_metadata_package02；此前 package01 保留。新快照仅把已核对的30条section_kind标为human_confirmed，不将剩余29条或41篇genre自动标成人工确认。不含私人原始核验JSON；匿名抽检摘要见 adjudication_summary.json。该快照整体仍为partial，独立综述参考集尚未确认。


## 综述主体目的核查完成，提交团队审核

41篇已整理标题、作者摘要/首页及正文组织依据。最终按主体目的区分：3篇综述、38篇研究论文。《Analysis of Text-to-SQL Benchmarks》虽然包含structured survey，但摘要的主体贡献是提出数据集分析方法并实施原创分析，标记为research并保留secondary_survey_component，不将一段综述升级为整篇综述。

逐篇紧凑依据见 primary_genre_reference.json；参考由agent进行非盲文献核查，不冒充独立人工金标。对该参考，旧标题规则TP2/FP0/FN1、上一版“任意综述成分”规则TP3/FP1/FN0、主体目的规则TP3/FP0/FN0，分母均为41。只报告此参考范围内的一致性，不把100%称为独立泛化准确率。普通研究论文依据作者原始贡献声明及组织结构核查，不强迫用情感或用途标签解释类型。

新增混合文章回归后，36项测试通过。最新本地增量包 B/work/b02_metadata_package03；原包和私人人工标注不变，章节裁决后30/30、位置归属30/30保持。所有字段仍为供C参考的先验，不覆盖C的用途和评价判断。

当前状态：ready_for_team_review。已具备代码、运行命令、前后指标、失败历史、逐篇参考和材料回查，可提交草稿PR由组长审核；不是自动关闭Issue。独立人工genre金标未建立这一事实保留，但Issue没有要求用户必须重标全部41篇，不再将其作为额外强加的交付门槛。
