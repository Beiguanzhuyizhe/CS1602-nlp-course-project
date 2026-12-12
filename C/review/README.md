# 引用归属人工验收队列

## 本地图形界面

在仓库根目录运行（仅使用Python标准库，不需要API key）：

```powershell
& B/.venv/Scripts/python.exe -X utf8 -B C/review/app.py
```

然后用普通浏览器打开 http://127.0.0.1:8765 。宽屏下为队列、原文、判断三列；窄屏可上下滚动。服务只监听本机，关闭运行终端即可停止。端口被占用时可加`--port 8766`。

默认读取最终验收目录C/runs/bc_attribution_full_20261211的evidence_review_final.json与b_final_verified_path.json，后者指向保留原文的最终B包。这些运行包不在Git中；复制项目到其他电脑时须另带相应离线包。可用`--run <目录>`指定具有相同导出结构的其他轮次。

默认显示24条边界样本，可切换全部60条当前语境。没有正文的候选不混入这个队列。先选择正面/负面/中性/缺证据，自动保存后再显示模型结论、理由、限制和原文短引；可打开原始PDF核对。数字1–4选标签，左右方向键翻页。

人工记录默认保存在C/runs/manual_review/annotations.jsonl（受Git忽略）。每次修改追加一条历史，保留initial_label与initial_blind；刷新或重启可恢复。按标注人和数据指纹隔离不同批次。导出按钮将当前标注人的最新记录另存为同目录export-*.json，不下载到其他文件夹，不覆盖机器判断。

四分类对照规则：模型support_status不是supported时记缺证据；其余按sentiment对照。mixed单独显示且不计四分类一致率。页面顶部的一致率采用“本页面未提前查看模型的首标”，修改后的当前一致情况另在卡片显示。它是人工与模型的一致程度，不是独立金标准准确率；你已从此前讨论知道结论的案例，也不能据此视为严格盲标。

浏览器冒烟测试使用单独标注人“界面测试（非人工金标）”，不计入“我”的进度，也不作为真实人工标签。当前交付页面已切回“我”，为0/24。4项界面数据测试通过，并已在浏览器验证首次隐藏、保存、修改历史、刷新恢复、导出和60条队列切换。

界面文件为app.py与index.html；测试运行`python -m unittest discover -s C/review -p test_*.py -v`。本轮界面修改未提交、未推送。

## 原始盲标队列

citation_attribution_queue.jsonl是24条固定真实语境，标注字段均为null，不是金标。包含公式误引、混杂书目、RAT-SQL/RASAT、MICE、表格、组引用及普通采用等边界案例。队列不包含机器预测；抽样为优先边界案例后按context_id补齐，不是随机样本，不能用它估算总体分布。

请两位组员各自复制一份，在看模型结果前独立填写annotation字段，再讨论裁决。先判断引用是否找对目标，再标用途、评价和支持程度；保留原文证据。shared_group只表示共同背景，不等于单篇采用或正面评价。negative和mixed必须明确针对目标，不能把对整个技术类别的批评分给某篇论文。

原文过长可先看callout附近，但涉及歧义时应读完整quote，并按location和source_url核对文档。填写annotator、annotated_at与reason，勿覆盖另一个人的初标。原始机器包位于本地C/runs/bc_attribution_full_20261211/c2_final，仅在独立初标后查看。

当前没有已完成的独立人工标签，因此语义准确率未计算。方法与评价边界参见../docs/annotation-guide.md。
