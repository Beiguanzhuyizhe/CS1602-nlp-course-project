# C · 本地人工复核

先按 [D 运行说明](../../D/README.md)准备 `D/runs/phase3`。克隆 Git 只能取得代码和早期边界队列，打开真实语境还需要相应的 B 包、机器判断和原文索引。本页使用 Python 标准库，无需模型密钥。

## 分组复核

Windows 双击根目录 [review.bat](../../review.bat)，或从仓库根目录运行下方命令。默认打开 http://127.0.0.1:8771/ ，终端按 Ctrl+C 停止。

```powershell
python -B -X utf8 C/review/groups.py
```

[groups.py](groups.py) 使用 `phase3/verified` 和 `phase3/experiment/case_comparison.json`，显示 59 条有效语境。优先复核取旧标注与 E6 情感分歧、E1 与 E6 影响判断变化的并集。有无本机旧标注会改变组别和数量，其他人无需复制个人记录来凑齐队列。持久化文件为 `C/runs/manual_review/annotations-phase3-recheck.jsonl`。

## 复核另一轮调查

```powershell
python -B -X utf8 C/review/app.py --run D/runs/replay --port 8769
```

先生成 `D/runs/replay`，或将 `--run` 改为 `D/runs/phase3/verified`。浏览器打开 http://127.0.0.1:8769/ 。显式指定 `--run` 可避开脚本默认的早期运行目录。需要 `evidence_review_final.json` 与 `b_final_verified_path.json`，后者的路径相对于仓库根目录，必须指向仓库内匹配的完整 B 包。这个入口按所选运行加载，固定运行含 63 条记录，含隔离项。

- 有 `impact` 字段时使用 [v2.html](v2.html)，分别标用途、情感和影响。默认保存到 `C/runs/manual_review/annotations-v2.jsonl`。可用 `--out` 指定另一个本地文件。
- 早期格式使用 `index.html` 和 `annotations.jsonl`。仓库里的 [24 条边界队列](citation_attribution_queue.jsonl)用于选样，没有人工标准答案。
- 以页面保存反馈为准。每次保存追加历史，按数据指纹、标注人和语境分开。首标及是否提前查看过模型会保留。导出写在记录文件旁边。不要提交标注、备份和导出文件。

对同一运行、同一标注人做开发检查时，用 `python D/evaluate.py D/runs/replay C/runs/manual_review/annotations-v2.jsonl --reviewer 我`。它筛选 v2 首标、数据指纹和标注者，排除原始边界队列 ID。若结果为 0 条，先检查记录文件、运行和姓名是否对应。独立双人评测另行组织，见[标注规则](../docs/annotation-guide.md)。

页面回归命令为 `python -m unittest discover -s C/review -v`。
