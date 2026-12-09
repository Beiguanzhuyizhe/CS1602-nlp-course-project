# 2026-12-10 全文来源与 Windows 接续验收

## 改动与 Git

B 分支已合入 main。后续修复在 fix/fulltext-discovery-windows 开发并验收，再合回 main。C 原 PR 已合入，不重复合并旧分支。未改变 GitHub 协作者名单，提交沿用仓库维护者配置的 Git 身份，无额外共同作者署名。

C 的输出保存原先先建目标目录，再 replace；Windows 不支持用目录替换已有目录。修复为同级独占发布锁＋重命名到不存在的目标目录，保留拒绝覆盖和失败清理。测试文件读取显式 UTF-8。

## A 的问题与修复

原 60 候选中 22 个没有 PDF 线索，但它们有 DOI 和来源记录；不能说没有任何可追溯信息。原 A 只读取 S2 的开放 PDF/arXiv 字段，没有进一步查 DOI 对应的其他位置。

新增 `discovery.cli enrich`，不重新取样，不改候选或作品 ID。DOI 和规范化题名同时匹配后，从 OpenAlex locations 和 Crossref PDF links 补全。缓存、原始响应、逐作品审计和输入/输出 hash 保留；冲突不自动接受。一般 API 流程使有链接的作品由 38 增到 49。

另显式使用 `A/configs/fulltext_sources.json` 中三个经网页检索核对的来源：ART 作者团队版、Token-Mixer 作者版、OpenSQL 出版社/作者版。此目录属于本案例的人工辅助来源调研，不代表系统实现了通用网页搜索。合计有全文线索 52/60，原先 22 条中的 14 条获得线索，仍有 8 条没有线索。

链接不保证可取：Crossref 可能提供受访问限制的地址，Springer 等页面也可能返回 HTML。没有绕过登录或付费访问。

## 实测结果

同一批 60 候选；新增六篇获取成功没有通过替换失败候选实现。

| 指标 | B 组员历史记录 | 本次原 A 输入对照 | 本次补全后输入 |
|---|---:|---:|---:|
| 候选 | 60 | 60 | 60 |
| 有全文线索 | 38 | 38 | 52 |
| 取得并解析的独立作品 | 30 | 30 | 36 |
| 可定位候选 | 27 | 28 | 33 |
| 语境 | 41 | 见对照包 | 48 |

本次使用 Windows、Python 3.12、GROBID `0.9.1-crf`；组员历史用 `0.9.1-full`。因此同时保留历史对比与同环境对照，不能把解析器差异也归因于 A。原输入对照在最终同一缓存基础上允许联网补尝试，结果仍为 30 篇/28 条定位。新输入实际取得 36 篇，离线重跑得到相同覆盖。

六篇新增可用作品：ART、Token-Mixer、A Comparative Study of Attention Mechanisms…、Multimodal market information fusion…、OpenSQL、Analysis of Text-to-SQL Benchmarks…。其中来源目录中的 ART/Token-Mixer/OpenSQL 属人工辅助提示；其余三个成功来自通用 API 补全。新增中五篇原来没有链接，一篇原来有链接但需要替代位置。

新 B 包仍有 24 条全文缺失、2 条 context_unresolved、1 条 citation_not_found。缺全文中 8 条无地址、16 条有地址但获取失败。实际失败包括 HTTP 403、返回 HTML 而非 PDF；完整尝试记录在在线包 acquisition_attempts.jsonl，不把这些情况解释为“没有影响力”。

## C 批量效果与边界

新 B 输入被 C 正常接收。48 条语境的初判全部不足：31 条规则无法确定用途，17 条因并列引用无法确定归属；supported=0，核实身份=0。默认配置使用规则，没有调用在线模型，没有人工金标准确率。

完成一次真实 expand_context → B 新累计包 → C resume → validate，工具成功，C 仍保留不足与待处理动作。此处证明接口和恢复链可运行，不代表语义质量达标。下一步应由 C 组员检查真实错误/未知样例、接入并校准团队模型，结合组内人工标注；不应为了得到正向数字而放宽原文归属要求。D 的全局调度与最终报告仍待实现。

## 本机产物与复现

| 产物 | 项目内路径 |
|---|---|
| 推荐 A 新输入 | A/runs/lin_zhouhan_sources_20261210/handoff.json |
| A 来源审计和原始响应 | 同目录 source_audit.json、manifest.json、sources/ |
| 在线 B 结果与全部失败尝试 | B/runs/b_sources_20261210/ |
| 原输入在线对照 | B/runs/b_original_control_20261210/ |
| 推荐 B 离线接口包 | B/runs/bc_offline_20261210/b_offline/ |
| 初始 C 判断 | B/runs/bc_offline_20261210/c0/ |
| 一次扩读后的 B/C | 同目录 b_expanded/、c1/ |
| 汇总与完整本机检查 | B/runs/bc_offline_20261210/summary.json |
| 随 Git 提交的紧凑结果 | B/verification/enrichment_20261210.json |

B/C 包在本机被 runs/ 忽略，不会随源码 push 自动出现在队友电脑。共享时必须提供完整包及 assets，不能只提供 summary。B 包本身支持原文回查、validate 与扩读；重新执行 B 下载管线还需要对应缓存。本机缓存为 B/cache/enriched_20261210，若要搬机器重跑同一次离线下载，需另行复制缓存并调整配置，不把只读报告称作完整离线复现。

本机已建立 B/.venv（忽略提交）。其他机器按模块依赖说明建立自己的环境。以下从项目根目录执行，验证现有包不需要 Docker 或网络：

```powershell
$env:PYTHONPATH="$PWD/B/src;$PWD/C/src"
$a='A/runs/lin_zhouhan_sources_20261210/handoff.json'
$b='B/runs/bc_offline_20261210/b_offline'
& './B/.venv/Scripts/python.exe' -X utf8 -m module_b validate --a-handoff $a --package $b
& './B/.venv/Scripts/python.exe' -X utf8 -m module_c validate --a-handoff $a --b-package $b --package B/runs/bc_offline_20261210/c0
```

重新执行离线接口对照（新输出目录）：

```powershell
& './B/.venv/Scripts/python.exe' -X utf8 B/verification/verify_enriched_handoff.py --a-handoff $a --config B/configs/enriched.json --out B/runs/bc_offline_new
```

该脚本禁止 requests GET/POST，实际执行原/新 A 输入的 B 离线重跑、C 初判、一次 B 扩读、C 恢复和两模块校验。退出码 2 表示可消费的部分结果，当前缺全文与待补查仍存在，不能标成全量完成。

回归：A 19 项、B 10 项、C 17 项通过。日志在 B/verification 下以 20261210 后缀保存。没有给出语义准确率，也没有宣称新增主要影响力结论已经人工核验。
