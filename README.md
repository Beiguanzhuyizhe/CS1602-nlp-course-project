# CS1602 NLP Course Project

A scholar citation research agent that identifies representative papers, analyzes citation contexts, and generates evidence-based academic impact reports.

本项目调查目标学者代表作的后续引用，通过正文核查判断引用用途与评价，并输出可回查的中文报告和证据。

## 成员从这里开始

1. 阅读 [GitHub 协作说明](git-cooperate-readme.md)：克隆、分支、提交与合并。
2. 阅读 [公共接口契约](INTERFACE_CONTRACT.md) 和本人模块任务书。
3. 按 [总装手册](FINAL_ASSEMBLY.md) 交接，D 负责最终组装，各人修复各自模块。

| 模块 | 职责 | 当前状态 |
|---|---|---|
| [A](A/README.md) | 学者消歧、代表作筛选、后续引用发现 | 主路径完成，有真实交接包 |
| [B](B/README.md) | 全文获取、解析、引用定位与扩读 | 已有实现；见模块进度 |
| [C](C/README.md) | 引用性质判断、身份核验、补查决策 | 已有实现；见模块进度 |
| [D](D/README.md) | 编排、总装、报告与评测 | 已接通调查、看板、消融与离线复现 |

## 共同基线 phase3-20261214

在仓库根目录执行下列命令。第一条只需 Python 标准库，核对已随 Git 提供的固定输入。第二条安装联调依赖，建议使用独立的 Python 3.12 环境。第三条从固定候选联网查找公开全文，请使用新输出目录。

```powershell
python D/baseline.py
python -m pip install -e ./A -e ./B -e ./C numpy
python D/cold.py A/runs/lin_zhouhan_sources_20261210/handoff.json D/runs/cold01
```

林洲汉案例有2篇代表作、60条候选。最近一次公开冷启动初步解析40篇。历史离线包记录41篇已定位、59条有效语境和4条隔离记录，两次实验分开统计。冷启动不含图书馆补充、引用定位和模型判断。

- B 可直接使用[固定输入](A/runs/lin_zhouhan_sources_20261210/handoff.json)。不要改写基线样本。
- C、D 按 [D 联调说明](D/README.md) 运行。完整回放需组内另行提供有权使用的 phase3_local.zip。没有包时可跑单元测试或按在线说明重建，实时结果可能有差异。
- [当前任务与验收](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues)以 #3 至 #10 为准。旧版任务书和集成记录用于追溯。密钥、人工标注、授权材料与运行目录不提交。

## 运行与材料

作业要求见 [课程通知](作业要求/作业要求.md)。提交截止为 2026-12-24 23:59（北京时间），2026-12-25 汇报。

历史验收见 [2026-12-10 集成记录](INTEGRATION_20261210.md)：A 来源补全、C Windows 修复、B 离线包与 C 批量限制。
