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

## V2 优化与两轮全新空缓存实测

保持B-02暂停。本轮固定输入和两轮代码hash均相同，代码SHA见 v2_comparison.json。
每轮使用不存在的新输出目录，由程序创建空cache；没有删除历史对照，没有读取历史缓存、phase3离线论文或学校登录材料。

- 增加Semantic Scholar DOI、HAL DOI和OpenAlex search元数据检索；仍严格核对标题、作者与年份，下载后沿用全文身份与完整性检查。
- 元数据提供方限速；收到429后冷却，不换身份或绕过访问限制。
- 保存本轮全部最终响应及技术异常的receipt；回放直接读取receipt并校验hash，缺记录明确cache_miss，不访问网络或旧论文。
- 新增回归覆盖：响应/异常离线回放、丢失缓存、内容篡改和错配身份拒绝。25项B回归通过。

结果：两轮分别40/60，耗时约136.75秒、124.84秒；相对原40篇基线新增0、丢失0。第一轮回放60条状态和成功文档hash全匹配，新增网络调用0。
因此本轮改善的是检索路径、限速与可复现性，未提高实际获取数量；43篇目标仍未达到，不能关闭issue，也没有新增论文需要真人核对。

完整本地输出在原工作区 B/work/b01_v2_cold01、b01_v2_cold02；对应diagnostics.json逐篇保留原因和停止条件。紧凑对照与失败记录在本目录 v2_*.json，全文和响应缓存不入Git。

复现：

```powershell
python -m module_b.public_cold --a-handoff A/runs/lin_zhouhan_sources_20261210/handoff.json --out B/work/v2_new01
python -m module_b.public_cold --a-handoff A/runs/lin_zhouhan_sources_20261210/handoff.json --out B/work/v2_new02
python -m module_b.public_cold --a-handoff A/runs/lin_zhouhan_sources_20261210/handoff.json --out B/work/v2_replay --replay-cache B/work/v2_new01/cache --baseline B/work/v2_new01
```

两轮的下载与初步解析在此合并计数；引用定位和C判读没有在本轮测试，不能将40解释为40条引用已定位或已判读。
