# A · 实现与验收状态

## 2026-12-21 有限状态补查

`discovery.recovery` 已加入逐篇有限状态流程，默认 24 次抓取适配器调用、12 次正文获取、同一临时失败重试 1 次，300 秒后不再启动新动作。底层网络重试、重定向和请求超时单独控制。流程、接口与各停止原因见 README。

新增 13 个状态机回归，A 当前共 36 项通过。覆盖访问拒绝切源、附件循环、身份冲突、历史版本、各层预算及技术错误分类。D/B 的正式接线位于 `fix/d-online-investigation`；额外集成测试从 D 入口验证拒绝访问后转公开来源、跟随 PDF 附件及全局预算停止。

两批保存响应的配对回放中，26 条待补查记录均找回 2 条，适配器调用 256→257；19 条均找回 4 条，调用 200→180。两批没有新增或丢失成功项。以上是本地缓存适配器调用，外部请求为 0；不代表实时请求或费用改善，也未证明全文覆盖率提升。原有临时网络失败未保存正文，因此回放仍有缓存缺失，不能据此判断论文没有公开版本。额外的 B 分支 S2 DOI、HAL 等搜源尚未接入。

## 2026-12-21 在线恢复修复

修复分支 `fix/d-online-investigation` 新增 OpenAlex 游标 401 到普通分页的单次恢复，普通分页限制在前 10,000 条并继续受扫描量、请求数和时间预算控制。自动模式在 S2 引文列表失败时，可按目标 DOI、题名核对后转到 OpenAlex，并使用对应来源的作者 ID 处理自引。成功切换的失败记录保留 `resolved_by`，完整结果可以记为完成。

`python -m unittest discover -s A/tests -v` 共 23 项通过。新增四项回归覆盖在线和离线分页、最大深度和认证错误、成功来源切换状态、跨来源引文与自引排除。真实网页新建调查复测中，S2 返回 429 后已通过 OpenAlex 普通分页取得 60 篇候选，A 以 12 次网络请求、22.47 秒完成。后续全文和模型结果由 D 继续验收。

对应 [phase3-20261214](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/tree/phase3-20261214) 的运行代码。主干接入点是[来源补全快照](runs/lin_zhouhan_sources_20261210/handoff.json)。下方将发现、补地址、实际获取和人工评测分开记录。

## 1. 已完成

`discovery.cli` 支持 `run`、`validate`、`enrich` 和 `schemas`。发现阶段保留身份匹配、筛选、去重与来源记录，可从缓存回放。补地址保留原候选和作品 ID。总装可调用候选排序、替代版本检索和代表作贡献提取。

## 2. 固定样本结果

| 环节 | 林洲汉案例 | 可核查记录 |
|---|---|---|
| 学者与代表作 | 52 条发表记录中 6 条满足范围，选出结构化自注意力句嵌入和 RASAT | [筛选决策](runs/lin_zhouhan_final/raw/selection_decisions.jsonl) |
| 后续引用 | 两篇分别取回 300、177 条，排除 12 条时间不确定记录，从 465 条中各选 30 条 | [过滤记录](runs/lin_zhouhan_final/raw/citation_filter_audit.jsonl) |
| 发现与补全 | 38 篇有地址，自动补到 49 篇，再用核对过的目录补 3 篇，合计 52/60 | [补全汇总](runs/lin_zhouhan_sources_20261210/summary.json)及[逐篇审计](runs/lin_zhouhan_sources_20261210/source_audit.json) |
| 下游结果 | 固定候选公开冷启动初步解析 40 篇。另一次保存的调查包定位 41 篇，得到 59 条有效语境 | [B 的统计范围](../B/IMPLEMENTATION_STATUS.md) |

两个“52”分别指发表记录和候选论文，分母不同。补全汇总里的 `added_urls=22` 是新增网址数，获得线索的论文净增 14 篇。

## 3. 真实决策与限制

第一篇取满 300 条即停，第二篇 177 条已到分页末尾。候选来自可见样本，不能据此推算整张引文图的正向比例。ART、Token-Mixer、OpenSQL 的补充地址来自显式核对的目录，换学者需重新找来源。

## 4. 测试与复现

[README](README.md)列出校验、离线发现和在线命令。主干 `A/tests` 共 19 项通过。原始发现离线回放网络请求 0，交接内容和覆盖统计一致。整条调查需另备 D 所述的完整包。旧版任务和初次联网细节见[原始进度记录](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/blob/phase3-20261214/A/IMPLEMENTATION_STATUS.md)。

## 5. 依赖和来源

见 [pyproject.toml](pyproject.toml)、[锁定依赖](requirements.lock)和[初始调研记录](docs/REFERENCES.md)。Semantic Scholar 提供本次作者和引文快照。OpenAlex、Crossref 还用于地址补全。外部元数据服务与 D 的语义模型服务分开配置。

## 6. 交接与评测分工

B 用固定交接文件。C 在 D 的编排下查两侧原文并核验引用作者。A 牵头组织独立评测，A、B 各自盲标同一半，C、D 各自盲标另一半，分歧交另一组裁决，D 汇总指标。A/C 专审 7 条公开影响结论，B 与有权限的组员仅在本机复核 11 条授权语境。

## 7. 尚待验收

- [#3 协作基线](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues/3) 的[验证工具](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/tree/feat/a-benchmark/A)和 [#10 独立评测](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues/10) 的[盲标与辅助核验工具](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/tree/feat/a-evaluation/A)位于开发分支。请在对应分支查看用法，主干命令不依赖这些脚本。
- 开发分支已准备 40 篇各 1 段的独立样本。其他组员的复跑回执、独立双标与裁决仍需完成。旧 20 条可比标注、8 条争议样本和 7 条专项复核存在交集，均不进入独立评测分母。
