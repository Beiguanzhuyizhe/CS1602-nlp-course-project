# C 任务书：证据判断、引用者身份核验与补查策略

状态：C 的四个 CLI、离线规则、模型适配、身份工具和恢复已实现。真实小样与待总装事项见 [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md)。接口以 [INTERFACE_CONTRACT.md](../INTERFACE_CONTRACT.md) §1、§3–7 为准。你能在只有 A 的情况下开发并测试；真实正文效果验收需要 B 的真实包，不能用合成语境替代。

## 1. 责任与完成标准

你负责：引用用途多标签、评价方向、证据充分性、重要引用者身份查证、缺证据时的动作策略、原始模型输出与机器判断留存。

你不负责下载/解析所有 PDF、改 A 的候选规则、搭总编排器、重写最终课程报告。对外只产数据与 DecisionRequest，D 执行调度；不要直接 import B 的私有解析函数。

完成标准：每个 A candidate 都有当前判断状态；每个主要语义判断能沿 source_quotes → B context → 实际文档回查；未知、背景、资源复用、方法采用、扩展、比较、混合评价分开；至少一个真实中间证据能触发补查/修正/停止；身份无法核实则保留未知。

不用训练新模型。模型 API 可选团队已有兼容服务，例如后续用户提供的 DeepSeek，但需实测结构化输出、工具/JSON能力与价格；不要预先写死未经验证的模型名。没有 key 时先完成模型 adapter、mock/录制回放、规则、schema、测试和接口，需要真实推理时及时提出。

## 2. 只有 A 时如何独立推进

可直接用 A 的 handoff、first10_review_queue 和引用论文作者列表开发候选状态、身份核验入口、证据 ID、prompt、动作请求与 state 保存。

自行在 fixtures 构造小型 B 包，字段严格按公共契约。至少有：明确采用、中性采用、明确正面评价、仅资源复用、背景、基线比较、方法扩展、负面/混合、正文缺失、指代不明需扩读。所有合成包标 synthetic_fixture，不进真实报告。可用真实 A ID 做联接测试，但语境仍属于合成数据。

你不需要等 B 才能完成 `run / tool / resume / validate`。用 fixture 模拟 B 扩读后的新 context 和 ToolResult，检验恢复后修正或降级。B 后来交真实包时替换输入路径，不改字段。与 B 的首个真实小包对接后再请求人工确认 6–10 条语境标签边界。

## 3. 必交接口（最重要）

| 出口 | 责任与约束 |
|---|---|
| evidence.jsonl | 按公共契约 §4.1；原文短引存在性、目标对象、用途/方向、支持范围、限制条件、模型记录引用 |
| candidate_assessments.jsonl | 每个 A candidate 一条当前状态；缺全文与无正向用途分开；active_evidence_ids 只指当前有效版本 |
| identity_evidence.jsonl | 重要作者事实的权威来源、人物消歧、日期与摘录；不是模型常识列表 |
| decision_requests.jsonl | 按公共契约 §5 请求扩读/换版本/查身份/停止；稳定 request_id、触发证据与原因 |
| state.json / model_outputs / trace / coverage | 可恢复状态、模型原始输出、prompt与配置、失败与覆盖；不覆盖错误原输出 |
| manifest.json | 真实/合成/混合、上游 A/B 包 hash、代码和配置版本、产物索引 |

usage_labels 和 sentiment 分开。`method_adoption + neutral` 完全可能成立；`result_comparison` 不自动是负面；`resource_reuse` 不自动是方法采用。support_status=supported 不等于有人类复核过。

在 C 目录，Python 3.10 或更新版可直接运行。下列命令生成合成样例和第一阶段判断包。

```bash
export PYTHONPATH=src
python fixtures/build.py --out runs/demo
python -m module_c run --offline --a-handoff runs/demo/a.json --b-package runs/demo/b0 --config runs/demo/config.json --out runs/demo/c0
python -m module_c validate --a-handoff runs/demo/a.json --b-package runs/demo/b0 --package runs/demo/c0
python -m unittest discover -s tests -v
```

也可在虚拟环境里执行 `python -m pip install -e .` 后直接调用 CLI。默认仅用 Python 标准库和保守规则，模型配置见 [configs/model.example.json](configs/model.example.json)。兼容端点需支持 Chat Completions 的 JSON 响应格式。把完整 HTTPS 端点、模型名和密钥放在 `C_MODEL_ENDPOINT`、`C_MODEL_NAME`、`C_MODEL_API_KEY` 环境变量中。可按 [.env.example](.env.example) 配置本地环境，密钥勿上传。运行过程中每个语境最多进行配置指定次数的调用。

离线模型回放设置 `model.replay_dir`，路径相对配置文件。使用先前的 `raw/model_outputs` 或提供 `<input_sha256>.<attempt>.json` 格式的原始服务响应文件，模型名和请求参数应与录制时相同。回放记录标为 `replay`。缺匹配响应返回可消费的 partial 包和 `cache_miss`。原始响应若含实际 API Key 只遮蔽该值。

身份工具查的是 [ACL 官方 Fellow 名录](https://www.aclweb.org/aclwiki/ACL_Fellows)。离线时在 `identity` 中提供 `snapshot_path`、`snapshot_sha256`、`snapshot_retrieved_at`，以及合成快照所需的 `snapshot_data_kind`。路径相对配置文件。姓名命中后仍需同一条目中的确切机构或 ORCID 与 A 的作者线索一致。

真实复现、接入示例、人工验收分别见 [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md)、[课程报告 C 节草稿](docs/report-c.md) 和 [人工标注规范](docs/annotation-guide.md)。

### 3.1 判定与修正流程

本轮程序定位、模型语义判断、可选hybrid模式及失败分流见 [模型证据流程](docs/model-flow.md)。API不再负责计算字符位置；最终证据接口保持不变。

先检查 B 的链接状态和短引，再由模型/规则判断语义。模型输出无法解析时有限重试并保留原响应；短引不存在/对象不明时不能用润色修复为“已验证”。

初始含糊 → 请求 expand_context → D 调 B → C resume 读取新 context → 新 evidence supersedes 旧 evidence → assessment 更新 active IDs。原始 C0/B0 保留。失败/预算耗尽也必须能 resume 为 final 并保留未知，不持续请求相同动作。

### 3.2 身份查证

从 A 的候选作者主动识别需查证者，不要求用户先给名人名单。优先学会 Fellow 名录、奖项官网、院士名录与机构个人页；保存人物匹配线索与来源快照。不能用高引用数或名校标签替代头衔依据。

当前身份与引用发表时身份分开；起始年份未知不能追溯性加头衔。共同作者出现只说明其参与论文，不能写该人个人赞誉。找不到符合条件者就如实记录，不能为演示伪造一个“著名学者正向引用”。

## 4. 开源参考（沿用已有调研）

| 项目 | 推荐度与具体借鉴 | 边界 |
|---|---|---|
| [PaperQA2](https://github.com/Future-House/paper-qa) | 借鉴 5/5，局部参考 gather evidence、上下文相关性/重排、基于来源回答 | 不替代你们的 callout 归属、用途标签和身份验证；别默认搬整套框架 |
| [OpenScholar](https://github.com/AkariAsai/OpenScholar)／[open_scholar.py](https://github.com/AkariAsai/OpenScholar/blob/main/src/open_scholar.py) | 借鉴 4.5/5，自反馈、补检索、引文归属；已调研过 get_feedback、edit_with_feedback_retrieval 等 | 先证据后结论，不事后找引文装饰既有结论；不部署巨型 peS2o 索引 |
| [Instructor](https://github.com/567-labs/instructor) | 4.5/5，结构化模型输出、Pydantic 校验与有限反馈重试 | JSON 合法不等于事实正确；适用所选模型需先小样本验证 |
| [SciCite](https://github.com/allenai/scicite) | 4/5，引用意图规范与粗粒度 baseline | 不是正负面情感集；method 不等于采用，不能直接映射为本任务完整金标 |
| [Open Deep Research](https://github.com/langchain-ai/open_deep_research) | 借鉴 4.5/5，有限工具循环、终止、原始记录与压缩分开 | C 只输出动作与状态，不另起与 D 竞争的 supervisor 系统 |
| [ORCID Public API](https://info.orcid.org/what-is-orcid/services/public-api/) | 4/5，人物标识补充线索 | 公开记录可能不全，也不证明 Fellow/奖项 |

推荐用一套清晰的判定模型与有限状态机；无须为了智能体数量堆多个模型。记录实际依赖与只借鉴的部分，人工修正另存。

## 5. C 验收回归测试

| 编号 | 场景 | 必须满足的断言 |
|---|---|---|
| C01 | 全候选联接 | 每个 A candidate 恰有一条 assessment，所有 context/document/identity 引用有效 |
| C02 | 三个轴独立 | 用途、评价方向和核查状态分别表达；中性采用不丢失，缺全文不变成背景/负面 |
| C03 | 标签边界 | 资源复用不等于方法采用；基线不等于采用；相关主题不等于扩展；混合评价保留条件 |
| C04 | 原文短引 | 不存在的短引、错误 offset、错误目标对象、ambiguous callout 不能成为强主张证据 |
| C05 | 组引用/指代 | 并列引文不能把整句赞誉分给每篇；following 指代不明触发扩读或不足 |
| C06 | 模型异常 | 非 JSON、漏字段、幻觉引用、超时/限流有限重试；原响应保留，失败有状态 |
| C07 | 身份 | 同名不合并；无来源不 verified；当前头衔不冒充历史头衔；共同署名不等于个人表态 |
| C08 | 补查恢复 | 输入 ToolResult 后可用新 context 修正；supersedes/active IDs 正确，旧证据不双计 |
| C09 | 失败/预算停止 | failed/cache_miss/budget_exhausted 后能 final，保留未知，不反复发同一请求 |
| C10 | 离线/状态恢复 | --offline 零远程调用；录制响应可回放；state 可恢复且不覆盖原包 |
| C11 | 测试与真实隔离 | synthetic_fixture/mixed 包不能被当真实语义评测/报告；无 gold 时不自报准确率 |
| C12 | 记录与凭据 | prompt/模型名/参数/输入 hash 可追踪，key 不进入输出；人工修改不改 raw |

另外组织真实 6–10 条初始语境的人机校准，并参与全组 40–60 语境小金标：双人独立标注与分歧裁决、按引用论文划分开发/测试，防止同篇片段泄漏。C 负责标签规范和判定，D 负责评测管线；不能把全部标注交 D。小样本指标报告分子分母，LLM judge 只作辅助。

## 6. 交付与完工记录

交代码、依赖锁、配置和脱敏 .env.example、prompt、模型原始输出、上述包与 CLI、测试结果、金标规范、至少一个真实补查/停止案例。主结论需人工复核，修正另存 reviewed 并注明理由。

**完成后必须填写 [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) 的全部 7 节。** §4 写模型/缓存/离线及回归命令；§6.1 列当前正式 C 包、B 上游版本、身份工具入口；§6.2 给 D 的 resume 实际调用和已知兼容限制；§6.3 说明哪些人工标签已确认、哪些仍需用户决策。不能只写一个没有输入版本的“C 已跑通”。
