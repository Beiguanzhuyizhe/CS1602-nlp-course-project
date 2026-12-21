# B · 实现与验收状态

固定清单空缓存复测为 40/60，回执重放同一成功集合。固定结构包 41/41 定位、58/59 可识别章节、4 条隔离。综述主目的与非盲资料核对 3/3，见 verification/issue5。


基线 [phase3-20261214](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/tree/phase3-20261214)。[运行命令](README.md) · [完整调查统计](../D/IMPLEMENTATION_STATUS.md)

## 2026-12-21 有限状态补查解析接口

`module_b.alternates.inspect_version` 为 A 的补查控制器解析单次 PDF/HTML 响应，不自行发请求。缺少网页题名或 DOI 时保留已声明附件；明确身份冲突和登录挑战页不跟随附件。PDF 仍经 `check_pdf` 校验题名、作者、DOI 和文本完整性。D 正式调用点已接线，旧 `investigate` 接口继续保留。新增 5 项附件与身份回归，B 当前共 25 项通过，整链预算和实验见 D 状态文档。

## 1. 已完成

`module_b` 已提供 `run`、`validate`、`tool`、`reextract`。支持 PDF 与 GROBID 结构化解析、部分 HTML 和 PMC XML 正文、替代版本、引用组诊断、原文范围、整包验证与累计扩读。D 还调用 B 的页面定位、附件和混合检索能力。

## 2. 真实运行数字

| 运行范围 | 取得并解析的独立论文 | 定位到引用的候选 | 语境 |
|---|---:|---:|---|
| [12 月 8 日初版](verification/real_run_summary.json) | 30 | 27 | 41 |
| [12 月 10 日补地址](verification/enrichment_20261210.json) | 36 | 33 | 48 |
| [12 月 10 日恢复流程](verification/recovery_20261210.json) | 40 | 37 | 54 |
| 第三阶段固定调查包 | 41 | 41 | 选取 63 条，隔离 4 条后有效 59 条 |
| 固定候选公开冷启动 | 40 | 未测 | 未测 |

原包 `b/raw/coverage.json` 有 60 条状态，41 条 `context_ready`、19 条 `fulltext_missing`。42 份文档版本（40 PDF、2 XML）对应 41 篇论文。原始 83 条记录包括 61 条段落与 22 条章节窗口。`active.json` 选出的 63 条才是该轮判读输入。另有 10 篇授权补充，11 段单列在本地。

## 3. 证据与失败案例

PMC XML 在早期同缓存对照中补回 2 篇。冷启动中修正姓氏与单位编号相连的问题后恢复 LiSA 和 ReFSQL，另有公开附件补查。公式编号及错指论文各 2 处被隔离。DimeRec 第 5 页和第 6 页需独立定位，避免将列举和实际采用混成一段。

## 4. 测试与复现

主干 `B/tests` 共 20 项通过。按 [README](README.md) 在新目录验证原包、重抽并验证新包、离线扩读并验证累计包。重抽得到 61 个段落，仍为 41 篇定位、19 篇缺失。早期 [3 条人工核验](reviewed/review_changes.jsonl)只覆盖对应版本，其中有多留一段和上标失真的记录。更多历史材料见[验证说明](verification/README.md)。

## 5. 依赖

GROBID 负责 PDF 结构化提取，PyMuPDF 用于页内定位，lxml 处理结构化文本，requests 获取来源，NumPy 用于检索。详见[依赖锁](requirements.lock.txt)与[默认配置](configs/default.json)。正文证据保持原文，语义由 C 判断。

## 6. 交接

推荐使用 `D/runs/phase3/b` 和[补全后的 A 输入](../A/runs/lin_zhouhan_sources_20261210/handoff.json)。D 在选取语境时还需同一批的 `active.json`。Git 只提供代码、固定元数据和紧凑核验记录。持有已生成的包即可验证和扩读，缺下载缓存时不能重跑 `run --offline` 来替代调查回放。

## 7. 未完成与验收目标

- [#4 公开获取](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues/4) 要求两次空缓存均达到 43/60，争取 46。当前参考值 40/60。新增逐篇核对身份，失败逐篇解释原因、尝试路径与停止条件。图书馆下载单列。
- [#5 证据定位](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues/5) 要求解析成功后定位率至少 90%，人工抽检位置与归属至少 28/30 正确。章节当前 26/59 有分类，目标至少 51/59，抽检正确至少 27/30。4 条综述提示按语境计，41 篇的综述真值仍待逐篇核实。
- 已知边界：对已有章节扩读的段落换新请求 ID 重做相同扩读，工具可能返回成功，累计包却报 `duplicate context`。请复用已有结果并验证整包。本次更新只调整示例，尚未修复工具去重逻辑。
- 同篇引用位置、跨页表格、公式邻文和未知章节仍需检查。引用次数与章节只提示调查优先级。具体任务、抽样和例外按 Issue 验收。[早期任务书](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/blob/phase3-20261214/B/README.md)保留作历史依据。
