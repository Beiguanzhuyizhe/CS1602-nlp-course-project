# D · 调查、报告与评测

## 第四阶段 · 运行与回放

在仓库根目录用 Python 3.12 安装 `python -m pip install -e ./A -e ./B -e ./C numpy PyMuPDF`。启动 `python D/serve_dashboard.py --port 8765` 后打开 [本机调查页](http://127.0.0.1:8765/)。公开示例可直接浏览。新调查在连接页分别验证 DeepSeek、硅基流动 BGE-M3 和本机 GROBID，准备就绪后启动。连接凭据不随报告导出。

```powershell
python D/oneclick.py name --scholar 林洲汉 --institution "Shanghai Jiao Tong University" --package D/runs/demo_b --out D/runs/demo
python D/oneclick.py replay-run --source D/runs/demo --out D/runs/demo_replay
python D/serve_dashboard.py --run D/runs/demo_replay --port 8877
```

- 姓名入口自动使用 `--repair-pages` 和 `--evidence-policy`。默认策略 v7，深度 10，D 预算为模型 320 次、向量 450 次、身份源 240 次、网页 650 次、400 万 Token、7,200 秒。A、B 的首次发现和采集另计。第三阶段固定包保留历史配置。
- 可复用已有公开材料和 24 小时内经校验的同配置元数据。姓名命令追加 `--fresh-discovery` 重新取作者和候选池。公开冷启动测试另用 `cold` 和新的空目录。切换数据库或日期可能改变论文集合。
- 中断后网页重试保留已有检查点。命令行可用 `python D/oneclick.py resume --package D/runs/demo_b --out D/runs/demo --cache D/runs/demo/cache --mode online --repair-pages`。保持策略、输入和缓存一致。
- `replay-run` 需要完整公开运行目录以及其引用的 B 包、缓存和发现记录。给出新的空输出目录，检查 `comparison.json` 的 7 项和 `external_calls=0`。仅有展示 ZIP 时可双击 `index.html` 离线浏览，重算需完整本地运行材料。
- `selection.json` 记录选样，`recovery/` 保存补查，`evidence_review_final.json` 记录决策，`claims.json`、`people.json`、`summary.json`、`execution.json` 对应主张、署名、覆盖和配置。`report.html` 用于静态阅读。真实报告浏览器检查可在上方 8877 服务启动后运行 `node D/tests/live.e2e.cjs`，需 Playwright 和 Chromium。

冻结结果为 60 篇候选、57 篇定位、92 处有效语境、1 处隔离、18 对确认影响。详见[验收状态](IMPLEMENTATION_STATUS.md)。下文包含第三阶段原包与联调记录。

固定输入的公开冷启动使用 `python D/cold.py A/runs/lin_zhouhan_sources_20261210/handoff.json D/runs/cold01`。该入口直接导入 A 的版本发现与 B 的下载校验。网页调查在首次解析后另用限步补查。旧包中思考模式的 9,000 Token 重试仅可离线读取。在线截断后至多重试一次，上限 10,000。


[当前结果和未完成事项](IMPLEMENTATION_STATUS.md) · [总装验收](../FINAL_ASSEMBLY.md) · [早期任务书](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/blob/phase3-20261214/D/README.md)

新克隆先按[根目录说明](../README.md)安装依赖。只有 Git 时可跑 `python D/baseline.py`、`python D/doctor.py` 和 `python -m unittest discover -s D -v`。有组内包时优先执行下方「离线复现」。首次采集需准备模型和解析服务。公开流程不需要学校图书馆账号。

## 新环境一键入口

从仓库根目录运行。路径一律相对仓库，不依赖开发机绝对路径。Windows 可用 `powershell -File D/run.ps1`，其他系统可用 `bash D/run.sh`，参数与 `python D/oneclick.py` 相同。

```powershell
python D/doctor.py
python D/oneclick.py check
python D/oneclick.py baseline
python D/oneclick.py replay
python D/oneclick.py resume --package D/runs/phase3/b --out D/runs/replay --cache D/runs/phase3/cache --mode offline
python D/oneclick.py cold --out D/runs/cold01
python D/oneclick.py name --scholar 林洲汉 --institution "Shanghai Jiao Tong University"
python D/oneclick.py online-fixed --out D/runs/online60 --cache D/runs/online60_cache
```

`check` 检查 Python、A/B/C 依赖、固定输入、凭据文件是否可读、GROBID 是否存活，以及 `D/runs/phase3/b/manifest.json` 是否存在。它只报告密钥文件路径是否配置，不打印密钥内容。凭据示例见 [`.env.example`](.env.example)：把 `DEEPSEEK_API_KEY_FILE` 和 `EMBEDDING_API_KEY_FILE` 设为仓库外密钥文件路径。可选 `--env-file` 只读取路径配置。

失败时查看 `ERROR stage=...`。`cache_miss` 表示缓存缺失，调查会中止，不会把该条写成未知结论。缺少离线包、密钥或 GROBID 时，对应子命令会在真正调查前退出。`replay` 需要组内包；`name` 与 `online-fixed` 需要模型密钥。`name` 会先按姓名和机构匹配已有学者配置；没有匹配时必须提供 `--homepage`，不能只凭姓名猜测身份。全新 PDF 解析还需要 GROBID，服务不可达时在调查开始前退出。`resume` 会从上次运行目录恢复深度、页面修复、公开来源和学者配置。`cold` 只测固定 60 条候选的公开全文获取，不需要图书馆账号。

## 调查网站

调查网站采用 D02 PNG 中的浅色研究工作台。首页、连接设置、进度、结果、原文、论文列表和导出均接在实际数据流程上。

```powershell
python D/serve_dashboard.py --port 8765
```

浏览器访问 `http://127.0.0.1:8765/`。页面无需 CDN。公开案例使用 DimeRec 的两个公开引文片段，并链接 arXiv 对应版本。调查报告按可用书目信息显示作者、年份、题名及来源。若已有本地报告，可执行 `python D/serve_dashboard.py --run D/runs/replay`，再打开 `http://127.0.0.1:8765/?run=1`。真实报告会读取 `rationale`、回查轨迹、表格指标、作者核验和来源链接；论文对影响按各处有效语境汇总，隔离记录单独计数。连接设置页的“开始在线调查”会调用本地 `D/oneclick.py name`。静态导出生成可单独打开的 HTML。组员分支已集成。旧包回放保留原模式。支持深浅色、系统动态偏好、打印和静态导出。

### 首页动效与主题

首页轨道中的字符鲸、卡片滚动视差和主题圆形切换均使用本地脚本。每次打开时跟随系统的浅色或深色设置，右上角可手动切换，本页内保留手动选择。开场约 5.2 秒，导航始终可用，星系平稳收拢到首页轨道。点击空白、滚动或按 Esc 可结束开场，点击左上角「引迹」重播。直达 #results 等子页不播放。图谱暂停只影响图谱，页面跟随操作系统的减少动态偏好。新版导出会内嵌 galaxy.js，旧静态包需重新导出才有开场。

真实报告可用 `python D/serve_dashboard.py --run D/runs/phase4_final --port 8884` 加载，访问 `http://127.0.0.1:8884/?run=1`。在安装 Playwright 和 Edge 后执行 `node D/tests/galaxy.e2e.cjs`，可检查两篇代表作、六个页面、跳过、重播与移动宽度。

### 在线调查前的连接流程（2026-12-21）

首次打开无需凭据，可直接浏览公开示例。点击首页的继续按钮或顶部“连接设置”，分别验证 DeepSeek 与 Embedding 连接，再检查 Python、A/B/C 依赖、固定输入和 GROBID。只填写密钥、文件可读或仅一个模型通过，都不能创建在线任务；后端同样拦截绕过按钮的请求。缺少配置返回 `428`，输入错误返回 `400`，已有任务运行返回 `409`。

验证采用最小模型/向量请求，会向对应提供方发送凭据并可能产生少量费用。401/403、402/429 和网络超时分别显示认证、权限、额度与网络问题。只有提供方返回有效结果才解锁在线调查，不以密钥前缀代替认证。

网页输入的密钥只保存在本机服务的当前会话与调查子进程环境中，不写文件、日志、报告、命令参数或浏览器存储；提交后清空输入框。验证 15 分钟后失效，也可主动清除。仍支持原 `*_API_KEY_FILE`，新增 `DEEPSEEK_API_KEY` / `EMBEDDING_API_KEY` 会话环境变量，优先读取直接变量。`doctor` 检查格式，不代表提供方在线认证通过。

调查获准启动后才进入进度页。刷新可恢复查看当前服务进程的任务；已写入调查设置的任务沿用输出目录与缓存，调用 `oneclick.py resume`。在写入设置之前失败的任务会创建一个新的尝试目录，原目录供诊断。网页的恢复入口适用于当前服务进程，重启后可使用现有 CLI `resume`。静态导出内联公开报告数据、样式和脚本，支持断网切换证据。授权语境和人工核验条目留在本机。复现清单在原报告有 execution.json 时可下载，仅含选定运行字段。

### 回归命令

```powershell
python -B -m unittest discover -s D -p "test_*.py" -v
# 安装 Playwright 后；默认使用已安装的 Microsoft Edge
node D/tests/onboarding.e2e.cjs
# 另开终端启动附有真实报告的本机服务后运行，脚本默认检查 8877 端口。
node D/tests/dashboard.e2e.cjs
# 动效场景默认检查 8883，也可通过 DASHBOARD_URL 指定本机服务。
node D/tests/motion.e2e.cjs
```

浏览器测试通过真实 HTTP handler 和真实页面操作，提供方验证与调查执行使用 `D/tests/browser_fixture.py` 的虚构数据，不触发付费调用。可用 `PYTHON` 指向已安装依赖的解释器、`PLAYWRIGHT_MODULE` 指向现有 Playwright 包，`E2E_OUTPUT` 指定报告目录。测试专用接口只存在于 fixture，不包含在正式服务中。

连接页面最初回归包含 D 单元/接口测试 63 项，其中 62 通过、1 项因独立副本没有离线回放包而跳过；Playwright 13 个场景通过、无未捕获浏览器异常；固定输入校验为 2 篇代表作 / 60 条候选。该阶段使用模拟提供方响应，真实服务和采集验证见下一节。

### 历史联调 · 在线修复与续跑（2026-12-21，第四阶段冻结前）

`fix/d-online-investigation` 修复两处在线阻断。公开补录来源清单会先校验格式，再按本批论文 ID 选择适用地址。完整清单保存在运行目录的 `public_sources.json`，供同配置断点续跑使用，其他批次的合法地址不会中止当前调查。

普通模式首次请求保留 1,500 个输出 Token，思考模式保留 4,800 个，以复用已有离线请求缓存。收到 `finish_reason=length` 后，两种模式均自动以 10,000 个输出 Token 重试一次。第二次仍截断时报告输出上限错误。请求和响应按各自参数保存，实际 Token 消耗按提供方回执累计。

本次从姓名、机构经正式网页接口提交新调查，真实 DeepSeek、BGE-M3 和 GROBID 检查通过。新选出的 60 篇中，51 篇与旧固定输入重合。B 首轮取得并解析 36 篇，34 篇定位到引用；二次补查后为 38 篇全文、36 篇定位到引用。修复后从这份 B 检查点续跑，生成 53 处语境的判断及报告，其中有效 52 处、引用冲突隔离 1 处。此续跑复用了采集与网络缓存，模型、向量及身份核验继续调用真实服务。本轮 D 测试共 70 项，69 通过、1 项因缺少旧离线回放包跳过，A/B/C 测试分别通过 23/20/31 项。

53 处报告的 Edge/Playwright 八项场景全部通过。随后两次从正式网页接口新建调查，在 A 发现环节分别遇到 Semantic Scholar 的 429 和 OpenAlex 游标分页的 401。补充 A 的来源切换、普通分页恢复和成功状态处理后，新网页任务取得完整 60 篇候选，首轮解析 46 篇全文、41 篇定位。19 条补查完成后为 47 篇全文、43 篇定位及 62 处语境。末段作者核验遇到 ID 空值，修复后通过 CLI 断点续跑生成完整报告。新批次结果页、原文切换、筛选、移动端与断网导出六项浏览器检查通过。另存目录重放的 62 处判断和证据逐条一致，外部调用为 0。此新批次与 53 处报告所在批次重合 8 篇。

全文兜底按 `entry.bind → discovery.fulltext.enrich → module_b.core.run / recovery.recover → Investigation.recover → discovery.recovery.recover → module_b.alternates.inspect_version` 接线。B 的首次恢复每篇最多访问 8 个来源；二次补查使用 A 的有限状态调度器，默认 24 次适配器调用（含元数据）、12 次正文获取、每地址临时失败重试 1 次，300 秒后不再发起新动作。正文的重试计入 12 次；底层 HTTP 重试和重定向另计。D 服务另有总 Web 预算 650 次，所有源访问继续经过同一服务适配器。C 的最大 10 轮用于语义补证据，独立计数。策略可通过 Python API 的 `RecoveryPolicy` 调整，CLI 当前使用默认值。

本批 26 条待补查记录返回 2 条成功、2 条重复版本、22 条未取得可核实全文。成功来源分别为 VLDB 公开版本和已有人工补录的高校机构库地址。Crossref 坏记录隔离修复已接入本分支，对同一批已保存响应的离线对照未增加新地址。该批早于额外搜源接线。第四阶段 D 的补查已通过 B 调用 S2 DOI、HAL DOI 和 OpenAlex 检索。

新批次补查 19 条，成功 4、重复版本 1、无可核实全文 14。成功项中三份是 arXiv 历史版本，帮助已有全文恢复引用；一份补上此前缺失的独立论文。因此全文净增 1 篇，引用定位净增 2 篇。最终仍有 13 篇缺全文、4 篇引用待定位。详细记录在运行目录 `recovery/*.json`，初次采集诊断在 B 包 `raw/acquisition_attempts.jsonl`。

```mermaid
flowchart TD
    A[A 发现学者和引文] --> B{元数据接口成功}
    B -->|S2 失败| C[按 DOI 和题名核对 OpenAlex]
    C --> D{游标分页返回 401}
    D -->|无密钥且扫描量不超过 10000| E[切换一次普通分页]
    D -->|成功| F[生成候选清单并补全全文地址]
    E --> F
    B -->|成功| F
    F --> G[B 获取正文并解析引用]
    G --> H{引用定位完成}
    H -->|是| M[C 判读与最多 10 轮语义补证据]
    H -->|否| I[D 调用 A 有限状态补查]
    I --> J[B 取正文或提取网页附件]
    J --> K{全文身份和完整性通过}
    K -->|通过| L[纳入正文并重新定位引用]
    L --> M
    K -->|失败且仍有未访问地址| J
    K -->|动作、正文、时间预算耗尽或来源用尽| N[记录停止原因及缺失状态]
    M --> O[作者核验和报告]
    N --> O
```

有限状态流程的完整转移图见 [A README](../A/README.md#有限状态的全文补查)。D 的 `recovery/<candidate_id>.json` 保存 `steps`、`document_requests`、`policy`、`initial_failure`、`stop_reason` 及逐步 `trace`。介绍页缺少题名或 DOI 时，可继续检查其声明的 PDF；明确题名或 DOI 冲突时丢弃该页附件。附件仍需独立通过 B 的身份和完整性校验。

同一批已保存响应的配对检查：26 条补查记录旧新均成功 2 条，适配器调用 256→257；19 条旧新均成功 4 条，调用 200→180。全部为离线缓存回放，新增外部调用 0，没有证明覆盖率提高。最新回归 A 36 项、B 25 项、C 31 项及人工复核工具 5 项通过；D 73 项中 72 通过，1 项因缺少旧离线报告包跳过。新增 D 测试覆盖完整补查调用点、全局预算停止和动作上限。

多次引用实验用 `--stage judge --paper-context local` 或 `--stage judge --paper-context model`，详见 [C-02](../C/docs/occurrences.md)。两者均不发布正式统计。
逐条查看 `cases/*.json` 中的 `actions[].mode`。文档向量索引不可用时，该文档回退到 BM25。只有某条查询向量缺失时，回退标记仅用于当次查询。没有触发检索的位置不计入混合检索命中数。

## 联调入口

资源复用与方法采用独立举证。只用配套数据集计入资源复用，同一关系多种用途只计一次影响。

从仓库根目录运行。使用同一 Python 3.12 环境安装 A、B、C 和 NumPy。`investigate.py` 直接调用 C 的 `inquiry` 与 `scholar`，输出由 D 读取。早期 `module_c validate` 只接受 v1 判断包。

回查 --depth 0 到 10，默认 10，每段最多 20 次文档检索。重复查询或连续两轮无新证据停止。

### 第三阶段统一入口与消融

学者入口读取带主页与论文锚点的 `--spec`。可附加 `--scholar 林洲汉 --institution "Shanghai Jiao Tong University"` 校验姓名和机构。首次全流程运行若 B 包不存在，在线模式执行 A → 地址补全 → B → C → D。提供 `--spec` 和已有包时会校验所选候选关系。用 `--resume` 在同配置、同目录续跑语境。更换输入或代码版本请使用新目录。

`--use-llm`、`--validation`、`--contribution-matching`、`--retrieval`、`--embedding`、`--review` 均接 `true` 或 `false`，默认开启。`--bm25` 关闭向量。关闭检索也会关闭向量。关闭模型、校验、贡献匹配或复核时仅输出实验中间文件。`--stage judge` 只判读，`--stage identity` 复查作者并导出，`--stage report` 重建报告，后两者需沿用同一 `--cache`。

可选 `--focused-review` 启用 [C 的贡献归属核验](../C/docs/contribution-review.md)。需保留模型、原文校验与贡献匹配，使用新输出目录。

### 消融实验

```powershell
python D/ablation.py --preset all --out D/runs/new_experiment --bundle D/runs/phase3 --cache D/runs/phase3/cache
```

默认离线。小规模试跑加 `--limit 2` 并另选输出目录。`--online` 允许新模型和向量请求。显式指定含 `b`、`active.json`、`verified` 和 `cache` 的同一批材料，避免使用脚本的旧默认目录。

| 配置 | 相对前一组的变化 |
|---|---|
| E0 | 规则基线 |
| E1 | 改为模型单段判读 |
| E2、E3 | 依次增加语义校验、贡献匹配 |
| E4、E5、E6 | 依次增加 BM25 回查、向量检索、复核 |
| D0、D1、D3、D5 | 沿用 E6，最大深度分别为 0、1、3、5，与深度 10 的 E6 对照 |

`all` 共 11 个配置，按请求指纹复用响应。双人裁决完成后用 `python D/score.py <实验目录副本> --gold <裁决文件>` 离线重算。裁决文件的 `sample` 须与实验清单一致，`labels` 按语境 ID 保存 `sentiment`、`usage_labels`、`impact`。命令会重写副本内的报表，原实验和预测应保留。

### 固定基线验收

`python D/baseline.py` 不需要离线包或密钥。输入 SHA-256 为 `4bcecd9fac66bb38531cda292f2d9bf24ec0122185ee38279d9a34a2007c6287`。空缓存测试可直接用 `python D/cold.py A/runs/lin_zhouhan_sources_20261210/handoff.json D/runs/cold01`。固定输入不随新实验改写。报告的章节与类型为提示，unknown 保留待核。

### 离线复现

将组内原始 `phase3_local.zip` 解压到 `D/runs`，确认存在 `D/runs/phase3/b/manifest.json`。仅限有权使用的人员本地复现，仓库没有压缩包。原始包 SHA-256 为 `af85605def32fb89d70541d999a08326f83ad3b387fe51b160ab31700eec16e8`。用新目录运行前两条，预期 `Matched 63 context decisions and quotes`。第三条可选，启动[复核网页](../C/review/README.md)，按 Ctrl+C 退出。

```powershell
$base = "D/runs/phase3"
python -B D/investigate.py "$base/b" D/runs/replay --spec "$base/input.json" --discovery-cache "$base/discovery_cache" --active "$base/active.json" --requested "$base/requested.json" --cache "$base/cache" --mode offline --corroboration "$base/identity_supplement.json"
python D/baseline.py --reference "$base/verified" --replay D/runs/replay
python -B C/review/app.py --run D/runs/replay --port 8769
```

A 重新筛选作者和引用关系，D 核实候选 ID 与 B 快照一致，C 回放已录制的推理。缺少输入或缓存时不能把失败算作新判断。打开 report.html，逐条核对 claims.json、people.json、evidence_review_final.json、summary.json 和 execution.json。run_calls 只统计本次适配器调用，cumulative_calls 包含同一缓存上的历次实验。

早期包的模型提示词不同，请用对应版本提交回放。`--corroboration` 独立记录机构主页、论文署名和补录的学会公告摘录，区分获评年份与论文发表年份，不计入自动核验数。

### 交付与故障排查

推荐直接打开 phase3/verified/report.html 和 phase3/experiment/ablation_report.html。图谱节点可拖动，滚轮缩放，Esc 暂停。主报告的 valid_impact、valid_sentiment 排除隔离片段，旧字段保留原始分母。回放时从仓库根目录执行，输出必须是新目录，保留 b/assets 的相对位置。每次执行保存 execution.json，案例在 cases 下，原始响应按 trace.id 对应 cache/model。实验目录下另存 experiment_manifest.json、case_comparison.json、metrics.json、ablation_results.csv、retrieval_depth.csv。热缓存命中时新增调用可以为零。

cache_miss 先确认使用正确版本的 cache 和 discovery_cache。清单哈希不匹配时重新解压原包，禁止跳过校验。来源不可用见 lists.json 的 attempts。已取得授权的文章只通过 library.py 离线导入。图书馆登录仅在本机浏览器完成。开发集评测可选，缺少本机旧标注时 dev_n 为零，参考包内已记录的原始实验。更换模型或提示词请使用独立输出与缓存目录。

### 在线运行

生成访问清单可用 `python D/library.py D/runs/phase3/b ../tmp/library_list`。许可范围内手动获取的 PDF 按候选 ID 命名，在仓库外用 `python D/library.py D/runs/phase3/b ../tmp/local_review --pdf-dir ../tmp/authorized` 单独处理。输出 `local_only.json`、`local_summary.json` 和 `local_review.html`。授权材料禁止外发、提交或混入公开实验。

对林洲汉本轮固定候选，可追加 `--public-sources A/configs/public_sources_reviewed.json`。B 优先核实补录网址的题名和作者，再查常规来源。引用旧版时应注明版本和页码，不能将其归到最新版。在线模式允许重新访问此前返回 HTTP 错误的来源，离线模式仅读缓存。


在本地环境配置 DEEPSEEK_API_KEY_FILE、EMBEDDING_API_KEY_FILE，值为仓库外密钥文件路径。默认模型为 deepseek-v4-flash 和 BAAI/bge-m3。可用 DEEPSEEK_BASE_URL、EMBEDDING_BASE_URL、DEEPSEEK_MODEL、EMBEDDING_MODEL 指向可信服务。在线模式会将待判断语境或切块发给相应服务，勿对无外发授权的材料开启。

```powershell
python -B D/investigate.py D/runs/new_b D/runs/new_report --spec A/runs/lin_zhouhan_final/input.json --mode online --repair-pages
```

若 new_b 不存在，调用 A 检索、补全地址及 B 解析。首次 PDF 结构化解析需先按 B 的说明启动 GROBID。若已有 B 包，可直接传入该目录，跳过 --spec 时直接读取附带的 A 交接包。当前代表作档案要求有 arXiv ID。--repair-pages 仅复查未定位的 PDF，需使用新输出目录。--mode hybrid --enable model vector 只开模型和向量服务。--bm25 关闭向量。--limits 读取 JSON 全局上限（web、identity、model、vector、tokens、seconds），A/B 初次建包按其自身配置另计。--stage 可选 recover、judge、identity、report。长任务中断可用相同 --cache 和新的输出目录重放成功请求。--pdf-dir 仅用于离线导入已获授权、以候选 ID 命名的 PDF；自动切换到 library.py 本机规则，证据不足时语义保持未知，勿分发含这些文件的目录。

### 人工评测

新版标注页将用途、情感和实质影响分开，自动保存至 C/runs/manual_review/annotations-v2.jsonl。保留原版文件。用以下命令计算已标注且首标未提前查看模型的非边界样本指标。人工评测前应冻结模型版本，逐例核查标签和证据。样本可能参与开发，不能直接视为独立测试集。

```powershell
python -B D/evaluate.py D/runs/replay C/runs/manual_review/annotations-v2.jsonl --reviewer 我
```

## 公开全文冷启动与争议复核

从根目录执行下列命令。第一条联网，输出目录须不存在。第二条只用第一次收集的响应，缺失请求会报 cache_miss。仅测固定 A 候选后的全文获取与初步解析，未测引用定位或学者发现。每条诊断见 results，汇总见 summary.json。图书馆清单的出版商链接仅用于手动访问。

```powershell
python D/cold.py A/runs/lin_zhouhan_sources_20261210/handoff.json D/runs/cold01
python D/cold.py A/runs/lin_zhouhan_sources_20261210/handoff.json D/runs/cold_replay01 --replay-cache D/runs/cold01/cache
python D/recheck.py D/runs/phase3 ../tmp/audit_new CTX_ac808c2d5671925222c996aa --online
```

第三条仅用于公开 arXiv 双篇原页复核，需设置 DEEPSEEK_API_KEY_FILE，按上下文 ID 输入。去掉 --online 只读同一输出目录的模型缓存。输出中的 verified 仅表示引文能定位，复核意见不会改写正式结论。禁止输入授权材料。根目录 review.bat 使用本机第三阶段包及 experiment/case_comparison.json 打开标注页，默认端口 8771，标注在 C/runs/manual_review/annotations-phase3-recheck.jsonl。仓库未附实验包。
