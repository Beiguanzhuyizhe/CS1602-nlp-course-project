# D 模块交接状态

截至 2026-12-14，固定样本联调、对照实验和本机离线复现完成。双人裁决、换机测试和课程发布仍待接手。当前调查版本不兼容旧 C manifest 的直接消费。

2026-12-20 在 Linux 云环境、提交基于 `main` `8d452140da7ee09a0c52ccefe807aa3442c38b87` 补了新环境入口。本次实际完成：`python D/baseline.py` 通过；安装依赖后原 D 35 项通过，加上新入口测试后 `python -m unittest discover -s D -v` 为 43 项通过；新增一键入口、依赖检查、凭据示例和错误定位。本次未完成：组内 `phase3_local.zip` 与 `D/runs/phase3` 不在本环境，因此没有做 63 条离线回放比对；没有 DeepSeek / BGE-M3 密钥，因此没有做 60 条在线联调、姓名入口全流程或中断恢复计费核对；本环境 GROBID `http://localhost:8070` 不可达；没有另一台组员机器，因此没有换机记录。

## 1. 已完成内容

D 将学者配置、A 的消歧和筛选、B 的正文、C 的语境判断与身份核验接到同一入口。报告提供 Canvas 关系图、筛选、回查轨迹、原文页和可打印证据索引。公式与错指隔离，资源复用、方法采用独立举证，影响按代表作与引用论文去重。

## 2. 真实运行数字

固定林洲汉两篇代表作和 60 条候选。两份统计的范围不同，禁止直接相加。

|范围|结果|
|---|---|
|公开调查包 phase3|41 篇全文，63 段定位，隔离 2 处公式和 2 处指代冲突。剩余 59 段均有用途，56 中性、2 正面、1 负面|
|用途|背景 41、比较 12、采用 3、扩展 1、其他 2。资源复用 0|
|影响|7 对有正向影响线索，含概念借鉴和研究方向延伸。51 段未体现，1 段未知。判断尚未独立裁决|
|作者|61 条作者记录，自动确认 1 名，另有辅助核实 1 名。8 个原请求全部处理。AAAI 目录、ACM 2024 年度公告可用|
|本机补充|8 篇 Springer、2 篇 ACM，共 51/60 篇定位，新增 11 段仅经本地规则，全部未知。9 篇仍缺全文。该目录不进入公开包|

旧标注 24 条中有 20 条有效同 ID 样本可比。E1 情感一致 15/20，E6 为 16/20。类别分布为中性 15、正面 5，只作开发集。主运行和实验共用的本轮服务账本记录 144 次模型、10 次向量请求及 363322 Token，含试跑。网页与作者元数据另计。不能把热缓存时间作为冷启动耗时。

## 3. 实际过程中的证据触发动作

DimeRec 触发一轮双文档检索，因重复查询停止，影响未知。Trigger-Guided LoRA 在三轮后只保留背景，未证明原方法采用。Graphix-T5 的断行和连字修复后定位成功，列为对比。Symphonym 的引用来自 arXiv v1 第 6 页，只支持研究方向延伸。

## 4. 测试与复现

见 README 开头。固定快照 E0–E6 和深度 0/1/3/5/10 已执行。3、5、10 的标签逐条相同。实际 2 段启动检索，共 4 轮、8 次文档检索。完整模式和 E6 判断一致，离线重跑外部调用 0。本次主干回归共 110 项通过，其中 D 35 项，命令见[总装手册](../FINAL_ASSEMBLY.md)。Edge 已核查正面筛选两条及原文跳转第 4 页。

## 5. 开源使用

沿用 PyMuPDF、lxml、NumPy、requests 与 A/B 依赖，前端使用原生 Canvas。模型服务使用 deepseek-v4-flash 和 BAAI/bge-m3。外部服务与出版商材料不随代码发布，代码包中无密钥。

## 6. 待人工与其他模块接续

### 6.1 最终组装出口索引

推荐本地包 phase3_local.zip，解压后使用 D/runs/phase3/verified/report.html、claims.json、people.json、supplemental_identities.json、summary.json、execution.json、evidence_review_final.json。experiment 下有实验报告、逐例比较、CSV 和配置。missing.json 记录公开来源失败。包仅限有权限的人员本机复现，禁止直接上传。

### 6.2 A/B/C 实际接线方式

仓库根目录、Python 3.12，统一安装 A、B、C 和 NumPy。D/investigate.py 从 A 重新筛选并校验 B 快照的边集合，直接调用 C 的 inquiry 和 scholar。缓存以请求指纹隔离。--resume 复用同配置已完成的语境。全新采集需要 A/B 的联网服务和 GROBID，第三阶段复现采用已有 B 包。

### 6.3 待人工事项

按 [#10](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues/10) 由 A 组织独立双标和分歧裁决，D 参与盲标并在裁决冻结后用 `score.py` 对实验副本重算。人工复核唯一的组级负面、概念借鉴、组件采用和版本差异。保留原始判断与修改理由。最终提交前按课程要求筛选可分发的证据材料并换机测试。

## 7. 已知限制

ACL、IEEE、CCF 目录直接访问失败或正文不可用。CCF 身份使用机构主页和补录公告摘录，获评晚于论文发表。作者姓名未匹配不能证明没有头衔。语义判断需要人工核实，尚无独立准确率。第三阶段未重新从零搭建 GROBID 环境，未完成旧契约的全部发布校验。授权材料禁入在线链路。

[#8](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues/8) 的代码入口已补：`D/oneclick.py`、`D/doctor.py`、`D/.env.example`、`D/run.sh`、`D/run.ps1`。仍需在有离线包、密钥、GROBID 和另一台机器的环境验证姓名入口、固定 60 条在线联调、中断恢复、无网络回放和 `python D/baseline.py --reference D/runs/phase3/verified --replay D/runs/replay`。缓存缺失现在会中止，不再写成未知结论。换机结果仍待记录。[#9](https://github.com/Beiguanzhuyizhe/CS1602-nlp-course-project/issues/9) 在分支 `feat/d-dashboard` 处理，本分支不改展示页。现有静态看板只覆盖其中一部分。

### 12月13日补测

固定第三阶段 A 的60条候选，D/cold.py 首次无历史缓存解析35条。修复姓氏紧跟单位数字后，同批响应恢复 LiSA、ReFSQL 至37条。新增 MDPI 公开附件、WARSE HTTPS 后再次空缓存联网解析40条，433次 web 调用，36条文件哈希与旧包一致。原41条中尚缺 Enhanced Text-to-SQL 的作者主页版本。该测试未重跑 GROBID、定位和判读，不能与授权补查相加。复现命令见 README。
D/recheck.py 对5条公开争议独立核对，两侧10处原句定位通过，离线回放一致。DimeRec 第6页支持组件采用，第5页只列出备选方案。综述图2的组级评价需结合图表裁决。复核与原始标注独立保存，未纳入正式模型准确率。unittest discover 分别运行 A/tests、B/tests、C/tests、C/review、D 共110项通过。

### 共同基线 phase3-20261214

运行 `python D/baseline.py --reference D/runs/phase3/verified` 可检查固定输入及语境分布。59条有效语境中26条有章节分类，4条标为综述、8条为benchmark，47条类型未知。11组多次引用涉及29条语境。现有编排按候选分组但逐条独立判断。章节与综述核准见 #5，同篇摘要关联见 #7，双篇全文复核仍为独立工具。复现比对命令见 README。模型首次判断三次重复测试中57/59的情感一致，旧20条开发集单次和投票均15条一致，保留按争议补证据的路线。
