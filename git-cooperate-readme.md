# GitHub 协作说明

## 2026-12-14 共同基线

从最新 main 开新分支。固定对照版本为 `phase3-20261214`，运行入口见 [README](README.md) 和 [D 联调说明](D/README.md)。先执行 `python D/baseline.py` 检查60条输入。主干用于协作，标签用于对照。不要复用已经合并的旧分支。

| 负责人 | GitHub Issue | 建议分支 |
|---|---|---|
| A | #3 固定输入、#10 身份与独立评测 | feat/a-benchmark、feat/a-evaluation |
| B | #4 全文、#5 章节与定位 | feat/b-fulltext-recovery、feat/b-evidence-extraction |
| C | #6 贡献核验、#7 同篇关联 | feat/c-contribution-review、feat/c-paper-aggregation |
| D | #8 总装、#9 展示 | feat/d-pipeline、feat/d-dashboard |

每个 PR 关联对应 [Issue](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues)，给出运行命令、改动前后指标、真实改善案例、剩余失败、接口或依赖变化及测试结果。共同契约变化先同步上下游。D 改动同步 README 与 IMPLEMENTATION_STATUS。

## 开始一个任务

首次使用可运行 `git clone https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project.git`，进入仓库根目录。以下以 B 的 #4 为例，先确认 `git status` 没有需要保留的本地修改。

```powershell
git status -sb
git switch main
git pull --ff-only origin main
git switch -c feat/b-fulltext-recovery
python D/baseline.py
```

如果分支已经存在，直接 `git switch 分支名`。只有远端有时，先 `git fetch origin`，再 `git switch --track origin/分支名`。继续开发时在自己的分支运行 `git fetch origin` 和 `git merge origin/main`，先解决冲突再回归。不要强推覆盖组员的提交。

## 并行开发与合并

- 从[模块索引](BCD分工与总装文档_交付索引.md)进入自己的 README 和 STATUS。B 可以直接使用 Git 中的固定输入。C 可用合成样例检查接口。真实回放需要组内包，详见 [D 的步骤](D/README.md)。
- 一项改动尽量对应一个 Issue。先写能暴露问题的回归用例，再记录同一输入的前后结果。涉及共享字段时说明兼容方案和上下游依赖，例如 B 的 #5 给 C 的 #7 提供位置摘要，D 需要保留每处证据的入口。
- 用 `git diff` 核查修改，按文件或分块暂存。提交后在 GitHub 上以 `main` 为目标创建 PR。在描述里关联 Issue，并说明哪些验收项仍待真人或其他机器确认。

```powershell
git add -p
git diff --cached --stat
git diff --cached --check
git diff --cached
git commit -m "fix(B): 核对公开版本的论文身份"
git push -u origin HEAD
```

`git add -p` 默认只处理已跟踪文件，新文件需逐个 `git add -- 文件路径`。示例提交信息按实际改动替换。请受影响模块的同学检查接口与真实样例。合并后更新本地 main，再从新主干开始下一项。未达到验收标准的事项留在 Issue，避免误关。

## 提交边界

提交代码、配置样例、可公开的紧凑测试数据和必要文档。密钥、凭据、缓存、PDF 全文、组内压缩包、授权材料、人工标注及临时目录不提交。已有固定样本和历史结果保留原样。更换基线时另存输入、说明原因并记录指纹。

[总装手册](FINAL_ASSEMBLY.md)给出测试和放行清单。每个模块在 README 维护可执行入口，在 IMPLEMENTATION_STATUS 记录有版本依据的结果、限制与未完成事项。归档实验保留当时数字，避免把新旧测量拼成一次结果。
