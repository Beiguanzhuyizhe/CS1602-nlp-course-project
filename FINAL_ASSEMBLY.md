# 最后组装与交付手册

版本 1.0.0，日期 2026-12-06。本文所在目录为项目根目录。**目前只有 A 实现完成；B/C/D 是已写好的开发分工与接口规格，不是已完成代码。** 本文区分现在可执行的 A 检查和未来的总装步骤。

先读 [INTERFACE_CONTRACT.md](INTERFACE_CONTRACT.md)，再按本文操作。分工入口：[B/README.md](B/README.md)、[C/README.md](C/README.md)、[D/README.md](D/README.md)。本轮不配置 OpenAlex，不重新调研开源；沿用现有林老师案例与 A 的真实结果。

## 1. 到哪找每个人真正可用的版本

不要按目录名“final”或聊天里“做完了”来猜版本；先查以下实施进度位置，再核对 manifest 和测试日志。

| 模块 | 应查文件与部分 | 从中取什么 | 校验依据 |
|---|---|---|---|
| A | `A/IMPLEMENTATION_STATUS.md` §2、§4、§6；`A/docs/HANDOFF.md` | 当前推荐包、数据限制、实际 schema 和验证命令 | A 的 manifest、已有 models.py、handoff、17 项回归与 replay check |
| B | `B/IMPLEMENTATION_STATUS.md` §4、§6.1、§6.2 | 正式 B 包路径、接口版本、CLI/config、A 输入 hash、扩读入口、可搬运资源 | B01–B12 测试、真实位置核验、Document/Context/Status schema |
| C | `C/IMPLEMENTATION_STATUS.md` §3、§4、§6.1、§6.2、§6.3 | C 包、所依赖 B 包、模型/prompt/缓存、工具与 resume、人工确认情况 | C01–C12 测试、真实证据/身份来源、状态与动作记录 |
| D | `D/IMPLEMENTATION_STATUS.md` §4、§6.1、§6.2、§6.3 | 唯一推荐 assembly config/包、各 python_exe/cwd、版本映射、预算与恢复命令 | D01–D13 测试、契约校验、真实总装、离线复现 |

B/C/D 的进度模板目前明确写“待实现”。完工时须填满实数、实际命令与输入/输出路径；未完成就写未完成。§1 看功能范围，§2 看真实规模，§5 看实际用了什么，§7 看结果能否支持最终报告。

## 2. 当前基线：冻结 A 输入

当前 A 主案例入口：

```text
A/runs/lin_zhouhan_final/raw/handoff.json
A/runs/lin_zhouhan_final/raw/coverage.json
A/runs/lin_zhouhan_final/raw/trace.jsonl
```

52 篇发表记录、2 篇代表作、477 条扫描边、60 条下游候选、38 篇有未测试的全文线索；正文核查 0。自注意力论文只扫描 300 条，RASAT 扫描 177 条。不能把 A 的图谱数字直接写成正向影响结论。

在 NLP 根目录可现在执行：

```powershell
& '.\A\.venv\Scripts\python.exe' -m discovery.cli validate '.\A\runs\lin_zhouhan_final\raw\handoff.json'
& '.\A\.venv\Scripts\python.exe' -m unittest discover -s '.\A\tests' -v
```

将选定 A 包 hash 写入总装 manifest；原 A raw 只读。若有人基于不同 A run 开发，先做 ID/候选集合迁移并记录差异，不直接混包。以后增量调查必须是新的总装输入快照，本轮无需因 OpenAlex 未配置而等待。

## 3. 哪些接口接在一起

| 上游 → 下游 | 实际连接 | 下游必须检查 |
|---|---|---|
| A → B | handoff.candidates + representatives + citing_works | 三类 ID 有效；全文线索不当下载成功 |
| A + B → C | A candidate 与 B candidate_status、contexts、documents 联接 | context 属于正确候选/文档/目标；quote/span/page 可回查 |
| C → D | evidence、candidate_assessments、identity_evidence、decision_requests | active 与 superseded 分开；每候选一条当前 assessment |
| D → B tool → C resume | expand_context/find_alternate_version 请求 → ToolResult + B1 → C1 | 请求 ID、动作一致；B1 为累计完整包；保留 B0/C0 |
| D → C identity tool → C resume | verify_author_identity 请求 → 身份工具包 + ToolResult → C1 | 权威来源、人物消歧、C1 导入来源文件 |
| A/B/C → D 最终导出 | 原始来源、有效证据、统计和 trace → claims/report/CSV/JSON | 计数单位正确；强主张逐条绑定证据；原始与人工审核版分开 |

字段、枚举、类型和资源路径定义均查公共契约：A §2，B §3，C §4，补查 §5，CLI §6，主张/统计 §7，验收 §8。任务书不能创建另一套类似但不同的 `paper_id/claim_status` 替代字段。

## 4. 组装前的各自本地验收

1. 四个人先在**各自环境**运行回归；记录日志和依赖锁，A 不因总装被改动。
2. B 用真实 A + 小量真实文档交首包，跑 validate，人工核对 6–10 条语境的位置和目标归属；失败项有状态。
3. C 先跑 fixture 契约回归，再换正式 B 包；全候选有 assessment，真实语境标签由两人校准；缺正文不造标签。
4. D 先跑 fixture 总装/工具循环，正式模式拒绝 synthetic_fixture/mixed；再替换正式 B/C 包。
5. 如果 B 的路径、C 的字段、CLI 与公共契约不一致，由该模块提供 adapter 或修正并回归；不要让最后一个人临时猜字段。兼容变更写进接口版本与进度 §6。

本地并行不等于“交付日才第一次接线”。建议第一版小包即做 A→B→C→D 冒烟，正式评测前再锁版本。

## 5. 标准组装流程

以下 B/C/D 命令是**约定的待实现入口**。各人必须按任务书实现，再在实施进度 §6 填自己的实际环境与参数；当前不要把示例当已可运行代码。

### 5.1 设置总装配置

D 负责 `D/configs/assembly.example.json`，再复制成实际配置。配置文件相对路径按**配置文件父目录**解析；不是按某人启动命令的位置猜路径。示例结构（若保存于 D/configs，路径如下）：

```json
{
  "schema_version": "1.0.0",
  "mode": "assemble_existing",
  "a_handoff": "../../A/runs/lin_zhouhan_final/raw/handoff.json",
  "a_coverage": "../../A/runs/lin_zhouhan_final/raw/coverage.json",
  "a_trace": "../../A/runs/lin_zhouhan_final/raw/trace.jsonl",
  "b": {
    "python_exe": "../../B/.venv/Scripts/python.exe",
    "cwd": "../../B",
    "config": "../../B/configs/default.json",
    "initial_package": "../../B/runs/b_final"
  },
  "c": {
    "python_exe": "../../C/.venv/Scripts/python.exe",
    "cwd": "../../C",
    "config": "../../C/configs/default.json",
    "initial_package": "../../C/runs/c_final"
  },
  "budgets": {
    "max_tool_calls": 40,
    "max_extra_actions_per_candidate": 2,
    "max_alternate_versions_per_work": 2,
    "max_model_tokens": 500000,
    "max_cost": null,
    "cost_currency": "CNY",
    "max_seconds": 3600
  },
  "offline": false,
  "allow_fixture": false,
  "report": {"format": "html", "language": "zh-CN", "include_reviewed": true}
}
```

数值是起步配置例子，不是成本报价或效果保证；按真实 pilot 调整，费用未定不能伪填实际花费。b_final/c_final 是未来各人应在进度中指定的路径，不代表现在已经存在。

execute_pipeline 模式改由 D 运行 B/C 生成初包；assemble_existing 使用已交包。每个子进程调用用其 python_exe/cwd，显式传入绝对输入路径，避免相对路径跨 cwd 失效。

### 5.2 校验并导入初包

在 NLP 根目录，未来可运行：

```powershell
& '.\B\.venv\Scripts\python.exe' -m module_b validate --a-handoff '.\A\runs\lin_zhouhan_final\raw\handoff.json' --package '.\B\runs\b_final'
& '.\C\.venv\Scripts\python.exe' -m module_c validate --a-handoff '.\A\runs\lin_zhouhan_final\raw\handoff.json' --b-package '.\B\runs\b_final' --package '.\C\runs\c_final'
& '.\D\.venv\Scripts\python.exe' -m module_d run --config '.\D\configs\assembly.local.json' --out '.\assembly_runs\lin_case_001'
```

命令例子要求 B/C 的项目已在各自环境安装，使从 NLP 根目录也可 `-m` 找到模块。D 复制或索引整体包进入 stages，并写实际 stage index；原始作者目录下的数据不能被 D 覆盖。

### 5.3 处理补查：C0 → ToolResult → C1

1. 读 C0 的 pending request，校验 candidate/context/evidence 引用和动作参数。
2. 已有同 request_id 的 ToolResult 则复用；否则先检查全局/候选预算。
3. B 动作调用公共契约的 B tool CLI，输入 B0，输出新累计 B1；身份动作调用 C tool，输出身份工具包。
4. D 写结果文件，包含 request_id、status、output_package_path、result_refs 和耗时；无正文/找不到身份也写失败，不造 succeeded。
5. 调 C resume，传 A、当前 B、上一个 C、ToolResult 和 config，输出 C1。
6. 校验 C1 active_evidence_ids 与 candidate_assessments；仅当前有效证据进入报告。请求失败/无新证据/预算耗尽时也让 C 恢复并 final，保留未知。
7. 保存状态、已处理 request IDs、累计账本和所有阶段路径，运行中断后从最近已验证阶段恢复，不重复花费。

不要只手动先跑扩读再把结果拼到报告，必须保留“中间观察 → 请求 → 工具结果 → 判断变化/停止”的链。真实闭环即使最后结论是“不足以判断”也有价值，不强制演成成功正向案例。

### 5.4 生成主张与报告

按公共契约 §7 做机械准入与有依据的措辞。每条主要主张都有 evidence IDs，重要身份另有 identity_evidence IDs；引文主体默认是论文/团队，不把共同作者写成个人显性评价。

必须同时输出：

- 原始中文调研报告 HTML/PDF、当前有效证据 JSONL/CSV、claims 与 validation 结果。
- 覆盖漏斗、排除理由、未知分布、代表性补查与停止事件、模型/依赖/prompt/配置。
- 有人工修订时另出 reviewed 和逐条改动理由，raw 不改；未做人工复核不能假标通过。
- 课程设计报告 6–8 页、课堂 PPT 和 6 分钟演示材料由全组分段提供，D 统一整合。

### 5.5 纯离线与移动目录复现

未来执行 `module_d run ... --offline` 与 `module_d validate`。离线模式所有子模块禁止网络和远程模型；仅凭最终报告能打开不等于系统离线可复现。

把总装包和允许分发的缓存复制到新目录/第二台机器，重新校验来源、相对资源路径、hash、当前有效证据与统计。无法分发全文或缺少模型响应缓存的限制写清楚；不得在演示中偷偷联网再称离线。

## 6. 总装放行清单

| 检查 | 放行要求 |
|---|---|
| 版本 | A/B/C/D 的 schema、代码、配置和输入 hash 已登记；没有随意覆盖 A ID |
| 候选完整性 | A 当前 60 候选在 B/C 各有一条当前状态；未查、缺正文、过滤分开 |
| 原文回查 | 抽取和短引索引合法，主要结论能回到所读版本/页/段；有人工代表样例核验 |
| 引用判断 | 数据复用不等于方法；背景不算赞誉；混合/负面条件不丢；未知不算不存在 |
| 重要作者 | 人物与头衔有来源，历史时间不乱用；署名与个人表态分开 |
| 补查链 | 至少一个真实证据触发链可回放；请求、结果、更新/停止一一对应 |
| 计数 | 多处、多版本、修正前后不重复加独立支持；总体作品数与边数分开 |
| 数据性质 | 正式输入/结果均 real；fixture 与 mixed 没有流入真实报告 |
| 回归 | A 既有回归不退化；B01–12、C01–12、D01–13 适用项通过，未通过项有披露 |
| 评测 | 人工金标与模型输出分开；开发测试按引用论文分组；小样本实报分母；对照额外成本单列 |
| 原始性 | raw 原样留存，reviewed 变更有理由、审核人和时间 |
| 发布 | 无 key/凭据，资源路径可搬运，命令可复制，四类提交材料齐备 |

缺正文或没有找到重要学者正向引用，不能靠伪造或手动润色“放行”；可以公开缩范围和未知，同时满足真实运行与证据边界。核心引用链/契约断裂则不能当已完成总装。

## 7. 发现问题找谁修

| 问题 | 责任人与处理 |
|---|---|
| 选错老师/候选引用方向/作品 ID 或去重错误 | A；新快照或映射，不能让 C 猜原始 ID |
| 下载/版本/书目-callout/页码/规范文本错 | B；修解析与来源，新 B 包并跑相关回归 |
| 资源误判方法/正负方向/作者头衔/动作无依据 | C；修规则/prompt/身份依据，保留原始误判并重跑 |
| CLI、路径、预算循环、报告越界、计数、fixture 混入 | D；修 adapter/调度/校验/模板，并复验原包完整性 |
| 人工意见或标签边界分歧 | C 维护规范，双人复核并保留裁决；最终材料说明人工参与 |

所有修复在对应 `IMPLEMENTATION_STATUS.md` §4 更新测试证据、§6 更新组装方式、§7 更新限制。最后组装人员只认已经登记且能校验的版本。
