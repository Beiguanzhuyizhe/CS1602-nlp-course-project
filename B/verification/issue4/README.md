# Issue #4：阶段性结果，尚未达到验收目标

从 main 8d45214 开始，固定输入 hash 4bcecd9fac66bb38531cda292f2d9bf24ec0122185ee38279d9a34a2007c6287。
没有使用 phase3 离线论文、人工下载或学校登录。原流程基线 40/60；加入公开仓库附件元数据恢复后，两次独立空缓存均为40/60，新增0、丢失0。目标43未达到，不能关闭issue。

新增 module_b.public_cold 包装现有 D/cold.py，读取公开 DSpace ORIGINAL 附件链接，并对每篇保存来源、最终URL、响应/失败类别和停止条件。拒绝访问就停止该路径，不绕过授权。

复现（根目录，使用安装好B/A/C及NumPy的环境，输出目录必须不存在）：

```powershell
python -m module_b.public_cold --a-handoff A/runs/lin_zhouhan_sources_20261210/handoff.json --out D/runs/recovery01
python -m module_b.public_cold --a-handoff A/runs/lin_zhouhan_sources_20261210/handoff.json --out D/runs/recovery02 --baseline D/runs/recovery01
python -m unittest discover -s B/tests -v
```

23项B回归通过，包括同域公开附件、拒绝访问停止和失败分类。完整响应留在本机 B/work/cold_recovery01/cache 和 cold_recovery02/cache，不提交Git。仅回放第一批响应时成功集合仍是40，网络异常没有响应缓存的失败会显示cache_miss，不声称逐项错误响应已完整回放。

剩余：寻找至少3篇可依法自动获取的新增版本，重跑两轮，并逐篇人工核对新增身份。当前没有新增论文可交人工检查。两次完整逐篇诊断见 failure_diagnostics.json；不能用离线包补齐公开达标数字。
