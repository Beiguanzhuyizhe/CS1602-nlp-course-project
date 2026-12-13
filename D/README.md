# D 任务书：编排、报告、证据看板、评测与发布

## 联调入口

资源复用与方法采用独立举证。只用配套数据集计入资源复用，同一关系多种用途只计一次影响。

从仓库根目录运行。使用 Python 3.12，安装 A、B 的依赖（含 PyMuPDF、numpy、lxml、requests）。老版 C 的命令行仍然保留。下面的 D 入口直接调用新版 C 调查流程，输出为联调包，不能当作旧 C 的 manifest 输入。

回查 --depth 0 到 10，默认 10，每段最多 20 次文档检索。重复查询或连续两轮无新证据停止。

### 第三阶段统一入口与消融

从根目录使用下方离线命令，可附加 --scholar 林洲汉 --institution "Shanghai Jiao Tong University"。输入必须与 --spec 的消歧锚点一致。首次运行若 B 包不存在，在线模式会执行 A → 地址补全 → B → C → D。已有包会校验候选关系。用 --resume 在同配置、同目录续跑语境。更改输入或代码版本请使用新目录。

可用 --use-llm、--validation、--contribution-matching、--retrieval、--embedding、--review，均接 true 或 false。--bm25 等价于关闭向量。缺少校验、贡献匹配或复核的实验仅输出中间文件。--stage judge 只判读，--stage identity 复查作者，--stage report 重建报告，后两者需沿用同一 --cache。

运行 python D/ablation.py --preset all --out D/runs/new_experiment --bundle D/runs/phase3 --cache D/runs/phase3/cache。默认离线，追加 --online 才调用模型。--bundle 指向含 b、active.json、verified、cache 的公开固定包，先用 --limit 2 冒烟。E0 规则、E1 单段、E2 校验、E3 贡献、E4 BM25、E5 向量、E6 复核。D0、D1、D3、D5 与 E6 组成深度对照。实验输出按配置分目录，逐请求按 URL 和完整负载复用。使用 python D/score.py 实验目录 --gold 裁决文件 重算，文件含 sample 指纹和 labels 字典，按语境 ID 存 sentiment、usage_labels 和 impact。开发集默认读取本机旧记录，不进入模型。

### 固定基线验收

`python D/baseline.py` 不需要离线包或密钥。输入 SHA-256 为 `4bcecd9fac66bb38531cda292f2d9bf24ec0122185ee38279d9a34a2007c6287`。空缓存测试可直接用 `python D/cold.py A/runs/lin_zhouhan_sources_20261210/handoff.json D/runs/cold01`。固定输入不随新实验改写。报告的章节与类型为提示，unknown 保留待核。

### 离线复现

将 phase3_local.zip 解压到 D/runs，得到 phase3 子目录。包中包含公开来源与本地保存的原文，仅限有权阅读的人员本地使用。输出目录选择一个新名字。

```powershell
$base = "D/runs/phase3"
python -B D/investigate.py "$base/b" D/runs/replay --spec "$base/input.json" --discovery-cache "$base/discovery_cache" --active "$base/active.json" --requested "$base/requested.json" --cache "$base/cache" --mode offline --corroboration "$base/identity_supplement.json"
python D/baseline.py --reference "$base/verified" --replay D/runs/replay
python -B C/review/app.py --run D/runs/replay --port 8769
```

A 重新筛选作者和引用关系，D 核实候选 ID 与 B 快照一致，C 回放已录制的推理。缺少输入或缓存时不能把失败算作新判断。打开 report.html，逐条核对 claims.json、people.json、evidence_review_final.json、summary.json 和 execution.json。run_calls 只统计本次适配器调用，cumulative_calls 包含同一缓存上的历次实验。

早期包的模型提示词不同，请用对应版本提交回放。该选项独立记录机构主页、论文署名和补录的学会公告摘录，区分获评年份与论文发表年份，不计入自动核验数。

### 交付与故障排查

推荐直接打开 phase3/verified/report.html 和 phase3/experiment/ablation_report.html。图谱节点可拖动，滚轮缩放，Esc 暂停。主报告的 valid_impact、valid_sentiment 排除隔离片段，旧字段保留原始分母。回放时从仓库根目录执行，输出必须是新目录，保留 b/assets 的相对位置。每次执行保存 execution.json，案例在 cases 下，原始响应按 trace.id 对应 cache/model。实验目录下另存 experiment_manifest.json、case_comparison.json、metrics.json、ablation_results.csv、retrieval_depth.csv。热缓存命中时新增调用可以为零。

cache_miss 先确认使用正确版本的 cache 和 discovery_cache。清单哈希不匹配时重新解压原包，禁止跳过校验。来源不可用见 lists.json 的 attempts。已取得授权的文章只通过 library.py 离线导入。图书馆登录仅在本机浏览器完成。开发集评测可选，缺少本机旧标注时 dev_n 为零，参考包内已记录的原始实验。更换模型或提示词请使用独立输出与缓存目录。

### 在线运行

运行 python D/library.py B包路径 调查输出目录 可生成 library.html 和 missing.json。仅在校方许可下手工获取文件。授权目录仅供离线使用。追加 --pdf-dir ../tmp/authorized 并将输出指向仓库外新目录，用本地规则生成 local_only.json、local_summary.json 和 local_review.html。

对林洲汉本轮固定候选，可追加 `--public-sources A/configs/public_sources_reviewed.json`。B 优先核实补录网址的题名和作者，再查常规来源。引用旧版时应注明版本和页码，不能将其归到最新版。在线模式允许重新访问此前返回 HTTP 错误的来源，离线模式仅读缓存。


在本地环境配置 DEEPSEEK_API_KEY_FILE、EMBEDDING_API_KEY_FILE，值为仓库外密钥文件路径。默认模型为 deepseek-v4-flash 和 BAAI/bge-m3。可用 DEEPSEEK_BASE_URL、EMBEDDING_BASE_URL、DEEPSEEK_MODEL、EMBEDDING_MODEL 指向可信服务。在线模式会将待判断语境或切块发给相应服务，勿对无外发授权的材料开启。

```powershell
python -B D/investigate.py D/runs/new_b D/runs/new_report --spec A/runs/lin_zhouhan_final/input.json --mode online --repair-pages
```

若 new_b 不存在，调用 A 检索、补全地址及 B 解析。首次 PDF 结构化解析需先按 B 的说明启动 GROBID。若已有 B 包，可直接传入该目录，跳过 --spec 时直接读取附带的 A 交接包。当前代表作档案要求有 arXiv ID。--repair-pages 仅复查未定位的 PDF，需使用新输出目录。--mode hybrid --enable model vector 只开模型和向量服务。--bm25 关闭向量。--limits 读取 JSON 全局上限（web、identity、model、vector、tokens、seconds），A/B 初次建包按其自身配置另计。--stage 可选 recover、judge、identity、report。长任务中断可用相同 --cache 和新的输出目录重放成功请求。--pdf-dir 仅用于离线导入已获授权、以候选 ID 命名的 PDF；自动切换到 library.py 本机规则，证据不足时语义保持未知，勿分发含这些文件的目录。

### 人工评测

新版标注页将用途、情感和实质影响分开，自动保存至 C/runs/manual_review/annotations-v2.jsonl。保留原版文件。用以下命令计算已标注且首标未提前查看模型的非边界样本指标。人工评测前应冻结模型版本，逐例核查标签和证据。样本可能参与开发，不能直接视为独立测试集。

```powershell
python -B D/evaluate.py D/runs/replay C/runs/manual_review/annotations-v2.jsonl --reviewer 我
```

以下为原始分工任务书。

## 1. 责任与优先级

P0：公共契约 schema/校验、运行器、工具分派、预算/恢复、原始系统报告、证据表、覆盖、过程与离线回放。P1：证据浏览看板、小规模公平对照与评测。P2：关系图与额外生态展示。

最低完成标准：可读当前 A 与正式 B/C 包串成真实案例；有一次 C 请求 → B/C 工具 → C resume 的真实决策闭环（或有依据的停止）；主要主张能点到证据/语境/文件位置；未知与过滤原因保留；raw/reviewed 分开；结果和演示可复现。页面漂亮不能代替证据完整。

## 2. 只有 A 时如何并行推进

1. 从现有 A 包加载并显示两篇代表作、60 条候选、477 条上游扫描数和未知覆盖；这部分是真实元数据，但正文核查仍为 0。
2. 在本目录把公共契约变为 `contracts/` JSON Schema/校验器；尽早发给 B/C。不要为等开会暂停工作，按契约先做，变更再共同审阅。
3. 建立 synthetic_fixture 的 B/C stub 包和工具响应，覆盖成功、缺全文、坏引用、预算耗尽、身份不明、补查修正；先跑通总流程与界面。
4. 对接真实 B/C 时只换配置路径和 python_exe。stub 与正式实现必须用同一 CLI/文件契约；正式报告拒绝混入 fixture。

你可以先交演示框架和机器可检验流程，但此时进度必须写“fixture 集成通过，真实正文闭环待 B/C”，不能写成系统真实调查完成。

## 3. 必交接口（最重要）

### 3.1 组装配置

提供 `configs/assembly.example.json`。至少这些键：

```text
schema_version
mode: assemble_existing | execute_pipeline
a_handoff, a_coverage, a_trace: 输入文件路径
b: {python_exe, cwd, config, initial_package}
c: {python_exe, cwd, config, initial_package}
budgets: {max_tool_calls, max_extra_actions_per_candidate, max_alternate_versions_per_work,
          max_model_tokens, max_cost, cost_currency, max_seconds}
offline: bool
allow_fixture: bool
report: {format, language, include_reviewed}
```

input 包和 Python 环境可分属不同目录，所有相对路径以配置文件父目录解析；D 写 manifest 后用包内相对路径索引。预算数值/币种需要实测与团队确定，不写死一个未经核验的 API 报价；未设费用上限时明确 null，并至少有 token/调用/时间上限。正式发布 allow_fixture=false。

assemble_existing 读取已存在包，可完成机械校验/报告；如有 pending action，执行预算与网络条件允许才分派，不能悄悄宣称全部完成。execute_pipeline 调 B/C CLI 生成新包，不调用其他模块内部函数。

### 3.2 调度边界

必交 `python -m module_d run --config <CONFIG> --out <NEW_RUN>` 与 `python -m module_d validate --package <RUN>`。run 支持 --offline 覆盖到全部子进程和工具，validate 可纯本地运行。使用 subprocess 参数数组与显式 cwd/python_exe，不拼接 shell 字符串；每次调用记录命令参数、退出码、输入/输出 hash、耗时，脱敏凭据。

动作严格按公共契约 §5 注册：B 的 expand_context/find_alternate_version、C 的 verify_author_identity、D 的 stop。A 当前不必重新联网，不假设存在 A tool CLI。ToolResult 写回固定文件，C resume 消费；相同 request_id 不重复执行，累计 B/C 快照切换后旧包仍在。子进程非 0、超时、半包和缓存缺失都进入有类型的失败状态。

### 3.3 报告与证据接口

输出 claims.jsonl 按公共契约 §7。最终目录至少包括：

```text
manifest.json
stages/A/ B0/ C0/ ...         # 用包索引记录真实阶段与版本，不靠目录排序猜最新
raw/report.html              # 或 PDF，中文
raw/evidence.jsonl
raw/evidence.csv
raw/claims.jsonl
raw/coverage.json
raw/trace.jsonl
raw/tool_results.jsonl
raw/claim_validation.json
reviewed/                    # 有人工修改时另建，并附 review_changes.jsonl
evaluation/
verification/
replay/
```

stages 中保存的实际路径由 manifest 指定；搬运后仍可回查。D 的 evidence.jsonl 是 C 当前 active 证据的规范导出，原始 C 全历史包仍保留；不能把 superseded 证据一起统计。CSV 用于人读，JSONL 为机器基准，数组用明确 JSON 序列化，避免逗号拆列产生歧义。

强主张先过机器引用/短引/状态验证，再生成中文；可用固定模板，不要求模型写作。失败主张不能进主摘要，写入 validation_errors 供复核。每个报告句段的 evidence_id/identity_evidence_id 可点击或明确对应；PDF 不能高亮时至少给文件版本、物理页、节和短引。

计数按契约 §7：候选边 60、取回上游边 477 分开；作品数、版本数、语境数、重要作者人数分开；同一后续论文对同一目标最多一份独立支持。正文缺失≠核查后仅背景，未发现≠不存在。

## 4. 开源参考（沿用已有调研）

| 项目 | 推荐度与具体复用 | 约束 |
|---|---|---|
| [Open Deep Research](https://github.com/langchain-ai/open_deep_research)／[主流程源码](https://github.com/langchain-ai/open_deep_research/blob/main/src/open_deep_research/deep_researcher.py) | 借鉴 4.5/5，工具循环、任务/证据/报告分层、停止与事件 | 不直接拿网页研究替代引用正文，不堆 supervisor/researcher 数量 |
| [LangGraph](https://github.com/langchain-ai/langgraph) | 熟悉时 4/5，有状态路由、checkpoint、恢复和 human in the loop | 不熟时 JSONL＋有限状态机即可；不让框架学习卡主链 |
| [Streamlit](https://github.com/streamlit/streamlit) | 4.5/5，Python 证据浏览、覆盖漏斗、过程时间线 | 主报告必须独立可导出，不能只有临时在线界面 |
| [PaperQA2](https://github.com/Future-House/paper-qa) | 借鉴 5/5，来源约束的回答与证据分层 | 不复用其默认回答就声称已做领域主张校验 |
| [STORM](https://github.com/stanford-oval/storm) | 借鉴 3.5/5，报告大纲与检索追问、轻量界面例子 | 文献影响力报告优先精确证据，不泛化成长篇百科 |
| [GPT Researcher](https://github.com/assafelovic/gpt-researcher) | 借鉴 3.5/5，来源汇总、报告输出，可选通用 baseline | 来源 URL 不保证是支持目标引用结论的页段；不是必需整套依赖 |
| [Ragas](https://github.com/vibrantlabsai/ragas) | 3.5/5，评测组织与辅助 judge | 人工金标、机械引用检查与语义忠实度分别统计，不只交自动总分 |

不新增开源选型调研；按已有结论先交薄主干。实际采用写具体版本与调用位置，只读思路则标借鉴。不能把没有安装运行的框架写成完成复现。

## 5. D 验收回归测试

| 编号 | 场景 | 必须满足的断言 |
|---|---|---|
| D01 | 当前 A 回归与接入 | A 的既有 17 项测试/validate 不退化；A raw hash 不因总装改变；当前 60 条边可消费 |
| D02 | 契约负例 | 不兼容 schema、悬空 ID、缺状态、越界 quote、文件 hash 错、失效路径校验失败 |
| D03 | CLI 分派 | 显式环境/cwd/参数执行，B/C 0、2、1、超时与半包正确处理，不解析自然语言猜结果 |
| D04 | 补查闭环 | C0 request → 工具结果 → B1/身份包 → C1；原包保留，新 active 证据更新 |
| D05 | 幂等与预算 | request_id 重放不重复调工具；失败也记开销；预算耗尽能停止并保留部分报告 |
| D06 | 主张准入 | 资源复用不包装为方法采用；背景不作赞誉；共同署名不作个人表态；无效主张不进摘要 |
| D07 | 计数 | 两个版本/多处引用/修正前后证据不多计独立支持；跨两目标的同一后续论文总体只计一次 |
| D08 | 原始/审核分开 | reviewed 修改有原因和审核人；raw 文件 hash 不变；报告明确版本 |
| D09 | fixture 隔离 | synthetic_fixture/mixed 在正式发布模式被拒绝；fixture 可单独演示且显著标识 |
| D10 | 纯离线 | 阻断网络与远程模型后回放仍成立或明确 cache_miss，不偷偷联网 |
| D11 | 可搬运与脱敏 | 换目录/第二台电脑仍能找到包资源；没有 key、个人绝对路径与不该分发的凭据 |
| D12 | 输出与复现 | 报告 evidence IDs、CSV/JSONL、coverage/trace 一致；配置/模型/prompt/依赖可回查 |
| D13 | 公平评测 | 相同模型与初始材料对照，补查新增材料与额外费用单列；开发测试按引用论文分组，避免泄漏 |

D01 的 A 测试用 A 自己的环境执行；不要要求所有依赖都混装。Windows 本地命令可查 A/README。其他测试先用明确 fixture 固定断言，再用至少一条真实全链路复验。

评测目标：40–60 条真实语境、双人标注与分歧裁决；先划开发/测试，再调 prompt。全组共同标注，C 维护规范，A/B 负责各自样例与核验，D 负责脚本、分组、指标、表格和成本。固定单段 vs 允许补查为主对照；有余力再加等成本固定扩窗。不得预填效果分数。

## 6. 交付与完工记录

代码、锁定依赖、配置、contracts、运行/校验 CLI、真实总装产物、原始与审核差异、评测和失败案例、离线回放、6 分钟展示素材必须可定位。课程报告/PPT由四人提供本人段落，你负责合并与核对，不代写其他三人的事实。

**完成后填写 [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) 全部 7 节。** §4 给测试与复现命令；§6.1 列唯一推荐 assembly config/总装包；§6.2 列实际 A/B/C 输入版本、python_exe/cwd、工具注册与恢复方式；§6.3 列人工复核/模型配置/未完成项。根目录组装文档据此决定最终用哪一版。

### 公开全文冷启动与争议复核

从根目录执行下列命令。第一条联网，输出目录须不存在。第二条只用第一次收集的响应，缺失请求会报 cache_miss。仅测固定 A 候选后的全文获取与初步解析，未测引用定位或学者发现。每条诊断见 results，汇总见 summary.json。图书馆清单的出版商链接仅用于手动访问。

```powershell
python D/cold.py D/runs/phase3/b/assets/a_handoff.json ../tmp/cold_new
python D/cold.py D/runs/phase3/b/assets/a_handoff.json ../tmp/replay_new --replay-cache ../tmp/cold_new/cache
python D/recheck.py D/runs/phase3 ../tmp/audit_new CTX_ac808c2d5671925222c996aa --online
```

第三条仅用于公开 arXiv 双篇原页复核，需设置 DEEPSEEK_API_KEY_FILE，按上下文 ID 输入。去掉 --online 只读同一输出目录的模型缓存。输出中的 verified 仅表示引文能定位，复核意见不会改写正式结论。禁止输入授权材料。根目录 review.bat 使用本机第三阶段包及 experiment/case_comparison.json 打开标注页，默认端口 8771，标注在 C/runs/manual_review/annotations-phase3-recheck.jsonl。仓库未附实验包。
