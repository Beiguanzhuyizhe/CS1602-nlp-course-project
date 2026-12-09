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
| [D](D/README.md) | 编排、总装、报告与评测 | 已有任务书，待实现 |

A 当前主案例为林洲汉老师：2 篇代表作、60 条候选；正文核查为 0，尚不是最终影响力结论。入口为 `A/runs/lin_zhouhan_final/raw/handoff.json`，详细限制见 [A 进度](A/IMPLEMENTATION_STATUS.md)。

## 运行与材料

各模块独立 Python 环境。A 安装与验证按 [A README](A/README.md)；B/C/D 的命令目前是待实现规格。不要上传本机 `.env` 或虚拟环境。

作业要求见 [课程通知](作业要求/作业要求.md)。提交截止为 2026-12-24 23:59（北京时间），2026-12-25 汇报。

最新验收见 [2026-12-10 集成记录](INTEGRATION_20261210.md)：A 来源补全、C Windows 修复、B 离线包与 C 批量限制。
