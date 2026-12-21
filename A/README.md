# A · 确认学者、筛代表作、找后续引用

A 从学者主页和文献数据库筛出代表作，再列出可能引用它们的论文。B 根据这张清单找全文、定位原句，C 判断作者怎样使用和评价原作，D 生成调查报告。

**接入 B 请使用[补全来源后的 handoff.json](runs/lin_zhouhan_sources_20261210/handoff.json)**。文件已随 Git 提供，含 2 篇代表作、60 条候选关系、作品标识和来源，52 篇有全文地址线索。文件里没有论文全文。名称带 `final` 的目录保存的是补全前的发现记录。

[验收状态](IMPLEMENTATION_STATUS.md) · [字段与交接](docs/HANDOFF.md) · [来源补全](docs/FULLTEXT_ENRICHMENT.md) · [依赖与调研依据](docs/REFERENCES.md)

## 第三阶段 · 共同基线与评测（#3）

原始发现流程见下文。当前固定输入是 [两篇代表作及60条候选](runs/lin_zhouhan_sources_20261210/handoff.json)，版本 `phase3-20261214`。旧版开发样本、争议样本和授权补充全部隔离于新评测。请在仓库根目录运行。

### 新目录复现

使用 Python 3.12。Windows 示例使用新虚拟环境，命令无需激活环境。先从当前分支获得验收脚本。

```powershell
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -e ./A -e ./B -e ./C numpy
& $py D/baseline.py
```

**离线**。有权使用组内原始 `phase3_local.zip` 时，解压到 D/runs/，应有 D/runs/phase3/b/manifest.json。已解压的跳过解压。组员把下方 B 替换为本人角色，输出选新目录。无需模型密钥。核对固定材料后重跑，比较59条有效、4条隔离、原文、身份及统计，并要求新调用数为0。原始压缩包SHA-256应为 `af85605def32fb89d70541d999a08326f83ad3b387fe51b160ab31700eec16e8`。只需将 receipt.json 交回A，避免发送运行目录。local 表示本机自检，不能代替另一位同学的复跑。

```powershell
& $py A/scripts/verify_collaboration.py --reviewer B --bundle D/runs/phase3 --out A/work/check_B
```

**固定候选冷启动**。以下命令会联网，从空目录独立获取公开全文，无需旧包和模型。允许和 --bundle 一起用。回执中的 cold.parsed 统计初步解析，gained 和 lost 列出和本机40篇对照相比新增和丢失的候选ID。passed 检查有没有真实取到文档、记录能否核对，以及所选离线回放是否一致。B的两次冷启动覆盖率按 #4 另验。离线回放不能用于证明实时下载成功。

`fix/d-online-investigation` 增加有限的在线来源恢复。自动模式在 S2 引文获取失败时，按 DOI 和题名核对 OpenAlex 的同一目标论文，再切换到它的引文列表；候选保留实际数据源及目标 ID。切换后使用同一来源的作者 ID 排除自引。显式选择 `s2` 时继续使用指定来源。

OpenAlex 游标分页返回 401 且没有配置密钥时，最多切换一次为普通页码分页，适用扫描范围为前 10,000 条。每次分页继续受输入中的 `max_citing_scan`、`max_requests`、`max_seconds` 限制。分页类型写入覆盖记录，成功切换的来源错误标注 `resolved_by`。离线可重放已保存的普通分页响应。接口规则见 [OpenAlex 分页说明](https://help.openalex.org/api/paging/)。

```powershell
& $py A/scripts/verify_collaboration.py --reviewer B --cold --out A/work/cold_B
```

**从姓名开始的完整冷启动**。先按 B 的说明启动 GROBID。在线模式可能发送公开原文到外部服务。密钥文件只放仓库外，替换示例路径。不会读取 A/.env 中的模型密钥。中断续跑保留相同路径和参数并附加 --resume，避免拿缓存当冷启动。完整流程不保证重建历史时点的文献集合。参数详见 [D 联调手册](../D/README.md)。

```powershell
$env:DEEPSEEK_API_KEY_FILE = "<仓库外的 DeepSeek 密钥文件>"
$env:EMBEDDING_API_KEY_FILE = "<仓库外的 SiliconFlow 密钥文件>"
$env:DEEPSEEK_MODEL = "deepseek-v4-flash"
$env:EMBEDDING_MODEL = "BAAI/bge-m3"
& $py D/investigate.py D/runs/online_b D/runs/online --spec A/runs/lin_zhouhan_final/input.json --mode online --repair-pages
```

**本地授权补充（可选）**。学校或出版社登录只在本人浏览器进行。获授权的PDF用候选ID命名，输入和输出都在仓库外。只允许本机离线解析和人工复核，禁止发送至外部模型、公开报告、盲评包和Git。

```powershell
& $py D/library.py D/runs/phase3/b ../tmp/local_review_new --pdf-dir ../tmp/authorized
```

### 固定独立样本

A 从仓库已扫描的477条记录出发，排除所有旧候选及目标论文、非后续、共享作者或自引不确定的记录，要求有arXiv编号。用DOI、arXiv（统一不同版本）、S2、规范题名和近似题名排除跨集重复。按固定种子和论文对排序，按标题作者及正文参考文献核实，逐篇最多取一段，两篇代表作各20篇。失败与跳过记录保存在 screening.json。抽样前不看预测或人工答案。仅覆盖可取得、可定位的公开预印本，不能外推至完整引文图。

评测负责人持有 freeze.json。其他人只接收相应盲标页，开发请继续用原60篇。下方示例从冻结记录重建原始语境，缺少缓存时显式添加 --online 才访问公开PDF。来源更新、哈希或位置变化会报错，不能偷换样本。首次建立新版本才允许省略 --freeze，换新版本需在实验中单列分母。缓存、锁文件、推理输出和个人标注都放在仓库外。

```powershell
& $py A/scripts/build_holdout.py --bundle D/runs/phase3 --cache ../tmp/eval_cache --out ../tmp/rebuilt --freeze ../tmp/freeze.json
& $py D/ablation.py --bundle ../tmp/rebuilt --cache ../tmp/model_cache --preset all --out ../tmp/predictions
```

第二行默认离线，首次预测加 --online，使用上述模型配置。只在评测端运行，完成双人标注前不向标注者展示预测。复现中若有跳过、服务降级、技术失败，逐项报告，不按结果删题。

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

## 有限状态的全文补查

`discovery.recovery.recover` 按失败原因安排下一步，B 通过回调解析正文并校验题名、作者和 DOI，D 保存结果并重新定位引用。每篇论文独立使用 `RecoveryPolicy`：最多 24 次抓取适配器调用（含元数据），其中正文获取最多 12 次，同一临时失败最多重试 1 次，300 秒后不再启动新动作。适配器内部的 HTTP 重试和重定向另计，继续受全局网络预算及单次请求超时控制；正在执行的动作可能超过 300 秒。

```mermaid
flowchart TD
    S[按初始失败安排地址或历史版本] --> G{还有动作、正文及时间预算}
    G -->|否| X[记录停止原因与缺失状态]
    G -->|是| Q{有未访问地址}
    Q -->|否| M{还有未查来源}
    M -->|否| X
    M -->|是| V[查询一个公开来源或历史版本]
    V --> U[地址规范化与去重]
    U --> G
    Q -->|是| F[获取一个正文候选]
    F --> R{结果}
    R -->|临时错误且重试未用尽| T[安排一次重试]
    T --> G
    R -->|拒绝访问、错误论文或解析失败| N[转下一来源]
    N --> G
    R -->|介绍页含附件| U
    R -->|正文| P[B 校验身份与完整性]
    P -->|不通过| N
    P -->|通过| D[保存全文并重新定位引用]
```

所有回边共用原计数器，不重置预算。地址及附件去重，历史版本按版本号保留差异；已有全文但未找到引用时优先找历史版本。默认按 OpenAlex DOI、S2、Crossref DOI、OpenAlex 题名、Crossref 相关版本、arXiv、OpenAIRE 逐源查询，发现地址后立即校验。`providers` 可用于单源查找，原 `discover(work, fetch)` 保持兼容。

`trace` 记录动作、转移和失败类别；`stop_reason` 为 `verified_fulltext`、`step_limit`、`document_limit`、`time_limit`、`global_budget` 或 `sources_exhausted`。拒绝访问、临时错误、身份冲突和缓存缺失是逐步诊断，不等于最终停止原因。总装调用点为 `Investigation.recover → discovery.recovery.recover → module_b.alternates.inspect_version`。

## 筛选的依据

1. 由主页、机构和作者 ID 等交叉确认身份。同名或只有相似题名时保留歧义。
2. 从发表池选取主页可佐证、符合年份和主题范围的作品。先选范围内高被引作品，再选近期且主题不同的高被引作品。
3. 本例每篇至多扫描 300 条后续引用。按时间、共享作者 ID 和强标识去重等规则筛选，从已取回的池中每篇选 30 条，包含高被引、近期和固定种子抽样各 10 条。记录同名作者、时间不确定和版本冲突。
4. `fulltext.py` 用 DOI 和题名补地址。`versions.py` 参与公开替代版本查找。`contributions.py` 为总装提供代表作贡献与原文对照能力。贡献证据和 B 的引用语境要一起交给 C，不能仅凭相似主题推断采用。

固定输入与新实验分开保存。开发输出放 `A/work/`，不得提交密钥、回放目录、个人标注或授权材料。
