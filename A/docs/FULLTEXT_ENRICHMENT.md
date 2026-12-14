# A · 补全全文地址

[固定交接文件](../runs/lin_zhouhan_sources_20261210/handoff.json)已经可以直接交给 B。以下命令用于说明来源、复现补全过程。请在仓库根目录执行，使用[已安装 A 的环境](../README.md)。

## 用随仓库提供的响应离线重建

```powershell
python -m discovery.cli enrich --handoff A/runs/lin_zhouhan_final/raw/handoff.json --out A/work/enriched01 --cache A/runs/lin_zhouhan_sources_20261210/sources --catalog A/configs/fulltext_sources.json --offline
```

预期 `before_with_urls=38`、`after_with_urls=52`、`added_urls=22`、`network_calls=0`。切换到新输出目录、去掉 `--catalog A/configs/fulltext_sources.json`，自动来源可覆盖 49 篇。新输出的 `run_id` 随目录名变化。验证历史 B 包时始终传入固定交接文件。

## 如何判断地址属于同一篇论文

1. 原始 Semantic Scholar 数据中，60 篇里有 22 篇缺下载线索。DOI 可以标识作品，单凭它无法确定全文是否开放。
2. [fulltext.py](../src/discovery/fulltext.py) 按 DOI 查询 OpenAlex，缺地址时再查 Crossref。仅在 DOI 与规范化题名都一致时采纳相应地址，保留候选、作品 ID 与原有来源。
3. [fulltext_sources.json](../configs/fulltext_sources.json) 为 ART、Token-Mixer 和 OpenSQL 提供人工查到的来源。另一个 [public_sources_reviewed.json](../configs/public_sources_reviewed.json) 供 D 的 `--public-sources` 使用，二者入口不同。
4. [versions.py](../src/discovery/versions.py) 为后续公开版本检索提供候选。具体版本、文件完整性、可读性、引用原句由 B 核验。

## 更新地址

```powershell
python -m discovery.cli enrich --handoff A/runs/lin_zhouhan_final/raw/handoff.json --out A/work/enriched02 --cache A/cache/fulltext02 --catalog A/configs/fulltext_sources.json
```

联网响应会随服务变化。审查 `source_audit.json` 的匹配与失败、`summary.json` 的数量和 `manifest.json` 的输入输出指纹。`sources/` 留存实际使用的响应。离线缺失会记录错误，不能据此断言网上没有其他版本。保留既有快照，新的调查写入新目录。

早期 B/C 对照见[12 月 10 日记录](../../INTEGRATION_20261210.md)，当前联调见[总装手册](../../FINAL_ASSEMBLY.md)。
