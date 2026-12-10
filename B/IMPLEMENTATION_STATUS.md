# B 模块实施进度

状态：IMPLEMENTED / REAL_RUN_PARTIAL / INITIAL_HUMAN_REVIEW_RECORDED。2026-12-08 实际运行；首批 3 条由刘怡博核验，带已知限制交付。

## 1. 已完成内容

实现 run/tool/validate CLI、PDF 获取、SHA-256 缓存、GROBID TEI 解析、规范正文、DOI/标题加作者书目匹配、正文 callout 关联、物理页范围、失败状态、累计扩读与备用版本排除、请求幂等和验证器。未修改 A/C/D 或公共契约。

## 2. 真实运行数字

A run=lin_zhouhan_final；输入 SHA-256=0affb1767969eb9061d595d187a241fe60c3b24846d725d2f20f71753c3b60c9。
60 个候选各一条状态；30 篇独立论文取得并解析；27 条候选边 context_ready，41 条真实语境，覆盖两篇代表作。30 条 fulltext_missing，2 条 citation_not_found，1 条 context_unresolved。
这是规则定位结果，不是正向评价或人工通读。fixture 另行运行并标记 synthetic_fixture。
精确来源、hash、原文和待审队列见 verification/real_run_summary.json。

## 3. 实际过程中的证据触发动作

真实请求 verification/expand_request.json 将首条段落扩到章节，产生新 context，保留 parent_context_id 和所有旧资源。累计包 runs/b_expanded。重复请求重放没有增加语境。备用版本排除和失败保留已通过合成测试，未声称取得额外真实版本。

## 4. 测试与复现

在 B 目录：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe verification/check_delivery.py
```

结果见 verification/regression.log 和 delivery_checks.json。真实包和离线包验证无错误；禁用 requests GET/POST 后重跑返回契约规定的 2，覆盖数字和 context ID 一致。整包复制到 C 盘临时目录后验证无错误。真实扩读及幂等请求返回 0。
B01–B03、B05–B12 核心自动断言已覆盖；B04 合成跨页通过，三篇真实页面由 agent 视觉抽查，首批 3 条由刘怡博确认页码及参考文献，结果见 reviewed/review_changes.jsonl。此抽查不涵盖全部语境或所有双栏/跨页情形。单测不能替代真实版面验收。

## 5. 开源使用

GROBID Docker 镜像实际为 grobid/grobid:0.9.1-full，容器 nlp-grobid，Apache-2.0；通过 HTTP processFulltextDocument 调用。Python 使用 requests（Apache-2.0）、lxml（BSD）、PyMuPDF（AGPL/商业双许可）；安装版本见依赖锁。未使用 LLM 改写原文或生成语义标签。

## 6. 待人工与其他模块接续

### 6.1 组装出口索引

推荐本地包 B/runs/b_offline（包含修正后的段落物理页聚合）；初始包 B/runs/b_initial；扩读包 B/runs/b_expanded。接口版本 1.0.0。manifest hash 见 verification/real_run_summary.json；完整文件 hash 在包 manifest 内。
Python 3.12，cwd=B，解释器 .venv/Scripts/python.exe，配置 configs/default.json，锁 requirements.lock.txt。
包内 raw/documents.jsonl、contexts.jsonl、candidate_status.jsonl、acquisition_attempts.jsonl、coverage.json 为组装出口。

```powershell
# 输出目录必须不存在
.\.venv\Scripts\python.exe -m module_b run --a-handoff ../A/runs/lin_zhouhan_final/raw/handoff.json --config configs/default.json --out runs/b_new
.\.venv\Scripts\python.exe -m module_b run --a-handoff ../A/runs/lin_zhouhan_final/raw/handoff.json --config configs/default.json --out runs/b_new_offline --offline
.\.venv\Scripts\python.exe -m module_b validate --a-handoff ../A/runs/lin_zhouhan_final/raw/handoff.json --package runs/b_offline
.\.venv\Scripts\python.exe -m module_b tool --a-handoff ../A/runs/lin_zhouhan_final/raw/handoff.json --package runs/b_offline --request verification/expand_request.json --out runs/b_new_expanded --offline
```

### 6.2 C/D 接入方式

以 manifest 为入口，退出码 2 仍有可消费数据。工具输出 tool_result.json，其 output_package_path 为点号，相对该文件父目录解析。新包是累计快照，D 无需合并，旧 ID 保留。无新增上下文时返回 failed/no_additional_context。
全文包和缓存保留本地，不提交 Git；C/D 需要另外复制整个包。Git 仅交代码、配置、测试和紧凑审计记录。不能声称克隆 Git 即有 PDF。验证与扩读无需原缓存；重新获取和换版本需要缓存或网络。跨盘无法表达缓存相对路径时将使用包内新缓存目录。

### 6.3 待人工事项

刘怡博已在本聊天核验首批 3 条：样本0原文、页码与书目一致；样本1接受多出一段的上下文，页码与书目一致；样本2原文、页码与书目一致，但存在上标显示失真。记录在 reviewed/review_changes.jsonl，raw 不改。其余 38 条尚未逐条人工核验。C/D 引用数学符号时应回查 PDF；不能把整段的所有陈述归给一个目标引用。

## 7. 已知限制

只支持 PDF，HTML 或登录页明确拒绝。公开版本补找限 A URL 及其 arXiv 标识，未做标题搜索。GROBID 的公式、空格、断词和双栏顺序可能失真；quote 始终直接取规范文本切片，不做二次改写。未输出 bbox，使用段落/标记坐标页范围。B 不判断用途、情感或身份。全文缺失和未定位不能解释为无影响。

人工抽查已知限制：样本1额外保留一段上下文，样本2存在 S² 到 S_2 的符号显示差异。为保持 offset 与原始产物可审计，未手工改写 canonical text 或 raw quote。

## 2026-12-10 新来源与 Windows 接续验收

新增配置 configs/enriched.json 和 verification/verify_enriched_handoff.py；原处理代码保持不变。推荐本机新包 runs/bc_offline_20261210/b_offline，来自补全后的 A 输入。36 篇取得并解析、33 条候选定位、48 条语境；24 条缺全文、2 条 context_unresolved、1 条 citation_not_found。GROBID 0.9.1-crf，与此前 full 版区分。10 项回归通过，B/C 离线验证与一次真实扩读/恢复通过；不代表语义核查正确。产物仍在本地且被 runs/ 忽略，协作者需复制完整包。详见根目录 INTEGRATION_20261210.md 和 verification/enrichment_20261210.json。


## 2026-12-10 按错误分流恢复

新增 recovery 模块、默认配置开关和 docs/RECOVERY.md。最新本机推荐包改为 runs/bc_recovery_offline_20261210/b_offline：40 篇全文、37 条定位、54 条语境。独立 PDF-only 同缓存对照为 38/35，XML 兜底再增加两篇；历史前一轮为 36/33。20 条仍缺全文，保留具体诊断及停止原因。17 项 B 回归、17 项 C 回归及离线集成通过；C 语义仍未知。紧凑记录 verification/recovery_20261210.json，完整情况见根目录 INTEGRATION_20261210.md 的第二轮章节。
