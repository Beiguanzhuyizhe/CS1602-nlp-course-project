# GitHub 协作说明

## 2026-12-14 共同基线

从最新 main 开新分支。固定对照版本为 `phase3-20261214`，运行入口见 [README](README.md) 和 [D 联调说明](D/README.md)。先执行 `python D/baseline.py` 检查60条输入。下方第一阶段示例仅供查阅，不要继续使用已合并的分支。

| 负责人 | GitHub Issue | 建议分支 |
|---|---|---|
| A | #3 固定输入、#10 身份与独立评测 | feat/a-benchmark、feat/a-evaluation |
| B | #4 全文、#5 章节与定位 | feat/b-fulltext-recovery、feat/b-evidence-extraction |
| C | #6 贡献核验、#7 同篇关联 | feat/c-contribution-review、feat/c-paper-aggregation |
| D | #8 总装、#9 展示 | feat/d-pipeline、feat/d-dashboard |

每个 PR 关联对应 [Issue](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues)，给出运行命令、改动前后指标、真实改善案例、剩余失败、接口或依赖变化及测试结果。共同契约变化先同步上下游。D 改动同步 README 与 IMPLEMENTATION_STATUS。

## 1. 仓库根目录与工程结构

将当前 NLP 目录的内容作为仓库根目录，克隆后直接看到 A/B/C/D。
```text
CS1602-nlp-course-project/
├── git-cooperate-readme.md
├── INTERFACE_CONTRACT.md       # 唯一公共接口基准
├── FINAL_ASSEMBLY.md           # 总装步骤
├── 作业要求/
├── A/                         # 已有发现模块与交接材料
├── B/                         # 全文获取、解析与定位
├── C/                         # 判断、身份核验与补查请求
├── D/                         # 调度、总装、报告与评测
├── fixtures/                  # 规划新增：共享小型接口样例
├── docs/report/               # 规划新增：各人报告草稿与整合材料
├── .gitignore                 # 首次发布前配置
└── .github/workflows/         # 后续按需增加自动检查
```

B/C/D 各自工程建议包含 src/module_b（或 module_c/module_d）、tests、configs、fixtures、README.md、IMPLEMENTATION_STATUS.md，以及自己的依赖声明/锁文件。runs 为本地运行输出，正式交付包按第 6 节登记。每个模块独立虚拟环境，不要求共用一个环境。

## 2. 分工与并行方式

| 模块 | 现在可独立开展 | 交付给谁 | 组装时负责什么 |
|---|---|---|---|
| A | 维护已有真实基线，必要时修复 | B/C/D：handoff、coverage、trace 等 | 修身份、候选方向、去重和 ID 问题 |
| B | 消费 A 候选，开发下载、解析、定位与扩读 | C/D：全文包、语境、逐候选状态、工具入口 | 修文档、位置、版本和本模块接口问题 |
| C | 用契约样例开发用途/方向判断、身份查证、补查与恢复 | D：判断包、证据、请求、恢复入口 | 修语义、身份和本模块恢复问题 |
| D | 用模拟 B/C 包开发校验、调度、补查循环和报告 | 全组：总装配置、可运行全流程和交付包 | 负责总装，修调度、路径、预算和报告问题 |

共享样例格式与真实输出一致，合成内容必须标 synthetic_fixture，不能进入正式调查和评测。D 优先将公共契约转成校验器放在 D/contracts；完成前 B/C 按契约实现，不等待 D。共享样例放 fixtures，模块内部测试样例放自己的目录。

并行开发顺序：

1. 各人先完成命令入口和最小契约样例，D 接通模拟流程。
2. B 尽早交首批真实语境，C 校准判断，D 换入真实包。
3. 跑通一条真实证据及一次补查/停止链，再扩大规模。

最终数据流：A → B → C → D；补查回路：C 请求 → D 调 B 扩读/换版本或 C 身份工具 → C resume → D 报告。开发可并行，真实验收依赖上游产物。D 不代写 B/C 的内部实现，也不是唯一审核人。报告各人写自己的事实，D 整合；人工校准/标注由全组分担，C 管规范，D 管评测脚本。

## 3. 分支与目录责任

| 分支 | 用途 |
|---|---|
| main | 已审核、接口可接续的公共基线；未完成项明确标注，不代表整套系统已完成 |
| feat/b-fulltext | B 第一阶段开发 |
| feat/c-analysis | C 第一阶段开发 |
| feat/d-runner | D 第一阶段开发与集成 |
| fix/a-具体问题 | A 后续修复，按任务创建 |

分支名是约定，不是文件夹。每个人克隆完整仓库后切换自己的分支，主要修改自己的模块。不是只下载自己的目录，否则缺少契约和上游输入。

建议在 GitHub 为 main 配置禁止直接推送/强制推送、通过 PR 合并和至少一名队友审核；这些设置尚未执行。B 的 PR 可由 C 审核，C 的 PR 可由 D 审核，D 的 PR 可由 B/C 审核。公共接口修改需受影响的人确认；不能单方改字段再让下游猜。

一个阶段合并后，下一项任务从最新 main 新开分支，例如 feat/b-expand-context。不要长期复用已 squash 合并的旧分支。

## 4. 第一次拉到本机后怎么做

下面是 PowerShell 示例，在你选定的父目录执行。

```powershell
git clone https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project.git
Set-Location './CS1602-nlp-course-project'
git switch main
git pull --ff-only origin main
# B 的例子；C/D 分别使用 feat/c-analysis、feat/d-runner
git switch -c feat/b-fulltext
git push -u origin feat/b-fulltext
```

如果自己的分支已经存在远端，不要重复创建；在新克隆中使用：

```powershell
git fetch origin
git switch --track origin/feat/b-fulltext
```

按对应模块 README 建立本机 .venv 和安装依赖。B/C/D 当前尚未实现，不能把总装文档的示例命令当现成程序。A 按 A/README.md 安装；先在仓库根目录定位，然后进入 A。凭据仅写本机 .env，不共享虚拟环境和密钥。

先阅读 INTERFACE_CONTRACT.md、自己的 README.md 和 IMPLEMENTATION_STATUS.md。确认可取得 A/runs/lin_zhouhan_final/raw/handoff.json 及相关基线材料。缺包时向维护者取得指定版本，不自行联网重跑一个不同基线冒充原输入。

## 5. 日常提交、同步和合并

### 提交一个可检查的小阶段

一次提交围绕一个具体改动：代码、相关测试、配置样例与必要说明一起提交。不要混入其他人的修改、个人临时文件或大批缓存。以下用 B 举例，先检查再按实际文件暂存。

```powershell
git status --short
git diff
git add B/src B/tests B/README.md B/IMPLEMENTATION_STATUS.md
git diff --cached --stat
git diff --cached
git commit -m "feat(b): add citation context extraction"
git push
```

上面 git add 的路径须已经存在；按本次修改调整，新增配置/依赖文件也需明确加入。不要无检查地 git add .。提交前运行本模块适用测试；在进度文档写真实结果，不把未运行写成通过。

### 将 main 的队友成果同步到自己的开发分支

先提交当前工作，确保工作区干净，然后在自己的分支执行：

```powershell
git fetch origin
git merge origin/main
```

发生冲突时结合双方意图处理，涉及对方模块或公共接口先沟通；不要直接整文件选择“我的版本”覆盖。解决后 git add 对应文件并 git commit，再跑受影响检查、git push。若暂时不能处理，可 git merge --abort 回到合并前。共享分支不随意重写历史或强制推送。

### 发起 Pull Request（PR）

在 GitHub 选择自己的分支发起 PR，目标为 main。说明：解决什么问题、改了哪些接口、怎么测试、真实数据还是 fixture、当前限制。数据包更新附上输入版本、产物位置和 hash。

建议小批合并：入口/样例 → 第一批真实结果 → 扩读/恢复与完整失败处理。不要等整个模块完工才提交一次大 PR。审核者检查接口与证据，作者修复问题；通过后建议统一用 Squash and merge，使一个 PR 在 main 上保留为一个提交。

PR 合并到 main 后，其他人同步 main。D 也通过 PR 合入总装代码；“合并代码”不等于“真实总装验收通过”，两者需分别记录。

## 6. 数据与提交边界

| 内容 | 管理方式 |
|---|---|
| 源码、测试、文档、提示词、脱敏配置、依赖锁 | Git 跟踪 |
| 小型契约样例 | Git 跟踪，注明 real 或 synthetic_fixture |
| A 必需交接包与筛选/覆盖说明 | 首次发布时明确保留范围；少量 JSON 可随仓库交付 |
| 大量 PDF、HTTP 缓存、模型响应、重复运行目录 | 独立归档或适用的发布附件，仓库记录位置、版本、hash 和获取方式 |
| .venv、__pycache__、本地临时输出 | .gitignore 排除 |
| .env、API Key、访问凭据 | 不提交；提交不含真实值的 .env.example |

不要直接忽略全部 runs 而不提供接续所需的 A 数据。A 的最小交接数据与离线回放所需缓存是两种范围；仅交 JSON 不等于能离线重放。所有正式包必须在模块进度 §6 登记入口、上游版本/hash、运行/验证命令与资源获取方式。原始输出不覆盖；人工修订另存 reviewed。

根目录 .gitignore 已配置：排除本机环境、凭据、临时文件及部分历史运行。首次提交保留 lin_zhouhan_v1 真实联网记录、lin_zhouhan_final 交接包、lin_zhouhan_final_replay 回放及其缓存；其他历史目录保留在本机。后续每次发布仍需检查暂存清单和凭据。

## 7. 总装和里程碑

D 维护总装配置，显式指定 A/B/C 包、各模块 Python 路径、工作目录和预算。各人本机环境路径在本地配置中填写，公共配置提供相对路径示例，不提交个人绝对路径。

| 里程碑 | 可验收结果 |
|---|---|
| M1 接口接通 | 模拟包跑通 A/B/C/D 接口与工具循环，明确标为测试 |
| M2 真实最小闭环 | 一条真实证据从候选到原文再到报告；一次真实补查或有依据的停止 |
| M3 扩展调查 | 候选各有状态、覆盖和失败原因；主要结论经核查 |
| M4 最终交付 | 固定各模块版本、完整报告/证据/运行说明/PPT，验证复现并记录限制 |

用 GitHub Issue 分配具体任务，写负责人、验收条件和依赖；PR 关联对应 Issue。IMPLEMENTATION_STATUS.md 记录已完成事实、实际产物和已知限制。最终发布由 D 协调，全组核对本人部分，按 FINAL_ASSEMBLY.md 验收；看板和复杂图谱排在真实闭环之后。
