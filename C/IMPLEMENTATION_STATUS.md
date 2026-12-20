# C · 实现与验收状态

基线 [phase3-20261214](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/tree/phase3-20261214)。B、C、D 已完成固定样本联调与本机离线回放。独立双人标注和裁决尚未完成。

## 1. 已完成

`inquiry.assess` 先隔离引用归属冲突，再执行语义判断、逐字短引定位、贡献匹配、补证和复核。`scholar` 查作者署名和名录，`corroborate` 单列辅助来源。早期 `module_c` 命令仍支持合成样例、录制回放和工具恢复。[两种入口的区别](README.md)

## 2. 固定公开调查包

| 统计对象 | 结果 |
|---|---|
| 输入 | 60 条候选，41 篇定位，选取 63 处引用。2 处公式、2 处错指被隔离 |
| 59 条有效语境的用途 | 背景 41、结果比较 12、方法采用 3、方法扩展 1、其他 2、资源复用 0 |
| 59 条有效语境的情感 | 中性 56、正面 2、负面 1 |
| 影响 | 7 条系统确认、51 条未观察到、1 条未知。去重后有 7 对正向影响线索，待人工专审 |
| 身份 | 原 8 个请求已处理，61 条作者记录中自动确认 1 人，另有辅助核实 1 人。未检索到头衔不代表没有头衔 |
| 实际回查 | 2 处启动检索，共 4 轮、8 次文档检索。58 条以 `resolved` 停止，1 条因重复查询停止 |

`summary.json` 的 `valid_sentiment` 和 `valid_impact` 排除隔离项。旧字段含 4 条隔离项，影响未知因此显示 5 条。语境数、独立论文对和作者人数不能混作同一个分母。

## 3. 真实证据如何改变判断

DimeRec 的第 5 页列举备选方法，第 6 页涉及实际组件。原调查第 6 页回查一轮后重复提问，影响保留未知。后续独立原页复核提示组件采用，未回填原实验。Trigger-Guided LoRA 检索三轮，找到了使用相似度的陈述，未证明该指标源于目标论文。保留背景判断。

## 4. 测试与复现

[README](README.md)列出命令。主干 `C/tests` 31 项、`C/review` 5 项通过。按 [D 复现说明](../D/README.md)校对 63 条语境判断与短引。旧 [ReFSQL 小样](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/blob/phase3-20261214/C/IMPLEMENTATION_STATUS.md)和 [48 条规则版记录](../INTEGRATION_20261210.md)用于追溯接口演变。

旧 24 条边界样本中有 20 条可比，完整配置情感一致 16/20。另一次首判重复实验中，59 条里 57 条三次情感相同，旧 20 条单次与投票均一致 15 条。它们只反映开发集表现与模型稳定性。

## 5. 使用的组件

C 的独立命令依赖 Python 标准库。真实调查还使用 B 的 BM25 关键词检索、NumPy、PyMuPDF 和 D 的模型与网络服务。作者核验尝试 ACL、AAAI、ACM、IEEE 和 CCF 等来源。目录可用性和年度覆盖不一，核对来源时间与论文发表时间后再表述。

[C-02 同篇关联](docs/occurrences.md)已对 11 组 29 处完成两组同版本模型实测，逐段组 37 次、摘要组 34 次，合计 219605 token。两组各 29 处均有可定位短引，影响未知由 1 处变为 2 处。逐段组 5 处、摘要组 1 处检索回退 BM25，保留模型判断。未启用正式汇总。

## 6. 交接与人工复核

D 读取 `evidence_review_final.json`、`cases/` 与作者核验记录生成报告。按[复核说明](review/README.md)查看真实证据。[#10](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues/10) 由 A 牵头，C 维护判定口径，与 A 专审 7 条公开结论，并与 D 独立盲标分配到的半数新样本。授权补充的 11 条只在本地复核。

## 7. 未完成与验收目标

- [#6 贡献归属](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues/6) 需提升重要争议的双向复核，确保所有重要结论可回原文。独立集目标为情感准确率 ≥80%、用途 Macro-F1 ≥0.70、正向影响精确率 ≥85%，同时报告召回率、未知率和分母。目前没有独立准确率。
- [#7 同篇多次引用](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues/7) 已记录逐组差异与成本。完整混合检索需补齐缺失向量。DimeRec 组件来源和 LEVER 未来工作仍需复核，汇总口径待讨论。
