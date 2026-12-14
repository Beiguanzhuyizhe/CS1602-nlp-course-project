# CS1602 NLP Course Project

A scholar citation research agent that identifies representative papers, analyzes citation contexts, and generates evidence-based academic impact reports.

本项目调查目标学者代表作的后续引用，通过正文核查判断引用用途与评价，并输出可回查的中文报告和证据。

## 成员从这里开始

1. 阅读 [GitHub 协作说明](git-cooperate-readme.md)：克隆、分支、提交与合并。
2. 阅读[模块说明与状态索引](BCD分工与总装文档_交付索引.md)和[现行接口映射](INTERFACE_CONTRACT.md)。
3. 按[总装手册](FINAL_ASSEMBLY.md)做回归，D 负责联调，各模块跟进对应问题。

| 模块 | 职责 | 当前状态 |
|---|---|---|
| [A](A/README.md) | 确认学者、筛选代表作、检索后续引用与补地址 | [60 条候选，52 篇有地址线索](A/IMPLEMENTATION_STATUS.md) |
| [B](B/README.md) | 找全文、解析、定位和扩读 | [固定包定位 41 篇](B/IMPLEMENTATION_STATUS.md) |
| [C](C/README.md) | 判断用途、情感、影响，核验作者 | [59 条有效语境，7 对影响线索待专审](C/IMPLEMENTATION_STATUS.md) |
| [D](D/README.md) | 编排调查、产出报告与评测 | [已完成固定包回放与消融，待换机验收](D/IMPLEMENTATION_STATUS.md) |

## 共同基线 phase3-20261214

在仓库根目录用 Python 3.12 执行。第一条只需标准库。推荐先用 `python -m venv .venv` 创建虚拟环境，Windows PowerShell 用 `.\.venv\Scripts\Activate.ps1` 激活。若未激活，可将下文的 `python` 替换成 `.\.venv\Scripts\python.exe`。

```powershell
python D/baseline.py
python -m pip install -e ./A -e ./B -e ./C numpy
python -m pip check
```

完成安装后按[总装手册](FINAL_ASSEMBLY.md)运行离线测试。若要联网验证公开全文获取，按 [B 的说明](B/README.md)执行 `python D/cold.py A/runs/lin_zhouhan_sources_20261210/handoff.json D/runs/cold01`，每次使用新目录。

林洲汉案例有2篇代表作、60条候选。最近一次公开冷启动初步解析40篇。历史离线包记录41篇已定位、59条有效语境和4条隔离记录，两次实验分开统计。冷启动不含图书馆补充、引用定位和模型判断。

- B 可直接使用[固定输入](A/runs/lin_zhouhan_sources_20261210/handoff.json)。不要改写基线样本。
- C、D 按 [D 联调说明](D/README.md) 运行。完整回放需组内另行提供有权使用的 phase3_local.zip。没有包时可跑单元测试或按在线说明重建，实时结果可能有差异。
- [当前任务与验收](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues)以 #3 至 #10 为准。旧版任务书和集成记录用于追溯。密钥、人工标注、授权材料与运行目录不提交。

## 运行与材料

作业要求见 [课程通知](作业要求/作业要求.md)。提交截止为 2026-12-24 23:59（北京时间），2026-12-25 汇报。

历史验收见 [2026-12-10 集成记录](INTEGRATION_20261210.md)：A 来源补全、C Windows 修复、B 离线包与 C 批量限制。
