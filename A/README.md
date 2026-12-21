# A · 确认学者、筛代表作、找后续引用

A 从学者主页和文献数据库筛出代表作，再列出可能引用它们的论文。B 根据这张清单找全文、定位原句，C 判断作者怎样使用和评价原作，D 生成调查报告。

**接入 B 请使用[补全来源后的 handoff.json](runs/lin_zhouhan_sources_20261210/handoff.json)**。文件已随 Git 提供，含 2 篇代表作、60 条候选关系、作品标识和来源，52 篇有全文地址线索。文件里没有论文全文。名称带 `final` 的目录保存的是补全前的发现记录。

[验收状态](IMPLEMENTATION_STATUS.md) · [字段与交接](docs/HANDOFF.md) · [来源补全](docs/FULLTEXT_ENRICHMENT.md) · [依赖与调研依据](docs/REFERENCES.md)

## 直接使用固定输入

在仓库根目录执行。第一条只用 Python 标准库，核对文件指纹。其余命令请先按[项目说明](../README.md)安装联调依赖，单独开发 A 也可用 `python -m pip install -e ./A`。

```powershell
python D/baseline.py
python -m discovery.cli validate A/runs/lin_zhouhan_sources_20261210/handoff.json
python -m unittest discover -s A/tests -v
```

预期输出含 `Targets 2 candidates 60` 和 `VALID: 2 representatives, 60 edges`。前者检查字节一致，后者检查结构和对象间引用。验证完成即可用 [B 的冷启动命令](../B/README.md)或 [D 的离线回放](../D/README.md)。

## 重放最初的学者发现

只需仓库内的元数据缓存，无需模型、密钥或组内离线包。输出目录使用新名字。

```powershell
python -m discovery.cli run --spec A/runs/lin_zhouhan_final/input.json --out A/work/discovery01 --cache A/runs/lin_zhouhan_final/replay_cache --offline
python A/scripts/verify_replay.py A/runs/lin_zhouhan_final A/work/discovery01 --out A/work/check01.json
```

这一步核对原始 60 条边和 38 篇有地址的作品。检查脚本比较业务内容及覆盖统计，允许运行 ID 和缓存标记不同，并检查网络请求为 0。可查看[当时的发现报告](runs/lin_zhouhan_final/raw/discovery_report.html)。要复现补全后的 52 篇，接着按[来源补全说明](docs/FULLTEXT_ENRICHMENT.md)操作。

## 发起新的在线发现

`fix/d-online-investigation` 增加有限的在线来源恢复。自动模式在 S2 引文获取失败时，按 DOI 和题名核对 OpenAlex 的同一目标论文，再切换到它的引文列表；候选保留实际数据源及目标 ID。切换后使用同一来源的作者 ID 排除自引。显式选择 `s2` 时继续使用指定来源。

OpenAlex 游标分页返回 401 且没有配置密钥时，最多切换一次为普通页码分页，适用扫描范围为前 10,000 条。每次分页继续受输入中的 `max_citing_scan`、`max_requests`、`max_seconds` 限制。分页类型写入覆盖记录，成功切换的来源错误标注 `resolved_by`。离线可重放已保存的普通分页响应。接口规则见 [OpenAlex 分页说明](https://help.openalex.org/api/paging/)。

```powershell
python -m discovery.cli run --spec A/configs/lin_zhouhan.json --out A/work/discovery02 --cache A/cache/snapshot02 --env-file A/.env
```

- `run` 可选用 [A/.env.example](.env.example) 中的 `OPENALEX_API_KEY`、`S2_API_KEY`。在本机创建 `A/.env` 或设置环境变量。没有文件也可运行，匿名接口可能限流。模型密钥由 D 单独配置。
- `provider=auto` 在有 OpenAlex 密钥时优先用 OpenAlex，否则优先用 Semantic Scholar。切换来源会改变检索结果。`--cache` 指向新目录才是全新采集，使用旧目录会复用响应。
- 退出码 2 表明任务部分完成或失败。先看输出下的 `raw/coverage.json` 和 `raw/trace.jsonl`。成功表示达到配置目标，分页是否到底另看 `complete`。
- [吴小宝配置](configs/wu_xiaobao.json)可用于另一位学者，尚未完成与林洲汉案例同等范围的验收。完整在线总装还需要 B 的解析服务和 D 的模型配置。

## 筛选的依据

1. 由主页、机构和作者 ID 等交叉确认身份。同名或只有相似题名时保留歧义。
2. 从发表池选取主页可佐证、符合年份和主题范围的作品。先选范围内高被引作品，再选近期且主题不同的高被引作品。
3. 本例每篇至多扫描 300 条后续引用。按时间、共享作者 ID 和强标识去重等规则筛选，从已取回的池中每篇选 30 条，包含高被引、近期和固定种子抽样各 10 条。记录同名作者、时间不确定和版本冲突。
4. `fulltext.py` 用 DOI 和题名补地址。`versions.py` 参与公开替代版本查找。`contributions.py` 为总装提供代表作贡献与原文对照能力。贡献证据和 B 的引用语境要一起交给 C，不能仅凭相似主题推断采用。

固定输入与新实验分开保存。开发输出放 `A/work/`，不得提交密钥、回放目录、个人标注或授权材料。
