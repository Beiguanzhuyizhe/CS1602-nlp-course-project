# B 任务书：全文获取、解析与目标引用定位

状态：B 已实现并完成真实批处理及离线回归，首批 3 条真人定位核验已记录，附上下文及符号解析限制。实际结果、命令和限制见 [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md)。公共接口见 [INTERFACE_CONTRACT.md](../INTERFACE_CONTRACT.md) §1–3、§5–6。

## 1. 责任与完成标准

你负责把 A 的“谁引用了谁”图谱边，变成可以回到真实文档的正文语境。交付必须包含全文获取、所读版本与 hash、规范文本、目标书目匹配、正文 callout 关联、语境定位、失败状态和扩读工具。

你不负责判断正负评价、方法是否实质采用、作者是否 Fellow，也不负责最终报告措辞。找不到正文不能判成背景引用；解析器识别到书目不等于正文引用已定位。

推荐工作顺序：

1. 用 3 篇公开后续论文做解析 PoC，覆盖不同版式；验证目标书目 → 正文 callout → PDF 实际页。
2. 读 A 全部 60 个候选，建立状态记录。优先处理 `first10_review_queue.jsonl`，争取先给 C 6–10 条真实且可回查语境，覆盖两篇代表作。
3. 扩到全候选，目标为 24–40 篇正文核查可用材料；无法获取的如实留状态与尝试，不凑数量。
4. 实现 expand_context / find_alternate_version，并用真实或明确标记的测试案例证明工具入口能被 D 调用。

开发完成的最低要求：60 个候选无静默丢失；至少形成可用于主案例的真实语境包及人工定位核验记录；对未成功部分保留原因；CLI、验证器、离线回放与回归均能运行。24–40 是推荐目标，若达不到需在进度中写实数和影响，不写“全量已读”。

## 2. 现有输入与本地并行方式

当前可复制到你本机的最小输入：

```text
A/runs/lin_zhouhan_final/raw/handoff.json
A/runs/lin_zhouhan_final/raw/first10_review_queue.jsonl
A/runs/lin_zhouhan_final/raw/dedup_review.jsonl
A/runs/lin_zhouhan_final/raw/coverage.json
INTERFACE_CONTRACT.md
```

handoff 本身已含作者、目标作品、后续作品与边，运行不用等待 A 再抓数据，也不用 OpenAlex key。全文线索可能失效，你需要实现公开版本补找和失败记录。可以先用本地 PDF 开发解析，网络下载不阻塞解析器单测。

你自己的工程建议：src/module_b、tests、configs、fixtures、runs、verification。不要写进 A 的 raw 或 C/D 的目录。测试文档、语境和预期位置放 fixtures，明确 synthetic_fixture 或真实来源。

第一天就向 C/D 交一个满足契约的小型 B 包：可先是合成 fixture，之后替换成真实包；包格式、CLI 和文件名一致。其他人没有你的包时也可按公共契约自造 fixture，因此进度不必互相等。

## 3. 必交接口（最重要）

完整字段、枚举和类型以公共契约 §3 为准。你必须生产：

| 出口 | 内容与不变约束 |
|---|---|
| documents.jsonl | 实际文档的 document_id/work_id/hash/版本/路径/解析器信息；不为下载失败造文档 |
| contexts.jsonl | candidate、target、citing、document 五种引用一致；书目/callout、原文范围、物理页/段落可回查 |
| candidate_status.jsonl | A 的每个 candidate 一条当前状态，未处理/缺全文/解析失败/未定位/链接不明/可用语境分开 |
| acquisition_attempts.jsonl | 每次获取与失败、备用版本、来源、耗时和结果 |
| trace.jsonl / coverage.json | 过程与覆盖，分母清楚 |
| manifest.json / assets | 上游 hash、版本、data_kind、完整资源索引 |

`quote == canonical_text[span_start:span_end]` 必须成立。PDF 页为从 1 开始的物理页，不用印刷页替代。语境 `citation_link_status=verified` 必须确实关联目标书目；方法名匹配但未确定来源只能 ambiguous。多文献并列引用不保证整句每个评价都对应目标，这是 C 需要读上下文的原因，你须保留足够原文。

约定 CLI（待实现）：

```powershell
# 在 B 目录，使用 B 自己的 Python 环境；路径由调用者传入
python -m module_b run --a-handoff ../A/runs/lin_zhouhan_final/raw/handoff.json --config configs/default.json --out runs/b_initial
python -m module_b validate --a-handoff ../A/runs/lin_zhouhan_final/raw/handoff.json --package runs/b_initial
python -m module_b tool --a-handoff ../A/runs/lin_zhouhan_final/raw/handoff.json --package runs/b_initial --request fixtures/expand_request.json --out runs/b_expanded
```

run/tool 支持 --offline。tool 的动作是 expand_context 或 find_alternate_version，输入 DecisionRequest，输出 tool_result.json 和新的**累计完整 B 包**，遵守公共契约 §5。扩读不能覆盖旧 context；D 不负责帮你合并旧文档和新语境。

建议内部函数 `run(a_handoff_path, config_path, out_dir, offline=False)`、`execute_tool(request_path, a_handoff_path, package_path, out_dir, offline=False)`，以实际 CLI 作为必交承诺。

## 4. 开源参考（沿用已有调研）

| 项目 | 推荐度与具体复用 | 别误用的地方 |
|---|---|---|
| [GROBID](https://github.com/kermitt2/grobid)＋[Python client](https://github.com/kermitt2/grobid_client_python) | 5/5，首选；科学正文/书目/callout 结构化、批处理、坐标 | Windows 提前验证 Docker；公共 demo 不作为稳定批处理依赖；识别会错 |
| [GROBID 坐标说明](https://grobid.readthedocs.io/en/latest/Coordinates-in-PDF/) | 5/5，参考引用标记与原文位置的回查/高亮 | 显式启用坐标，检查物理页、缩放和 CropBox；高亮是增强项 |
| [s2orc-doc2json](https://github.com/allenai/s2orc-doc2json) | 4.5/5，借鉴 TEI → bibliography/citation spans/JSON 处理 | 旧脚本写死 GROBID 0.7.3；不要照抄整套旧环境 |
| [article-dataset-builder](https://github.com/kermitt2/article-dataset-builder) | 4.5/5，借鉴 OA 获取、容错、续跑、manifest 和 TEI 串接 | 只取适用模块，不为几十篇论文搭大语料平台 |
| [Docling](https://github.com/docling-project/docling) | 4/5，困难版式/OCR/阅读顺序备选 | 文本导出不自动解决目标 callout 的关联 |
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) | 4/5，页渲染、文本区域与视觉核验 | 非 bibliography 解析器；实际采用前检查对应 AGPL/商业许可 |
| [arXiv API](https://info.arxiv.org/help/api/user-manual.html) | 4/5，正式版获取失败后找公开预印本 | 版本和页码不同；不是后续被引图谱 |
| [Unpaywall](https://unpaywall.org/products/api) | 3.5/5，DOI → OA 位置备选 | 前次动态页面条款未完整验证；需要时再验证，不让它卡住主路径 |

出彩优先级：原文一键回查、扩读新旧语境关联、对多文献并列/跨页的克制处理，优先于加第二个解析器。记录实际安装版本、调用模块和哪些只借鉴；不声称复现未运行的项目。

## 5. B 验收回归测试

在 tests 中提供可重复运行的测试，不依赖在线全文服务器一直可用。真实 PDF 选定后将人工预期位置单独保存；合成解析 fixture 和真实论文核验分开。

| 编号 | 场景 | 必须满足的断言 |
|---|---|---|
| B01 | 读当前 A 包 | 60 个 candidate 的 target/citing 引用均有效，输出状态恰好各一条 |
| B02 | 目标参考文献与 callout | DOI/标题作者匹配正确，正文标记关联该书目；故意错配的标记不能 verified |
| B03 | 数字组引用/作者年份制 | `[3–6]`、`[3,7]` 和作者年份样例均不串到邻近文献，模糊时降级 |
| B04 | 版面/跨页 | 双栏与跨页语境的 quote/span、物理页和阅读顺序经人工预期核对 |
| B05 | 不同版本/重复下载 | 版本 ID/hash 可区分，作品 ID 仍沿 A；同一文件不多次计为独立论文 |
| B06 | 失败分类 | 404/无公开全文/解析异常/书目有但正文标记未定位，分别保留正确状态，不生假 quote |
| B07 | 扩读 | 新 context_id、parent_context_id 和范围正确，旧 context/文件原样保留；D 可消费新累计包 |
| B08 | 换版本 | 已尝试版本不重复循环，失败仍有 ToolResult 和原因；新版本页码不借用旧版本 |
| B09 | 离线与缓存完整性 | --offline 零网络；缓存缺失有明确状态；篡改文件 hash 校验失败 |
| B10 | 交接反例 | 悬空 document/context/candidate ID、越界 offset、页码 0、quote 不匹配均校验失败 |
| B11 | 可搬运 | 将整个 B 包复制到新目录仍能回查，不依赖本机绝对路径 |
| B12 | 幂等/隐私 | 同一 request_id 不导致重复下载/无限扩读；日志无密钥；raw 不被覆盖 |

必须另附首批真实语境的人工定位核验表（谁查、哪篇、哪页、结果与修正）。不能只用 B02 等合成测试证明真实解析质量。

## 6. 交付清单与完工记录

提交代码、依赖锁、配置示例、三种 CLI、严格模型/校验器、真实 B 包、回归日志、人工位置核验、至少一个失败案例。密钥和不可分发的全文按来源规则处理；若某全文不可打包，交付合法来源/manifest，并明确离线回放受限，不能声称完整离线通过。

**完成后必须填写本目录 [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md)，沿用 A 的 7 节结构。** 特别在 §4 写可复制的测试/离线命令，在 §6.1 写实际包路径、CLI、接口版本和 hash，在 §6.2 写 C/D 如何装配，不只写“已完成”。总装人员会据这些位置取你的版本。

新版全文恢复与最新包位置见 [恢复说明](docs/RECOVERY.md) 及 [集成记录](../INTEGRATION_20261210.md)。默认配置启用恢复；旧 PDF-only 输入/输出仍可验证。
