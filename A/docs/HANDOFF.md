# 交给 B／C／D 的接口（schema 1.0.0）

**当前交接文件为 [lin_zhouhan_sources_20261210/handoff.json](../runs/lin_zhouhan_sources_20261210/handoff.json)。** 从仓库根目录运行 `python D/baseline.py` 核对版本。它保留原候选 ID 并补充全文地址。B 的包校验按文件 SHA-256 匹配，上游文件即使有相同的 60 个候选，也不能随意替换。

## 发现阶段的附表与责任

下表列的是[原始发现目录](../runs/lin_zhouhan_final/raw)内的历史附表。需要补全后的地址时读上方交接文件的 `citing_works` 和[来源审计](../runs/lin_zhouhan_sources_20261210/source_audit.json)。

| 文件 | 内容 | 谁接 |
|---|---|---|
| authors.jsonl | 目标作者身份、匹配原因、来源 | C／D |
| publication_pool.jsonl | 所取回的发表池；不代表每篇都人工确认 | D |
| representatives.jsonl | 已选 2 篇目标作品，含全文线索和来源 | B／C／D |
| citing_works.jsonl | 60 篇候选引用论文的元数据、作者、标识、全文链接 | B／C |
| candidates.jsonl | 目标与后续论文之间的 60 条有方向的图谱边 | B／C／D |
| citation_filter_audit.jsonl | 477 条扫描边的时间、自引、过滤原因 | C／D |
| publication_filter_audit.jsonl | 代表作候选的范围过滤原因 | D |
| selection_decisions.jsonl | 代表作选中规则 | D |
| dedup_review.jsonl | 强标识冲突／同题名未自动合并的复核候选 | B／D |
| scanned_*.jsonl | 所扫描的后续论文，含未入选候选的元数据 | B／D |
| coverage.json | 分母、截断、错误、正文核查数量为 0 | D |
| trace.jsonl | 工具请求、重试、身份补查、筛选与停止记录 | D |
| first10_review_queue.jsonl | 前 10 条候选，需要正文和人工标签 | B／C |
| source_manifest.json | URL、抓取时间、响应 hash、缓存键和获取模式 | D |

`work_id` 是作品标识，优先 DOI，再 arXiv，再 provider ID。此处 DOI 可能是 arXiv DOI，不自动当正式发表 DOI。B 发现正式版时保留本 ID 与 alias 映射，不静默更改候选边。`fulltext_urls` 是获取线索，未测试可下载性；`versions[].status` 为 `not_fetched`。

## B 的最短接法

```python
from pathlib import Path
from discovery.models import Handoff

h = Handoff.model_validate_json(Path('A/runs/lin_zhouhan_sources_20261210/handoff.json').read_text(encoding='utf-8'))
targets = {w.work_id: w for w in h.representatives}
citing = {w.work_id: w for w in h.citing_works}
for edge in h.candidates:
    target, later = targets[edge.target_work_id], citing[edge.citing_work_id]
    # 下载 later.fulltext_urls 的公开版本；记录真实 document_id/hash。
    # 在 later 正文的书目中定位 target，再关联正文引用标记。
```

B 输出 context 时必须带回 `target_work_id`、`citing_work_id` 和实际 `document_id`，不能只返回一段相似文本。同一论文多个位置不重复计为独立支持。

## C 的接法和人工节点

`candidates[].verification_status` 固定为 `graph_edge_only_body_unchecked`，不得直接当正向标签。A 的作者列表帮助 C 主动发现待核验引用者，但没有预设名人白名单。

早期 `first10_review_queue.jsonl` 只记录待查候选。当前 D 根据 B 包和 `active.json` 选取 63 段，C 隔离 4 条链接冲突，对其余 59 条分别判断用途、情感与影响。独立双标和专项复核按 [#10](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues/10) 分开组织。

## D 的接法与工具接口

`discovery.pipeline.run(spec_path, out_dir, cache_dir, offline=False)` 返回 `(manifest, coverage)`。输出目录不可覆盖。`discovery.providers.S2` 和 `OpenAlex` 对外提供 `search_authors(name)`、`author(id)`、`works(author_id, limit)`、`citations(paper_id, limit)`；传入统一 `Transport`，使用 A 自己的请求预算。D 的服务调用上限另计。

同名作者验证见 `identity.match_author`；代表作策略和候选策略分别在 `selection.representatives`、`selection.candidates`。D 不应读取或依赖这些模块的内部状态。

D 在 `D/entry.py` 核对候选、代表作与引用论文的 ID 组合。B 的 `validate` 另查文件与资源哈希。D 直接编排 C 的 `inquiry`、`scholar` 和 B 检索，主流程与早期工具请求的边界见[公共接口](../../INTERFACE_CONTRACT.md)。

覆盖统计中的 `complete` 是该 API 分页是否走到底；`status=completed` 是 A 配置任务完成，二者意义不同。本次自注意力论文只扫描了设定的前 300 条，不能声称查全。`selected_with_fulltext_url` 也不等于成功获取全文。

时间字段用 UTC ISO 8601，展示时可转换成北京时间 UTC+8。调查范围截止日为配置的 2026-12-06，后续运行可另存配置调整。
