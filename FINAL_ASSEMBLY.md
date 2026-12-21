# 总装与交付手册

## 第四阶段交付范围

[冻结摘要](A/verification/phase4.json)对应新选样，旧包结果单列。网页入口与 `oneclick.py name` 共用调查逻辑。对完整的第四阶段公开运行，执行 `python D/oneclick.py replay-run --source D/runs/phase4_final --out D/runs/check04`，使用未占用的新目录。核对 `comparison.json` 的七项、93 条记录和零外部调用。展示包用于阅读，模型缓存、PDF、授权材料和个人标注不随包分发。

本次已验收组员分支、同池选样、公开补查、网页入口、断点恢复和离线复现。40 条独立双标及辅助裁决分开保存，尚无完整组间人工仲裁。课程设计报告和汇报材料另行准备。以下清单保留第三阶段复测操作。

D 维护正式入口 [D/investigate.py](D/investigate.py)。先读[根目录环境说明](README.md)，再按 [D 运行手册](D/README.md)选择路径。历史演示基线为 [phase3-20261214](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/tree/phase3-20261214)。[早期总装任务书](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/blob/phase3-20261214/FINAL_ASSEMBLY.md)仅供回溯。

## 1. 选择验收范围

| 要验证什么 | 准备材料与操作 | 可以得出的结论 |
|---|---|---|
| 固定输入 | 克隆后执行 `python D/baseline.py` | 文件指纹、2 篇代表作、60 条候选一致 |
| 公开全文冷启动 | 按 [B 说明](B/README.md)运行 `D/cold.py`，使用空目录 | 固定候选在本次联网中的获取与初步解析，未测正文引用定位 |
| 完整在线调查 | 准备学者配置、GROBID 和模型服务，使用新 B 包路径、输出与空缓存 | 本次从学者发现到报告的实际结果。来源更新时候选可能变化 |
| 中断续跑 | 保持输入、代码、配置、缓存和输出不变，原命令追加 `--resume` | 已完成记录能否复用，检查新增请求及失败项 |
| 固定调查回放 | 按权限取得原始组内包，执行 [D 离线步骤](D/README.md) | 是否重现该批原文、判断和统计。不能据此推算实时下载率 |
| 授权补充 | 仓库外单独运行 `D/library.py` | 单列本地覆盖和人工意见，禁止外发或混入公开包 |

## 2. 主流程与检查点

1. **A** 用主页、机构和论文锚点确认学者，交接[补全来源的候选](A/runs/lin_zhouhan_sources_20261210/handoff.json)。D 重新发现时检查候选和两篇作品的 ID 组合。更换调查对象要换配置和输出。
2. **B** 核验全文版本、书目及正文引用。先验证 B 包中的文件与输入哈希，再查看候选覆盖和未定位原因。第三阶段包有 42 份解析文档，对应 41 篇独立论文。
3. **C** 由 D 按语境调用。原包 83 条段落与扩读记录中选出 63 条，隔离 4 条后对 59 条判断。查看具体证据时从 `evidence_review_final.json` 回到 B 的引用标记和原文位置。核对原作贡献和引用者身份要分别留证。
4. **D** 生成 `report.html`、`claims.json`、`people.json`、`summary.json` 和 `execution.json`。按 `cases/` 查看检索、复核与停止原因。辅助身份另查 `supplemental_identities.json`。接口详见[现行映射和 v1 契约](INTERFACE_CONTRACT.md)。

## 3. 合并前回归

以下 PowerShell 命令在已安装项目依赖的仓库根目录运行。每组都应显示 `OK`。第四阶段在新环境共通过 316 项，其中包含 A 核验与 C 标注工具。

```powershell
python D/baseline.py
python -m unittest discover -s A/tests -v
python -m unittest discover -s A/verification -v
python -m unittest discover -s B/tests -v
Push-Location C
python -m unittest discover -s tests -v
Pop-Location
python -m unittest discover -s C/review -v
python -m unittest discover -s D -v
```

有完整包且已生成 replay 时再做下列检查。

```powershell
python -m module_b validate --a-handoff A/runs/lin_zhouhan_sources_20261210/handoff.json --package D/runs/phase3/b
python D/baseline.py --reference D/runs/phase3/verified --replay D/runs/replay
```

预期 B 包校验通过，63 条语境的关键判断和短引一致。另核对作者、影响汇总和报告中的链接，离线运行 `run_calls` 应无新增网络或模型调用。若本次改动有意改变判断，保留原基线，提交逐例差异和原文依据。

## 4. 交付前逐项复核

- [ ] **版本与数据**。登记提交、输入指纹、依赖、模型、提示词、配置和来源时间。真实调查与测试夹具、公开与授权、开发与独立评测分开。
- [ ] **证据**。主要结论可回到版本和原页或段落。多版本、多处引用按论文对去重。明确贡献范围、评价对象、组合结果限制和未知项。头衔和发表时间分别记录。
- [ ] **决策**。选取一个真实补查、修正或停止案例，展示原始输入、触发原因、新证据和最终判断。例如查看 DimeRec 重复查询停止的记录，和后续单独复核的意见分开。
- [ ] **评测**。A 组织独立双标与裁决，C 维护口径，D 汇总。保留初标、分歧和修订依据。开发集一致率不得写成独立准确率。
- [ ] **复现与发布**。检查新机器安装、在线运行、断点恢复、离线回放和证据跳转。移除密钥、认证信息、授权原文、个人标注与缓存。保留原始结果，修订另存。
- [ ] **课程材料**。按[作业要求](作业要求/作业要求.md)备齐课程设计报告 PDF、原始调研报告与证据、代码与复现说明、课堂 PPT 和完整案例。报告注明分工及 AI 使用。

按[协作说明](git-cooperate-readme.md)将问题交给对应模块。当前未验收项以各模块状态和 [Issues](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues) 为准。
