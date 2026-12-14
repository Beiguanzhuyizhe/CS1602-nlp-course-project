# C-01 · 贡献归属复核

使用固定输入 `phase3-20261214`，59 条有效、4 条隔离。原始输出保留在组内包。以下从仓库根目录运行，先安装 A、B、C 和 NumPy。使用新输出目录，给模型调用缓存做副本，避免覆盖录制提示词。

```sh
python D/baseline.py --reference D/runs/phase3/verified
python -c "import shutil; shutil.copytree('D/runs/phase3/cache', 'D/runs/cache-c01')"
python -B D/investigate.py D/runs/phase3/b D/runs/c01 --spec D/runs/phase3/input.json --discovery-cache D/runs/phase3/discovery_cache --active D/runs/phase3/active.json --requested D/runs/phase3/requested.json --cache D/runs/cache-c01 --mode offline --corroboration D/runs/phase3/identity_supplement.json --focused-review
python C/check_contribution.py D/runs/phase3 D/runs/c01 --cache D/runs/cache-c01
```

## 判读及兼容性

- 未开开关时沿用原始链路和请求指纹。开启后先读取本处原句、已有位置提示和贡献档案。原句必须能在当前语境唯一定位并含引用标记。检查评价主体、实现动作、发布者和具体结构，避免把概念或方向等同于方法。使用同一资源和采用方法需要两份独立证据。
- 遇到贡献归属疑问时调用已有双向检索。每轮在引用方和目标方分别使用 BM25 与 BGE-M3，沿用向量降级、全局预算、每处 10 轮和 20 次文档检索限制。重复查询、连续两轮没有新材料即停止。重要争议仍在时最多一次聚焦复核，重新定位原句。格式修复另记，不投票。授权全文仍禁止联网。
- 保留原有的 `impact` 三值。实验增加 `dimension_status`，用途、态度、贡献和影响分别标记 known、unknown、pending、technical_failure。未确认的贡献不妨碍报告已知的中性态度。公式核验成功时在对应 `cases/<context_id>.json` 保存 `formula_check`，引用侧按 PDF 单页字符偏移、目标侧按 PDF 全文偏移定位。不得将两者当作 B 解析文本偏移。
- D 导出检查原文、文档哈希、目标原文及短引。检查脚本另对照固定样本 ID 和原页公式，按语境 trace 中唯一模型响应 ID 汇总回执。下表不含贡献档案生成、作者检索或向量的历史 token。

## 开发集离线结果

| 指标 | 原版 | 聚焦核验 |
|---|---:|---:|
| 背景 / 比较 / 采用 / 扩展 / 资源 / 其他 | 41 / 12 / 3 / 1 / 0 / 2 | 41 / 12 / 4 / 0 / 0 / 2 |
| 中性 / 正面 / 负面 / 混合 / 未知 | 56 / 2 / 1 / 0 / 0 | 55 / 3 / 1 / 0 / 0 |
| 确认 / 未观察到 / 未知 | 7 / 51 / 1 | 7 / 52 / 0 |
| 影响未知率 | 1/59 | 0/59 |
| 确认项原文可定位 | 7/7 | 7/7 |
| 回查轮数 / 文档动作 | 4 / 8 | 1 / 2 |
| 判读链路唯一缓存响应 / 历史 token | 76 / 207623 | 63 / 151605 |
| 本次新增远程请求 / token | 0 / 0 | 0 / 0 |

两个版本均为 deepseek-v4-flash 已录响应，使用同一 BGE-M3 缓存。新流程中没有未解决的重要争议触发额外模型复核，失败和次数上限用合成回归验证。两次运行确认数相等，成员有变化。

## 逐案依据与剩余风险

- DimeRec 第 5 页列举可选机制，保留背景。第 6 页正文明确使用自注意力，式 16、17 先以两层 Tanh 网络和 Softmax 形成权重，再用转置权重对序列加权。Lin 第 3 页式 6、7 也先生成多行注意力权重，再乘隐状态矩阵。前者额外加入位置输入，权重方向也有差异。文献 [18,2] 并列，另一项是 Cen 等的 Controllable Multi-Interest Framework for Recommendation。由未知改为中性组件采用，保留共同来源，无法分离两篇的贡献，更无法据此宣称首次发明、完整复现或扩展。
- Trigger-Guided LoRA 第 3 页式 4 为归一化点积。使用相似度清楚，未证实指标源自 Lin，保留背景中性。MICE 仅涉及通用注意力，仍为背景中性。Cropformer 只称借鉴概念，Symphonym 延续方向，两者改为其他，撤去影响确认。
- RASAT 综述相邻两句有明确的群体性能肯定及回指支持文献，短引扩展到两句，改为组级正面。该归属较弱，优先交人工核查。单纯并列和组合得分不能据此归到 RASAT 单篇。Graphix-T5 的较好表现指向引用方，仍为中性对比。未重复请求模型测量波动。
- 公式匹配目前只覆盖能提取文本的这一类注意力结构。扫描件、不同数学记法和其他语言可能漏判。Token-Mixer 与标签特征矩阵案例仍需核实具体结构，不能凭短引可定位认定判断正确。独立双人裁决后再按 #10 计算情感准确率、用途 Macro-F1、影响精确率和召回率，按类别列分母和未知率。
