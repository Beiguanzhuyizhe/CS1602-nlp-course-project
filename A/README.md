# A：学者消歧、代表作筛选与后续被引发现

本目录为可独立运行和交接的 A 模块。主案例是上海交通大学林洲汉老师，吴小宝老师有备用输入配置。无需训练模型，无需大模型 API。

**早期发现记录：52 篇发表记录 → 2 篇代表作 → 扫描 477 条后续引用 → 60 条候选（38 篇有未测试的公开全文链接）。这不是 60 条正向影响证据：正文核查数量目前为 0。**

此前统计只覆盖A发现阶段，当前全链路结果见下方基线。先看 `IMPLEMENTATION_STATUS.md`，再看 `docs/HANDOFF.md` 和 `docs/REFERENCES.md`。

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

## A牵头的独立评测与核验（#10）

以下命令由组织人运行。标注者只需浏览器，无需配置模型或下载离线包。**分发时只发本人对应的HTML**，别把实验输出、组织人目录或他人记录一并发出。页面引用公开短片段，联网点击来源可核对完整论文。版本如有更新以冻结原文为准，保留疑点。

| 工作 | 数据 | 分工 | 用途 |
|---|---|---|---|
| blind | 新40篇，各1段 | A和B独立标同一半，C和D独立标另一半。每人20条，两篇代表作各10条 | 正式独立评测 |
| claims | 原先7条公开重要结论 | A和C分别回原文，核对引用对象、技术贡献、评价对象和影响范围。写明页号或章节及理由 | 开发集专审，不能用此前8条争议样本替代 |
| local | 10篇授权论文的11段 | B和另一位有权人员R只在获授权本机分别复核。理由只写位置和判断，禁止复制原文 | 本机单列，页面和JSON均不外发 |

组织人保留生成独立语境的原始目录、模型输出和收件目录。示例用前一节的路径，目录应在仓库外且首次生成时不存在。评分时需要的是原先冻结的预测，重新调用模型可能改变结果。

```powershell
& $py A/evaluation/team.py blind ../tmp/blind --bundle ../tmp/rebuilt --predictions ../tmp/predictions
& $py A/evaluation/team.py claims ../tmp/claims --bundle D/runs/phase3
& $py A/evaluation/team.py local ../tmp/local-session --bundle D/runs/phase3 --local ../tmp/local_review_new
```

1. 从每个会话的 `forms/` 取 `blind-initial-A.html` 等文件。双击打开，展开判定手册。确认后保留首次判断，再改时另存当前版本。浏览器存储可能因文件移动或隐私模式丢失，请定期点“备份进度”。换设备先导入同一任务的个人备份。授权会话不可移动。
2. 全部确认后勾选声明并导出正式JSON，保持默认文件名。每人独立提交，组织人核对实际交回人和角色。声明与文件指纹能检查错包、漏题和误改，不能代替真人身份确认。
3. 将完整文件放到对应会话的 `inbox/`，执行下方收件命令。可以反复运行。以 `-backup.json` 结尾的备份不能交卷。缺人时只更新进度，不产出标准答案。
4. 两人用途、情感、正向影响或范围不同，生成 `forms/*-resolve-*.html`。AB分歧交C或D，CD分歧交A或B，只有两份匿名判断与引文。专项复核分歧由对应两人共同确认。写明裁决依据，导出到同一收件目录，重复收件。
5. 保存所有初始提交及裁决。修改已归档文件将被拒绝。仅正式独立集产生 `organizer/gold.json` 和离线指标。D可在副本上运行 `D/score.py <预测目录副本> --gold <gold.json>`，该命令会重写副本中的报表。

```powershell
& $py A/evaluation/team.py collect ../tmp/blind --predictions ../tmp/predictions
& $py A/evaluation/team.py collect ../tmp/claims
& $py A/evaluation/team.py collect ../tmp/local-session
```

- `progress.json` 显示已收人数对应的标注条数、缺件、分歧、首次与交卷一致率。裁决完毕后另列背景、组级评价、组件采用、方法扩展、资源复用、结果比较及证据不足各自数量。为零的类别单独列出，后续另做补充集，不替换正式样本。
- `organizer/metrics.json` 保留各组情感准确率、用途Macro-F1、正向影响精确率/召回率、各维度未知率及混淆矩阵。行是真人答案，列是机器判断。用途按多标签分别统计二分类，沿用D的空集表示缺证据，Macro-F1按任一侧出现的用途平均。情感与影响的未知作为单独类别。无分母记null。所有失败保留在40条分母内。
- 本次版本在收到真人答案之前锁定了语境、来源索引和11组预测的语义字段与引文。核验失败时检查版本、原始输出和文件完整性，不要根据准确率挑选输出。新队列或新实验需另行登记，不与本轮混用。

### 重要论文署名与头衔

```powershell
& $py A/evaluation/check_identities.py D/runs/phase3 ../tmp/identity_audit
& $py -m unittest discover -s A/verification
```

`bylines.json` 是对固定7篇公开文献的辅助整理。单位编号从1开始，对应每篇的机构列表。程序检查来源包和文档指纹，在PDF首页或JATS作者区核实姓名和机构文本。姓名与单位的对应来自署名上标和说明的转录。匹配时先在同一篇论文内核全名，再按论文ID和作者ID接回原始记录。仅有缩写或姓名冲突时保留差异，不转移头衔。署名匹配不等于完成了跨文献作者消歧。

`authors.csv` 保留论文署名与目录记录的差异，`credentials.csv` 记录人工可复查的机构主页、官方公告、评选年度及公告年份，`evidence.csv` 核对每条证据在语境中的原文位置。程序不联网刷新头衔。辅助来源与自动结果可能指向同一人，不相加。只能说某位学者参与署名，不能把团队陈述直接写成其个人表态。原始结论是否成立仍由A/C复核。

## 本机直接运行

以下命令从项目根目录执行，要求已按下一节在 A 目录创建 `.venv` 并安装依赖。新克隆的仓库不包含虚拟环境。

```powershell
Set-Location './A'
& '.\.venv\Scripts\python.exe' -m unittest discover -s tests -v
& '.\.venv\Scripts\python.exe' -m discovery.cli validate runs/lin_zhouhan_final/raw/handoff.json
```

查看结果：用浏览器打开 `runs/lin_zhouhan_final/raw/discovery_report.html`。这是 A 的发现报告，不是整个作业的最终学术影响力报告。

## 在另一台电脑安装

需要 Python 3.11+。复制代码、configs、schemas、scripts 和需要回放的 runs；不要复制本机 `.venv`。

```powershell
python -m venv .venv
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.lock
& '.\.venv\Scripts\python.exe' -m pip install --no-build-isolation --no-deps -e .
```

如系统缺少 setuptools，先 `python -m pip install setuptools`。项目本身有 `pyproject.toml`，也可常规 `pip install -e .`；后者解析依赖时可能选择更新版本，严格复现优先使用 lock。

## 在线运行

```powershell
& '.\.venv\Scripts\python.exe' -m discovery.cli run --spec configs/lin_zhouhan.json --out runs/my_new_run --cache cache/http
```

已有输出目录禁止覆盖；请使用新目录名。也可运行 `scripts/run.ps1`，默认自动加时间戳。`configs/wu_xiaobao.json` 是另一位老师的配置，本次未做其完整引用调查。

默认复用已有缓存，不把缓存复用冒充新抓取；每条 provenance 记录 `online` 或 `cache`。如确需刷新，改用一个新的 `--cache cache/new_snapshot` 目录。增加 `max_citing_scan` 后可以利用先前页面缓存继续补查，不会无条件重抓全部数据。

退出码：0＝在配置预算和候选目标下完成 A 发现任务；2＝部分结果或失败，查看 `coverage.json.errors` 和 trace。`completed` 不代表所有后续引用已穷举，更不代表正文验证完成。

## 不联网回放

```powershell
& '.\.venv\Scripts\python.exe' -m discovery.cli run --spec runs/lin_zhouhan_final/input.json --out runs/my_offline_replay --cache runs/lin_zhouhan_final/replay_cache --offline
& '.\.venv\Scripts\python.exe' scripts/verify_replay.py runs/lin_zhouhan_final runs/my_offline_replay --out runs/my_replay_check.json
```

`--offline` 遇缓存缺失会停止，不访问网络。回放缓存记录实际使用的 provider，不受后来配置密钥影响。检查脚本比较交接内容与覆盖统计，忽略运行 ID 和 online/cache 标记，另检查网络请求确实为 0。trace 时间戳不要求一致。

## 密钥是什么、怎么填

作业 PDF 第 6 页推荐了 OpenAlex 和 Semantic Scholar：它们提供文献数据库和引文图谱。DeepSeek 一类模型 API 是另一种服务，不能代替学术数据库的 key。

本次匿名 S2 检索成功，暂时没有必须填写的密钥。匿名接口有共享限流，不保证以后都能成功。建议后续扩展时申请 OpenAlex 免费 key：在 https://openalex.org/ 注册，进入 Settings → API key，复制到本目录 `.env` 的 `OPENALEX_API_KEY=` 后面；如使用 S2，则填 `S2_API_KEY=`。无需把密钥发到聊天里。

`.env` 已创建，当前为空；`.env.example` 是可共享样例。代码在发请求时注入密钥，日志、缓存键和 manifest 不保存 key。提交前不要把 `.env` 打包；也应复查自己后续加入的截图和日志。

`provider: auto`：有 OpenAlex key 优先 OpenAlex，否则优先 S2；身份确认／接口失败时明确记录并尝试另一来源。只希望用某家可把配置改成 `s2` 或 `openalex`。

## 选题与筛选规则

- 输入主页必须支持姓名与上海交通大学身份；优先读取主页直接给出的作者 ID，避免名字搜索误匹配。
- OpenAlex 作者需主页链接／ORCID 等依据，或机构吻合加两个主页论文锚点；仅同名不确认为同一人。
- 代表作从图谱发表池出发，只选主页出现、时间范围内、命中公开主题词的作品。先选该范围内被引最多的一篇，再选近期且主题不同的高被引作品。规则公开，不把被引量称为质量评分。
- 每篇扫描最多 300 条后续引用；S2 返回顺序未保证。每篇 30 条候选按池内高被引 10、近期 10、剩余固定种子抽样 10；这是**已取回池内抽样**，不是整个数据库的均匀抽样或全局排名。
- DOI／arXiv／provider ID 归并，版本不累加引用数；同标题不能独自触发合并，冲突另记。默认排除有共享作者 ID 的自引；仅同名记不确定。
- 同年但无明确日期不能断言是后续研究，排到审计表。未来日期和截止日后作品排除。图谱被引数仍是抓取时快照，不是历史日期重建。

## 目录

```text
A/
  src/discovery/           实际模块代码
  tests/                  单元与集成测试（合成测试数据不冒充调研）
  configs/                两位老师的输入与范围
  schemas/                自动导出的 JSON Schema
  docs/                   接口交接、参考与边界说明
  scripts/                运行和回放校验脚本
  runs/lin_zhouhan_v1/     首次真实联网运行原始记录
  runs/lin_zhouhan_final/  当前代码基于真实抓取缓存生成的最终 A 交接包
  runs/lin_zhouhan_final_replay/  纯离线验证
  runs/replay_check_final.json
  cache/                  本地请求缓存（不入版本控制）
  work/                   调研与开发中间文件（不入版本控制）
  .env                    本地密钥，不提交
```

技术边界：A 不下载论文 PDF、不做正文语义判定、不核定 Fellow／院士身份、不生成完整影响力结论。`first10_review_queue.jsonl` 是待 B 补原文、C 与人共同定标签的候选队列，不是已检查的 10 条正文引用。
