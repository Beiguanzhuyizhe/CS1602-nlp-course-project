# C-02 · 多次引用对照

固定 `phase3-20261214` 的 63 处输入，隔离 4 处。41 对论文中，单次 30、两次 6、三次 4、五次 1。多次引用共 29 处。实验仅使用判断阶段，不生成论文级新结论。

## 哪些东西会变化

1. 默认入口保持逐处判断。实验先对 B 的活动语境按引用方和目标方 ID 分组，在同文档按标记绝对位置去除重叠窗口。相同窗口内的不同标记保留。标记在窗口内非唯一时跳过这条提示，保留原有判断。物理页优先取 B 索引内对应标记，次选段落、语境范围，HTML 不填页码。
2. `--paper-context local` 冻结原模型的输入和输出。根据同篇原句提示优先查看有使用动作的兄弟位置，写入 `inspect_related`。另用当前短引及目标别名检查组合成绩，限定归属范围。两项是可分开理解的处理，组合分数修正不能解释成模型读了摘要后的提升。
3. `--paper-context model` 在相同处理前将同篇摘要交给逐处判读模型。当前完整语境保留，`metadata.related_occurrences` 含其他位置的短原句、原始 ID、标记偏移、章节、页码及总次数和分布。只对多次引用增加提示。标题和位置仅作先验，次数仅提示查看其他位置。判断仍须在当前语境找到含本处标记的原文。两种配置都没有整篇模型调用。
4. `paper_experiment.json` 保留每对论文的逐处 ID、各用途和态度索引、相反评价提示和本次调用数。它不产生论文级情感或影响。D 可据此去重展示，并保留逐处入口。实验目录写入 `experimental.json`，不能转为正式报告。

## 重放与核对

从仓库根目录执行。使用缓存副本和新输出目录，复用相同 B、活动集、deepseek-v4-flash 和 BGE-M3。

```sh
python D/baseline.py --reference D/runs/phase3/verified
python -c "import shutil; shutil.copytree('D/runs/phase3/cache', 'D/runs/cache-c02')"
python -B D/investigate.py D/runs/phase3/b D/runs/c02-local --active D/runs/phase3/active.json --cache D/runs/cache-c02 --mode offline --stage judge --paper-context local
python C/compare_occurrences.py D/runs/phase3 D/runs/c02-local --cache D/runs/cache-c02
python -B D/investigate.py D/runs/phase3/b D/runs/c02-model --active D/runs/phase3/active.json --cache D/runs/cache-c02 --mode offline --stage judge --paper-context model
python C/compare_occurrences.py D/runs/phase3 D/runs/c02-model --control D/runs/c02-local --cache D/runs/cache-c02
```

原包仅含逐处模型响应。最后一条会列出 29 条缺失并以非零状态退出，避免把缺缓存算成预测。要隔离提示词本身的作用，需要给允许外发的公开样本补齐新请求。在已获授权并配置密钥与预算的环境，给 model 组另选输出目录，将 `--mode offline` 替换为 `--mode hybrid --enable model vector --limits D/runs/phase3/limits.json`。仅向量和模型需要开启，论文无需重下。授权全文不得外发。比较时以 local 组作对照，保留两组的调用账本。

## 逐组结果

下表对照原逐处版与 local。29/29 处短引均能回到本处，两组用途、情感、影响和短引均无变化，3 处组合成绩的归属由单篇变为组级。没有人工金标，不能据此计算误判率。两组在 11 对上的历史响应合计各 35 个、90203 token，含其他单次关系共各 76 个、207623 token。两次回放的新增远程调用和计费 token 均为零。

| 论文 | 发生位置与本地核查 | 归属变化 | 历史 token |
|---|---|---|---:|
| DimeRec | 第 5 页备选，第 6 页并列来源的组件线索。第 5 页有指向第 6 页的复核提示。单用 C-02，第 6 页仍待查 | 无 | 9822 |
| Discriminating Spectral–Spatial | HTML 三处背景，举例、结构说明和机制描述分别保留 | 无 | 5983 |
| Text-to-SQL Empowered | 第 2 页两组并列引文，各自保留标记 | 无 | 7582 |
| LEVER | 第 5 页基线比较，第 6 页并列背景 | 无 | 3947 |
| ChatGPT zero-shot evaluation | 第 3 页比较，第 6 页说明训练要求 | 无 | 4218 |
| A robust natural language text-to-SQL | 第 4 页背景，第 5 页组级批评，第 16 页多基线分数范围 | 第 16 页限定组级 | 13913 |
| UNITE | 第 4 页两处比较，只有明确肯定的那一处为正面 | 无 | 10628 |
| ReFSQL | 第 1、6、8 页有背景，第 4 页使用序列化格式，第 6 页另有组合表格。基线名称与书目是否一致还需复查 | 第 6 页表格限定组级 | 14509 |
| Retrieval-augmented GPT-3.5 | 第 3 页介绍，第 8、9 页比较，第 9 页为组合得分 | 第 9 页限定组级 | 6003 |
| MultiTEND | 第 13 页三处并列引用，同段不同标记保留 | 无 | 7576 |
| SQLfuse | 第 2 页同窗口两个标记，分开判断 | 无 | 6022 |

model 组中 30 个单次关系正常复用旧响应，29 个多次位置无新响应。新增 API 成本为零，暂无新提示词效果与实付成本数据。建议暂时保留逐处标签和人工复核导航，等同模型补跑和独立裁决后，再讨论正式汇总。多处采用、多个用途、前后矛盾不通过多数票折叠。
