# 全文来源补全与离线接续

原始 A 的 60 个候选都保留了作品身份和来源，22 个缺少的是可供 B 尝试的全文下载地址。原实现只读取 Semantic Scholar 的 openAccessPdf 和 ArXiv 字段；DOI 本身是文献标识，不等于可下载 PDF。

新增 `discovery.fulltext` 使用现有 Transport 的预算、缓存、来源时间和 hash：按 DOI 查询 OpenAlex locations；没有全文地址时再查 Crossref 的 PDF link。DOI 和规范化题名都相符才接受位置。拒绝元数据冲突，不替换候选、不改作品 ID、不以高可获得性样本替换失败论文。Crossref 链接也可能受访问限制，只有 B 实际下载和解析才算成功。

从仓库根目录，以安装了 A 依赖的 Python 执行：

```powershell
python -m discovery.cli enrich --handoff A/runs/lin_zhouhan_final/raw/handoff.json --out A/runs/my_enriched_snapshot --cache A/cache/fulltext_locations
```

需先安装 A，或设置 `$env:PYTHONPATH="$PWD/A/src"`。输出目录必须是新目录。`--offline` 只读取缓存；没有匹配缓存则保留失败记录，不调用网络。原始 A 包不覆盖。

新快照包含 handoff.json、逐作品 source_audit.json、summary.json、输入/输出 hash manifest.json 和 sources/ 原始元数据响应。URL 仍是线索，不是经过全文确认的正向影响证据。来源响应缓存可复制回指定 cache 目录复验。

对官方元数据仍找不到的三项，另提供 `configs/fulltext_sources.json` 作为显式核对过的来源目录。通过网页检索找到 ART 作者团队 PDF、Token-Mixer 作者版、OpenSQL 出版社/作者版，原文题名和 DOI 已核对；这属于本次人工辅助来源调研，不冒充程序自动搜索。传入 `--catalog A/configs/fulltext_sources.json` 可重用。目录及其 hash 随快照保留，其他老师需要新的来源发现，不能只依赖此案例目录。自动 API 补全与目录补充的效果在验收记录中分别报告。

2026-12-10 的 B/C 接续路径和实测结果以根目录 `INTEGRATION_20261210.md` 为准。B/C 的正式输出被各自 .gitignore 排除，保留在本机，不因源码推送而自动共享。完整 B 包的 assets/ 和 manifest 必须一起交给下游；不能只给引用文本或摘要。

采用的是 OpenAlex 与 Crossref 官方元数据接口，没有安装或复现额外研究框架。接口资料：https://developers.openalex.org/ 、https://www.crossref.org/documentation/retrieve-metadata/rest-api/ 。
