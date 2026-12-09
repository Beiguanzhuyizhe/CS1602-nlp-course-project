# C 模块实施进度

当前状态 **已实现，待 B/D 正式集成和组内人工校准**。分支 `feat/c-analysis` 基于 `main` 的 `2f8b2f389faa742b02d72189ae515b2a72b82b7d`，接口 v1.0.0。

## 1. 已完成内容

- `run / tool / resume / validate`。逐候选输出核查状态、用途多标签、评价方向、支持程度、原文短引、动作请求及覆盖。证据可沿 Unicode 字符偏移回到 B 的规范全文和实际 PDF/HTML。
- 默认按保守规则判断，另有可配置的在线 JSON 模型适配和离线录制回放。原响应、提示词、参数和输入指纹在 `raw/model_outputs`，失败原因可回查。不提供密钥也能运行规则入口。
- 从引用论文作者表筛选身份核查对象，按 ACL Fellow 名录存档，使用姓名、机构或 ORCID 消歧。支持扩大语境、查替代版本、查身份与停止四类请求。
- `resume` 保留历史证据和已处理请求，同一候选以 active IDs 汇总。在不同输出目录保留原始快照。生产判断全为机器输出，人工改动由总装流程另行存档。

## 2. 真实运行数字

| 项目 | 实际结果 |
|---|---|
| A | `lin_zhouhan_final`，代表作 2 篇，候选 60 条 |
| B 格式输入 | C 独立制作的 ReFSQL 真实小样，1 篇 PDF、初始 1 处语境、扩阅后累计 2 处语境 |
| C 最终包 | 60 条 assessment，正文用途已核查 1 条，未尝试 59 条 |
| 活跃证据 | 1 条受支持的中性结果比较，对应 1 个独立目标–引用论文对 |
| 身份和决定 | 0 条核实身份，扩读成功 1 次，待处理请求 0 |

A `handoff.json` SHA-256 为 `0affb1767969eb9061d595d187a241fe60c3b24846d725d2f20f71753c3b60c9`。ReFSQL PDF SHA-256 为 `ea74e60dcd3aeafc76e5aa5559f4c5b6dbb3b853fac71a614dc82d3cdb5a7e3d`。C 合成样例接入 13 条候选，17 项回归覆盖 C01–C12、防篡改和 B 交接兼容性。合成数据与真实统计分别保存。

## 3. 实际过程中的证据触发动作

| 阶段 | 记录 |
|---|---|
| 初读 | `C17cbe56e4ca942bb99da`，ReFSQL 第 6 物理页（印刷页 669）表 1 的 RASAT + PICARD 引用行。第 9 物理页（印刷页 672）书目以 arXiv:2205.06983 关联目标 |
| 初始判断 | `CTX_765153585390f6bfebf35a6b` 对应 `EVIDENCE_f6f4e4264de1e0fcc434fe3b`，证据不足、方向未知 |
| 扩读 | `REQ_fe0f9e0c2470e5bf03700b28` 请求扩读同一位置。小样脚本传回表题和完整行列中的比较语境，并记录工具结果 |
| 最终 | `CTX_bcdaff690c38e9fa139d86c4` 对应 `EVIDENCE_8d69d3b7cbe986027a682c29`，`result_comparison / neutral / supported`。初读证据保留在历史记录中，当前只计最终证据 |

本次范围是表 1。论文表 2 另有组合实验，需单独取证后判断其含义。原始来源见 [ACL Anthology 正文](https://aclanthology.org/2023.findings-emnlp.48.pdf#page=6)。

## 4. 测试与复现

`PYTHONPATH=src python -m unittest discover -s tests -v` 在 C 目录通过 17 项，覆盖 C01–C12、正文文件和短引偏移被篡改，以及 B 的换行、组引用和补查返回格式。模型异常、重试、离线回放及身份同名边界走受控样例。真实小样用默认规则，模型调用为 0，未计算对金标的准确率。

已用 `feat/b-fulltext@eb413ad` 的原始 B CLI 和其离线 PDF/TEI 合成样例验证 B → C。B 自身 10 项回归通过；跨模块验证覆盖 Windows 换行、C 触发 B 扩读、备用版本缓存缺失、同 ID 工具重放及 D 停止结果，最终两条样例候选均为 final。该测试使用合成输入。

真实小样复现需额外安装 `pdfplumber==0.11.9`，此依赖仅供小样从 PDF 提取规范文本。仅要运行 C 或重验已有 B/C 包时使用 Python 3.10+ 标准库即可。真实小样检查时渲染了正文表格页、书目页，并核对了正文标记和目标 arXiv ID。

```bash
export PYTHONPATH=src
mkdir -p runs
curl -fL 'https://aclanthology.org/2023.findings-emnlp.48.pdf' -o runs/refsql_source.pdf
python fixtures/real_refsql.py --a-handoff ../A/runs/lin_zhouhan_final/raw/handoff.json --pdf runs/refsql_source.pdf --config configs/default.json --out runs/real_refsql
python -m module_c validate --a-handoff ../A/runs/lin_zhouhan_final/raw/handoff.json --b-package runs/real_refsql/b1 --package runs/real_refsql/c1
```

输出目录必须为新目录，重复演示时更改 `--out`。

## 5. 开源使用

C 正式运行仅使用标准库。真实 ReFSQL 小样使用 `pdfplumber==0.11.9` 输出规范文本及字符位置。默认身份查证使用 ACL 官方名录，当前文本分析基线为本仓库规则实现。通用模型适配使用兼容 JSON 响应格式，可从 `src/module_c/prompt.txt` 检查模型指令。未选定团队模型服务。

## 6. 待人工与其他模块接续

### 6.1 组装出口索引

- C 工作目录 `C`，使用本机 Python 3.10+，配置 `configs/default.json`、依赖见 `requirements.lock`。使用 `PYTHONPATH=src`，或在 C 虚拟环境中安装包。
- 本地真实小样为 `runs/real_refsql/c1`，上游 `runs/real_refsql/b1`，均为接口 v1.0.0。当前 C1 manifest SHA-256 `87aa13abbb919e0398c419facd510b1699cddc38f387872e8a57beeed2b6118c`，B1 manifest SHA-256 `516ceb0d1ca002c40794218e2b0f3ea6458299c7a9ca8c3b9cd9efe943ae5519`。包按 §4 在本地生成，重跑的 run ID、时间和 manifest hash 会变化。
- 小样可用于演示 C 的真实证据链，正式组装需要 B 自身交付的累计全文包。C 输出由 manifest 索引，文件为 `raw/{evidence,candidate_assessments,identity_evidence,decision_requests,trace}.jsonl`、`raw/{state,coverage}.json`、`raw/model_outputs/`。身份工具同目录输出 `tool_result.json`。
- 实际合成回归入口见 [README](README.md)，实际真实 `run / resume` 由 [小样脚本](fixtures/real_refsql.py) 调用。独立的 `tool` 和其他入口见下一节。

### 6.2 D 接入与补查恢复

```bash
export PYTHONPATH=src
python -m module_c run --offline --a-handoff "$A" --b-package "$B0" --config configs/default.json --out "$C0"
python -m module_c tool --offline --a-handoff "$A" --request "$IDENTITY_REQUEST" --config "$IDENTITY_CONFIG" --out "$IDENTITY_PACKAGE"
python -m module_c resume --offline --a-handoff "$A" --b-package "$B_LATEST" --previous-package "$C0" --tool-results "$RESULTS" --config configs/default.json --out "$C1"
python -m module_c validate --a-handoff "$A" --b-package "$B_LATEST" --package "$C1"
```

其中 `$IDENTITY_REQUEST` 是 D 从请求 JSONL 中取出的单条 `verify_author_identity`。`$RESULTS` 是 JSONL，`output_package_path` 始终以这个文件的父目录为基准。将工具输出合并到该文件时，D 需要重计算此相对路径。身份快照由 C1 导入。语境、文档 ID 在 B 累计快照中应保留，C1 的 `active_evidence_ids` 是下游统计入口。只有身份补查时可继续传原 B 包。补查失败、预算耗尽、离线缓存缺失均可落为 final，遇到部分结果保留退出码 2。

B `eb413ad` 的失败或缓存缺失结果可能携带用于记录尝试的累计包，备用版本结果也可能重复列出旧语境。C 接受前者的状态并保留具体错误原因，仅把对应新版本的语境视为新增。D 汇总 JSONL 时仍需根据结果文件位置重算相对路径。B 的 Windows 正文若使用 CRLF 写盘，而偏移按解析器的 LF 计算，C 会在同一文本表示下重新验证所有短引位置。

### 6.3 待人工事项

真实小样已按表 1 和参考文献页目视复核；后续需要组内独立确认 6–10 条真实语境，按 [标注规范](docs/annotation-guide.md) 建立小金标。B 的真实运行摘要已发布，实际推荐包 `B/runs/b_offline` 及其 `assets/` 仍需向 B 组员取得。团队模型配置、真实作者身份复核和 D 总装待接入。本次访问 ACL 名录的连接超时，离线名录处理与消歧由合成快照回归通过。

## 7. 已知限制

默认规则优先覆盖清晰的表述。缺少跨段推理、间接语义或明确归属时容易多报未知，并列引用默认从严。在线模型适配尚未用团队服务做真实质量校准，模型输出的机械核验无法代替语义复核。身份入口仅覆盖 ACL Fellow；没有充分消歧线索时保留未知，其他奖项、院士头衔需扩充可核验来源。真实小样只支持一项比较结论，无法据此评价 60 条候选的总体用途或正向影响。

## 2026-12-10 Windows 兼容修复

输出发布改用同级独占锁预留名称，再重命名到尚不存在的目标目录，避免 Windows 拒绝替换既有目录。保留已有输出拒绝覆盖与失败清理；测试读取显式使用 UTF-8。Windows/Python 3.12 下现有 17 项回归通过；模型服务真实效果仍待校准。

## 2026-12-10 批量 B 输入实测

用新 B 包对全部 60 候选运行默认规则，48 条语境产生 48 条当前证据，但 supported 为 0，仍有待处理动作。真实扩读一次成功，resume 与 validate 通过，语义结论仍不足。不是准确率 0%，也不能称语义效果通过。正式代码未改分类策略、未调用在线模型；首批人工校准和模型配置仍待团队完成。详细路径和统计见根目录 INTEGRATION_20261210.md。
