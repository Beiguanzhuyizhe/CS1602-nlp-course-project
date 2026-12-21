# A/B/C/D 接口与兼容约定

## 第四阶段运行约定

- `D/oneclick.py name` 默认启用原页核查与证据策略 v7，固定历史回放沿用原参数。`selection.json` 记录选样来源与策略。A 的 `candidate_strategy=influence` 以署名线索优先排列，正式身份以 `people.json` 为准。B 的补充来源与正文校验接入 A 有限补查，D 在 `recovery/` 记录转移和停止原因。
- `summary.json` 中 `raw_contexts` 为去重前记录，`contexts` 包含冲突隔离，`valid` 排除隔离。展示有效语境使用 `valid_impact` 与 `valid_sentiment`。`independent_pairs` 为确认影响的论文对数。一篇中的多处引用分开判，组级评价保留范围，组件采用需具体证据，方法与资源独立取证。
- `verified_citing_authors` 和 `verified_citing_works` 分别按人、论文统计。`awarded_before_publication` 单列发表前已获荣誉人数。`replay-run` 以完整原运行重算，`comparison.json` 保存核对结果。

## 第三阶段固定包接线

[总装入口](D/investigate.py)在同一 Python 环境直接调用 A/B/C。下表说明第三阶段运行时使用的文件与校验边界。原 v1 数据结构仍供独立 CLI 和旧快照使用，后文中旧版 C 判断包与 D 设计字段不作为第三阶段输出清单。

| 边界 | 输入与输出 | 校验 |
|---|---|---|
| A → B | [固定 handoff](A/runs/lin_zhouhan_sources_20261210/handoff.json) 含作者、代表作、引用论文和候选边 | [A 模型](A/src/discovery/models.py)检查结构，`D/baseline.py` 检查固定输入哈希 |
| B → D | `manifest.json`、`assets/`、`raw/` 与 `effective_config.json` | [B 验证器](B/src/module_b/validation.py)检查文件与关联。[D/entry.py](D/entry.py)重新发现时另比对三元组 `candidate_id / target_work_id / citing_work_id` |
| D → C | 固定回放以 `active.json` 选语境，传入代表作档案、语境、元数据与服务回调 | [inquiry.assess](C/src/module_c/inquiry.py)独立判断每处，冲突显式隔离，保留停止原因和短引 |
| C → D | `cases/`、`evidence_review_final.json`、`people.json`、可选 `supplemental_identities.json` | 以 `context_ids` 回查 B。情感、用途、影响与充分性分列，身份区分自动和辅助 |
| D → 阅读与评测 | `report.html`、`claims.json`、`summary.json`、`execution.json` 和实验清单 | 参考[总装验收](FINAL_ASSEMBLY.md)。`--reference` 配合 `--replay` 比较关键判断和短引，作者与报告另验 |

修改接口时写明影响、兼容方式和回归样例。`phase3-20261214` 是运行基线标签，文件格式仍按各包声明解释。

---

## v1.0.0 文件契约与历史设计

以下保留 2026-12-06 的文件协议及早期设计要求。第 4、5 节描述独立工具交接，第 7、8 节的完整发布规范为设计参照。实际运行从上表和各模块 README 进入。

## 1. 数据流与共同约定

```text
A Handoff ───────────────→ B 全文包 ──────────────→ C 判断包
   │                         ↑                       │
   └─────────────────────────┴────────→ D 编排 ←── DecisionRequest
                                         │
                 B 扩读/换版本 ←──────────┤
                 C 身份查证工具 ←─────────┤
                 D 预算/停止 ←────────────┘
                                         ↓
                             C resume → D 主张/报告/评测
```

- 各人可使用独立虚拟环境，不依赖其他人的私有 Python 包。**以文件＋CLI 为必交边界**，Python 函数只作便利入口。
- 所有路径参数显式传入，不硬编码个人电脑目录。JSON/JSONL 为 UTF-8；CSV 为 UTF-8（建议带 BOM）。时间为 UTC ISO 8601，界面展示北京时间。
- B/C 新记录均带 `schema_version: "1.0.0"`、本模块 `run_id: str`。`run_id` 不覆盖 A 的 run_id；来源关系写在模块 manifest 的 `upstream_runs` 中。D 的 `assembly_run_id` 只标总装运行。
- 作品 ID、候选 ID沿用 A。`candidate_id` 是后续所有状态的主键；`target_work_id` 和 `citing_work_id` 不变。发现新版本只增 `document_id` 与 alias，不静默换 A 的作品 ID。
- 所有包有 `manifest.json`、`raw/`、`verification/`。manifest 至少含 module、schema_version、run_id、created_at、code_version_or_sha256、config_sha256、upstream_runs、input_files（相对路径及 hash）、data_kind、status、artifact_index、errors。
- `data_kind` 为 `real | synthetic_fixture | mixed`。测试伪造语境即使挂在真实 A ID 上，也必须标为 synthetic_fixture；mixed 与 synthetic_fixture 禁止作为正式真实调查交付。
- manifest 的 `status` 为 `completed | partial | failed`，表示模块执行状态；和“全文已核查／结论成立”分开。CLI：0＝执行完成，2＝有可消费的部分结果，1＝输入/契约/致命错误。D 对 2 读取包并继续受支持步骤，不能直接等同成功。
- 模块输出目录不可覆盖。新运行、补查和人工修订保存新包；原始产物不可原地修改。
- `artifact_index` 用逻辑文件名映射**相对本包根目录**的路径；交付包内不得引用某人的绝对路径。D 搬运整包后相对路径仍有效；外部 URL 独立保存。
- ID 不按行号产生。建议 document_id 由实际文档字节 hash 产生；context_id 由 document_id＋目标作品＋文本范围＋抽取版本产生；evidence_id 由语境集合＋判断内容＋规则版本产生；记录变更使用新 ID，并记录 supersedes。

## 2. A 的已存在接口（只读）

当前固定输入为 `A/runs/lin_zhouhan_sources_20261210/handoff.json`，顶层字段如下。

```text
schema_version: str = "1.0.0"
run_id: str
authors: AuthorRecord[]
representatives: WorkRecord[]
citing_works: WorkRecord[]
candidates: CitationCandidate[]
```

WorkRecord 重点字段：work_id、title、year、publication_date、external_ids、authors、citation_count、source、source_id、url、fulltext_urls、versions、topics、homepage_listed、authorship_status、provenance。authors 内通常有 author_id、name、external_ids，但缺失信息不能猜填。

CitationCandidate 已有字段：candidate_id、target_work_id、citing_work_id、source_edge、selection_reason、self_citation（bool 或 null）、self_citation_basis、chronology_status、dedup_group、verification_status。**verification_status 当前为 graph_edge_only_body_unchecked，不是正向标签。**

A 附件：coverage、两个 filter_audit、trace、source_manifest、first10_review_queue 等见 `A/docs/HANDOFF.md`。原始发现有 38 篇带地址，补全后为 52 篇。477 条是上游扫描边，60 条是下游候选，全文覆盖另由 B 核验。

## 3. B → C/D：全文、语境与候选状态

B 必交文件：

```text
manifest.json
raw/documents.jsonl
raw/contexts.jsonl
raw/candidate_status.jsonl
raw/acquisition_attempts.jsonl
raw/trace.jsonl
raw/coverage.json
assets/                    # 可交付范围内的文档、规范文本与解析结果
verification/              # 测试和人工定位核验记录
```

### 3.1 DocumentRecord（成功取得真实文档后才产生）

| 字段 | 类型/约束 |
|---|---|
| document_id、work_id | str；work_id 必须映射 A 的 citing_work_id 或目标作品 ID |
| source_url、final_url、retrieved_at | str；保留访问来源和重定向后的实际来源 |
| sha256、media_type | str；hash 必须对应所读文档实际字节 |
| version_label | str 或 null；不清楚写 null，不假定为正式版 |
| file_path | str；相对 B 包根目录，可交付时可回查 |
| page_count | int 或 null；PDF 必须为正整数，HTML 可为 null |
| parse_status | `parsed | parse_failed` |
| parser | object：name、version、config_sha256 |
| canonical_text_path | str 或 null；解析成功时为规范文本相对路径 |
| structured_path | str 或 null；TEI/JSON 等相对路径 |
| provenance | object[]：source、url、retrieved_at、sha256、retrieval_mode |

下载失败不造假的 document_id/hash，而写 acquisition_attempts 与 candidate_status。解析失败可有 DocumentRecord，但不能伪造可消费正文。

### 3.2 CitationContext（B 不填用途或评价标签）

| 字段 | 类型/约束 |
|---|---|
| context_id、candidate_id、target_work_id、citing_work_id、document_id | str；交叉引用必须有效，context 的 document 必须属于 citing_work |
| parent_context_id | str 或 null；扩读产生新 context，原 context 不删除 |
| context_scope | `sentence | paragraph | section` |
| citation_link_status | `verified | ambiguous | not_found` |
| bibliography_entry | object：entry_id（str/null）、raw_text（str/null）、target_match_basis（`doi | arxiv | title_authors | unresolved`） |
| callout | object：marker（str/null）、bibliography_entry_id（str/null） |
| quote | str；从 canonical_text 精确截取，保留原文语言；不允许 LLM 改写成原文 |
| span_start、span_end | int；规范文本 Unicode 字符索引，左闭右开；`text[start:end] == quote` |
| text_basis | 固定 `parser_canonical_text`；与原 PDF 视觉一致性需另核验 |
| location | object：kind（`pdf | html`）、page_start/page_end（int/null）、section（str/null）、paragraph_id（str/null）、bbox（object/null） |
| extraction_warnings | str[]；双栏、断词、跨页、书目关联不确定等 |

PDF page_start/page_end 从 1 起，为**所读文件物理页**；HTML 页码为 null，至少保留 section 或段落标识。bbox 可选；若提供，需含 page、x、y、width、height、unit=`pdf_point`、origin=`top_left`、page_width、page_height，使用所读页未缩放的可视页面坐标并说明 CropBox，不能只交四个不知坐标系的数字。

`citation_link_status=verified` 表示目标书目和正文 callout 的关联已由解析/规则确认，不表示语义正向，更不表示人工审过。仅检索到相似方法名时不能填 verified。找不到 callout 可以输出 ambiguous/not_found 的辅助 context，但不能进入强主张。

兼容扩展：B可附加`citation_group`（is_group、完整marker、已解析members、target_entry_id、membership_complete）及`link_diagnostics`。members只记录有结构化链接依据的成员，不用数字推测缺失论文；书目年份混杂、公式误引、命名冲突应保留ambiguous。完整组标记仍须是quote的精确子串。

C可附加`attribution`（scope=target/shared_group/uncertain、原文target_anchor、uncertainties）及`policy_downgrade`。共同列举可为中性背景。原文明确肯定整组时，目标可记正面，保留 `shared_group` 限定。共同来源的组件采用需有实际使用动作与具体设计的双向证据。组合成绩只能归于组合。设计启发可有影响，不能据此宣称实现完整算法。资源复用单独计数，另有独立算法证据时才同时记录采用。

### 3.3 CandidateDocumentStatus（一候选一条当前状态）

```text
candidate_id, target_work_id, citing_work_id: str
document_ids: str[]
context_ids: str[]
status: not_attempted | fulltext_missing | parse_failed | citation_not_found | context_unresolved | context_ready
reason_code: str
attempt_ids: str[]
```

每个 A candidate 必须出现且只出现一次；没处理的明确为 not_attempted。context_ready 至少有一个 verified context；context_unresolved 是有正文但链接不明。多个版本以当前最佳有效语境决定候选状态，其他尝试仍保留。

acquisition_attempts 每条至少含 attempt_id、work_id、candidate_ids、url、started_at、finished_at、status（succeeded/failed）、error_code（可 null）、document_id（可 null）。同一篇后续论文用于多个目标时可复用文档，但产生不同 candidate 的 context。

## 4. C → D：判断、身份与动作

C 必交：manifest；raw 下的 evidence.jsonl、candidate_assessments.jsonl、identity_evidence.jsonl、decision_requests.jsonl、trace.jsonl、model_outputs/、state.json、coverage.json。无对应记录的 JSONL 保留为空文件，不用假记录填充。模型 key 只在本机配置。

### 4.1 EvidenceRecord（单条原文支持的判断）

| 字段 | 类型/约束 |
|---|---|
| evidence_id、candidate_id、target_work_id、citing_work_id | str；与 A/B 一致 |
| context_ids、document_ids | str[]；非空且均可解析；同一证据可绑定多处语境 |
| target_contribution | str；明确评价/采用/复用的是哪个贡献对象 |
| usage_labels | 多标签数组：`background | resource_reuse | method_adoption | method_extension | result_comparison | other` |
| sentiment | `positive | neutral | negative | mixed | unknown`；与 usage_labels 分开 |
| support_status | `supported | insufficient | contradictory` |
| rationale、limitations | str；解释原文支持范围及未确定的部分 |
| source_quotes | object[]：context_id、quote（必须是对应 B quote 的精确子串）、quote_start_in_context（int）、quote_end_in_context（int）、quote_check（bool） |
| identity_evidence_ids | str[]；无重要身份支持时为空，不允许猜名人头衔 |
| supersedes_evidence_ids | str[]；修正生成新 ID，保留旧记录 |
| model_trace_ids | str[]；关联请求/响应/提示词配置；规则判断可为空 |

quote_check 为机械检查结果，不能代替语义支持判断；supported 不等于人工确认。原始机器输出中不能伪填 human_confirmed。背景与负面/混合证据也保留，供过滤理由、局限与评测使用。

### 4.2 CandidateAssessment（一候选一条当前判断）

```text
candidate_id, target_work_id, citing_work_id: str
verification_status: not_attempted | fulltext_missing | parse_failed | citation_not_found | context_ambiguous | body_checked
decision_status: needs_action | final
active_evidence_ids: str[]
pending_request_ids: str[]
reason: str
```

body_checked 表示足够完成本次用途判断，不承诺通读整篇；它与“无正向实质证据”分开，后者从有效 evidence 的标签、方向与理由表达。缺正文时 active_evidence_ids 可为空；不能造背景/负面标签替代未知。当前汇总只计 active_evidence_ids，不能同时计修正前后的证据。

### 4.3 IdentityEvidence（引用者身份核验）

```text
identity_evidence_id, citing_author_id, name: str
citing_work_ids: str[]
status: verified | ambiguous | not_found
title_name: str | null
title_start_year: int | null
as_of: YYYY-MM-DD
identity_match_basis: str[]
sources: {url, retrieved_at, snapshot_path, sha256, quote}[]
limitations: str
```

citing_author_id 优先沿用 A 的 author_id；没有时建立 `unresolved_author:<hash>`，不能仅靠名字把不同人合并。sources 路径相对 C 包根目录，快照 hash 可回查。verified 身份需人物匹配与权威页面证据；头衔起始年份不明就不做历史头衔表述。

“重要作者在共同作者名单中”与“其个人显性评价”必须分开；默认报告主体写引用论文/团队，身份事实不能自动将中性引用升级为正向。

## 5. C ↔ D ↔ B/C：补查协议

### 5.1 DecisionRequest

```json
{
  "schema_version": "1.0.0",
  "run_id": "c_fixture_01",
  "request_id": "REQ_fixture_expand_01",
  "candidate_id": "C_fixture_01",
  "trigger_context_ids": ["CTX_fixture_01"],
  "trigger_evidence_ids": [],
  "action": "expand_context",
  "args": {"context_id": "CTX_fixture_01", "scope": "section"},
  "reason": "测试样例：单句无法确定 following 指的是方法还是数据，需读方法节。",
  "attempt": 1,
  "input_state_sha256": "fixture_state_digest"
}
```

以上所有 ID 是**协议演示假 ID**，不属于 A 的真实证据，不能用于真实报告。生产 hash 为实际 SHA-256。request_id 由候选、动作、参数和输入状态稳定生成；同一请求重试不生成无限新 ID。

动作注册表：

| action | args 必需字段 | 执行者 | 返回内容 |
|---|---|---|---|
| expand_context | context_id、scope（paragraph/section） | B | 新的完整 B 包路径、新 context_ids；可无效并返回原因 |
| find_alternate_version | candidate_id、work_id、exclude_document_ids（str[]） | B | 新的完整 B 包路径、文档/语境 ID；不重复已尝试版本 |
| verify_author_identity | citing_author_id、name、citing_work_ids、identity_hints（object） | C 的独立工具入口 | identity_evidence_ids 及可导入 C resume 的身份工具包 |
| stop | scope（candidate/run）、reason_code | D | stopped 事件，保留未知/部分结果 |

目前不把 refresh_metadata 设为 C 必需动作：A 没有统一 tool CLI。以后确需支持，由 D 用 A 实际公开 provider 方法包装并升级注册表；不能假设存在 `module_a tool`。默认无法执行的动作返回 unsupported，不偷偷补造结果。

### 5.2 ToolResult

```text
schema_version, run_id, request_id, action: str
producer_module: B | C | D
status: succeeded | failed | budget_exhausted | unsupported | cache_miss | stopped
output_package_path: str | null
result_refs: {document_ids: str[], context_ids: str[], identity_evidence_ids: str[]}
error_code, message: str | null
started_at, finished_at: UTC ISO 8601
```

ToolResult 的 output_package_path 始终相对**存放该 ToolResult 的文件的父目录**，CLI 接收结果时以此为基准解析。单个工具在其 --out 目录写 `tool_result.json`；D 收集为 `raw/tool_results.jsonl` 时必须重算路径（例如 `../stages/B1`），不能原样复制旧相对路径。模块日志自己的资源路径仍相对所属包。无新产物时路径为 null、数组为空。

B 的 tool 从 --package 的 `effective_config.json` 读取解析/获取配置；B run 必须将脱敏有效配置一起保存，避免 tool 无配置可用。C tool 已显式接收 --config。所有工具路径/结果序列化均受同一规则约束。

B 工具成功后交付**累计完整快照 B1**（含 B0 文档、context 和状态＋新增内容），不要求 D 自己合并 TEI/文件。旧 ID 不变，新目录不可覆盖；新增候选状态在 B1 更新，原 B0 留存。可复用内容寻址缓存，但交付快照需可独立回查已有资源。

C 身份工具产物被 resume 导入，最终 C1 需包含当前使用的身份记录与对应来源文件，不能留个人路径。C resume 产生累计完整判断快照，active_evidence_ids 反映修正后的有效版本；C0 保留。

D 是总预算权威：默认每候选最多 2 次额外语义补查、每论文最多 2 个备用版本、全局工具次数/模型 token/费用/时长另设上限。HTTP 技术重试另计并受全局时长约束。执行前检查余额；每次成功/失败都扣实际调用并记账。相同 request_id 已有结果则复用；重复循环、无新增证据或预算耗尽，生成结果交回 C，让它 final 且如实降级，不能永远 needs_action。

## 6. B 和 C 的独立 CLI

下面的尖括号表示参数占位符。实际示例见 [B](B/README.md) 和 [C](C/README.md)。D 使用[独立脚本入口](D/README.md)。

```text
# 在 B 目录
python -m module_b run --a-handoff <A_JSON> --config <B_CONFIG> --out <B0>
python -m module_b tool --a-handoff <A_JSON> --package <B0> --request <REQUEST_JSON> --out <B1>
python -m module_b validate --a-handoff <A_JSON> --package <B0>

# 在 C 目录
python -m module_c run --a-handoff <A_JSON> --b-package <B0> --config <C_CONFIG> --out <C0>
python -m module_c tool --a-handoff <A_JSON> --request <REQUEST_JSON> --config <C_CONFIG> --out <IDENTITY_TOOL_PACKAGE>
python -m module_c resume --a-handoff <A_JSON> --b-package <B1> --previous-package <C0> --tool-results <RESULTS_JSONL> --config <C_CONFIG> --out <C1>
python -m module_c validate --a-handoff <A_JSON> --b-package <B1> --package <C1>
```

B/C 的 run、tool 和 C 的 resume 支持 `--offline`：禁止网络，包括远程模型调用；仅用文件、规则或已录制响应。缺缓存明确 cache_miss/partial，不能在线兜底。模型接口使用录制结果的离线回放要标明 replay，不能冒充新推理。

各模块还交 `python -m unittest discover -s tests -v` 的回归入口；可用其他测试框架，但在进度文档 §4 给出实际统一命令。CLI 参数中的 config 文件由模块提供默认示例，并在 §6 填实际可复制运行命令。stdout 允许简短摘要，机器接口以文件为准，不靠解析自然语言日志装配。

## 7. D 的主张、统计、人工审核接口

ClaimRecord 字段：schema_version、run_id、claim_id、claim_type（`positive_evaluation | method_adoption | method_extension | resource_reuse | important_author_participation | limitation | coverage`）、text_zh、target_work_id（可 null）、candidate_ids、evidence_ids、identity_evidence_ids、qualification、validation_status（passed/failed）、validation_errors（str[]）。正文实质影响主张必须绑定可回查 evidence；coverage 类型绑定统计文件，在独立 `source_refs` 字段列出对应统计来源路径，不能给统计数字瞎配语义证据。

主张准入：引用链与短引机械检查通过；正文强主张的上下文链接 verified、support_status=supported、所引 source_quotes.quote_check=true；评价、采用、扩展分别有相应语义证据。method_adoption 与 method_extension 不因情感 neutral 就被误删；负面/混合条件必须保留，不能包装成单纯赞扬。资源复用单列，背景不能自动作明确正向评价。important_author_participation 需要身份核验与作者名单依据，不等同个人表态；若额外声称正向影响，还需独立正文支持。

计数单位写死：

- 候选覆盖：candidate_id，A 当前分母 60；477 是上游扫描数。
- 全文获取：独立 citing_work_id，多个版本不重复计。
- 引用核查与单篇代表作支持：去重 `(target_work_id, citing_work_id)`。
- 全系统独立后续作品：去重 citing_work_id，不能把每篇代表作的数字直接相加。
- 有效证据片段：evidence_id，单列展示，不加到论文支持数上。
- 重要作者人数：经消歧的 author_id，独立指标，不加到支持论文数。

B coverage 至少报候选数、每个 candidate status 的计数、独立文档作品数、解析成功数、引文定位成功边数。C coverage 至少报各 verification_status、decision_status、用途/方向、多标签口径、pending/已处理动作、未知原因。D 合并时分别列模块分母；“未发现”不得写成“不存在”。

人工修改写 `reviewed/review_changes.jsonl`：review_id、record_type、record_id、original_value、corrected_value、reason、reviewer、reviewed_at。`reviewed` 报告可按修改重生成，但 raw 不改。标注金标与报告人工修改分开保存。课程报告、AI 使用说明和演示均说明原始/审核版本。

## 8. 契约验收与防漂移

早期设计拟在 D 集中校验契约。当前分别使用 A 的 Handoff、B/C 的独立验证器和 D 的固定样本比对。主干没有通用的 D 契约验证命令。

总装必须检查：schema_version 兼容；A ID 不被改写；每候选 B/C 当前状态各一条；所有 context/document/evidence/identity 引用存在；文件 hash 和路径可回查；新旧证据只有当前 active 被计数；ToolResult 对应已有请求且动作匹配；正式包只含 real 数据；raw 与 reviewed 分开。

本文定义的是可自动检查的契约，不保证分类语义准确。语义边界与强主张仍由 C/人工金标及代表性原文核验验证。
