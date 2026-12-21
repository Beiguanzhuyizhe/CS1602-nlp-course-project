# C · 判断引用用途、评价与影响

## 第四阶段 · 如何判断

[网页与姓名入口](../D/README.md)使用 `--evidence-policy`，冻结版本为 7。逐处保留原文、证据位置、判断维度与缺证原因。结合摘要、文类、章节、同篇其他位置和原作贡献，区分读者使用的组件、比较的对象和实际被评价的对象。检查表格时核对行名和引用编号。共引中明确覆盖整组的评价保留组级范围，单纯并列不推断肯定。使用资源与采用方法各需独立证据。先校验引用归属，再按“引用论文 × 目标论文”合并影响关系。

冻结调查有 92 处有效语境，22 处确认影响，合并为 18 对。情感与影响分别计数。盲标对照的参考标签来自辅助裁决，详见[状态](IMPLEMENTATION_STATUS.md)。以下也保留旧版对照入口。

第三阶段固定包的默认离线复现保留旧逻辑。可用 `--focused-review` 核查贡献范围，`--paper-context model --stage judge` 单独对照同篇位置。


从 B 给出的具体引用位置出发，C 判断后续作者在做什么、怎样评价目标论文、能否确认实质影响。D 负责把模型、检索、作者核验和报告串起来。

[验收状态](IMPLEMENTATION_STATUS.md) · [模型和校验流程](docs/model-flow.md) · [人工判定规范](docs/annotation-guide.md) · [复核网页](review/README.md)

同一论文多次引用的两种实验入口、逐案结果和缓存限制见 [C-02 同篇关联](docs/occurrences.md)。
固定公开包配对实验使用 [run_paired.py](run_paired.py)，默认只读缓存。两组首次请求仅相差同篇提示，比较工具会核查模型版本、两侧短引和其他位置的标记偏移。

## 选对入口

| 目标 | 入口 | 输入与产物 |
|---|---|---|
| 复现正式调查 | [D/investigate.py](../D/investigate.py) 直接调用 [inquiry.py](src/module_c/inquiry.py) 和 [scholar.py](src/module_c/scholar.py) | 使用 B 包、代表作档案与模型响应，生成每处语境判断、作者核验和报告 |
| 查看单个配置或比较实验 | [D/ablation.py](../D/ablation.py) | 冻结同一批语境，对比规则、模型、校验、双向检索与复核 |
| 检查早期文件接口 | `python -m module_c` 的 `run / tool / resume / validate` | 读 A、B 文件，生成 v1 的 `manifest.json`、`raw/` 和可恢复状态 |

### 只有 Git 代码时

先按[根目录说明](../README.md)安装联调依赖。下面的 PowerShell 命令从仓库根目录开始。进入 C 目录后，测试才能直接导入本地 `fixtures`。样例只用于检查程序，不能计入调查覆盖率。

```powershell
Push-Location C
python -m unittest discover -s tests -v
python fixtures/build.py --out runs/doc_demo
python -m module_c run --offline --a-handoff runs/doc_demo/a.json --b-package runs/doc_demo/b0 --config runs/doc_demo/config.json --out runs/doc_demo/c0
python -m module_c validate --a-handoff runs/doc_demo/a.json --b-package runs/doc_demo/b0 --package runs/doc_demo/c0
Pop-Location
python -m unittest discover -s C/review -v
```

重跑时替换整组 `runs/doc_demo` 路径，保留原输出。兼容入口的 [默认配置](configs/default.json)使用规则。[模型配置样例](configs/model.example.json)读取 `C_MODEL_NAME`、`C_MODEL_ENDPOINT`、`C_MODEL_API_KEY`，仅供该入口使用。`resume` 接收工具结果和新累计包，保留历史证据。旧接口字段见[公共契约](../INTERFACE_CONTRACT.md)。

### 持有组内原始离线包时

按 [D 的离线复现步骤](../D/README.md)生成 `D/runs/replay`。可先只查看原包的统计。

```powershell
python D/baseline.py --reference D/runs/phase3/verified
```

预期 59 条有效、4 条隔离。定位失败时先查 `stop_reason` 和 `cases/<context_id>.json`，再回到 `source_quotes` 所指的 B 语境、版本与页码。`people.json` 和 `supplemental_identities.json` 分别保存自动核验与辅助证据。`module_c validate` 只适用于旧版 C 包。

### 贡献归属实验

通过 D 的 `--focused-review` 运行 [C-01 贡献核验与回放对照](docs/contribution-review.md)。默认仍能回放原版。

### 重新调用模型时

正式调查由 [D/services.py](../D/services.py)读取 `DEEPSEEK_API_KEY_FILE` 与 `EMBEDDING_API_KEY_FILE`，默认使用 `deepseek-v4-flash` 和 `BAAI/bge-m3`。在线、离线、部分联网、调用上限与断点续跑见 [D 说明](../D/README.md)。仅将允许外发的材料交给这些服务。

## 怎样读结论

- `usage_labels` 记录用途。方法采用与资源复用各自需要证据，比较基线与采用方法也分开。
- `sentiment` 记录态度。中性采用可以产生影响。共同肯定一组研究可以记正面，保留 `shared_group` 限定。
- `impact` 记录这处证据能否支持影响。`confirmed` 为系统判定，`not_observed` 表示当前语境未体现，`unknown` 表示证据不足。报告按论文对去重。
- `support_status` 和 `sufficiency` 说明本地证据能支持哪些维度。短引能定位、模型已判读、真人已裁决是三件不同的事。

[课程报告 C 节草稿](docs/report-c.md)汇总实测与例子。下一步按 [#6](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues/6) 和 [#7](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues/7)验收。
