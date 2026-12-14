> **历史记录** · 下文保留当时的输入、实测范围和限制。当前运行请从[项目首页](../../README.md)进入，任务与验收见[协作说明](../../git-cooperate-readme.md)。

# B离线包接新版C的全量验收（2026-12-11）

本轮只运行与分析，未提交或推送代码。论文材料全部来自现有B离线包；首次语义推理由DeepSeek官方API完成，随后用录制响应在禁止模型网络调用的条件下完整回放。没有重新抓取论文，也没有执行D总装、身份查证或下一轮B补查。

## 固定输入与配置

- A：A/runs/lin_zhouhan_sources_20261210/handoff.json，60候选。
- B：B/runs/bc_recovery_offline_20261210/b_offline。B validate通过；40篇取得并解析全文，37候选context_ready、2候选context_unresolved、20候选fulltext_missing、1候选citation_not_found，共54条语境。
- C：本地fix/c-evidence-model-flow未提交补丁。backend=chat_completions、deepseek-flash、thinking enabled、reasoning_effort low、max_tokens 16384、max_attempts 2。
- 最终输出目录：C/runs/bc_full_model_20261211/，由Git忽略。

## 全量结果

| 项目 | 数量 |
|---|---:|
| 全部候选均有C状态 | 60/60 |
| 处理B现有语境 | 54/54 |
| 并列引用结构检查直接保留未知 | 18 |
| 实际API调用 | 36 |
| 一次调用成功并通过最终证据校验 | 36/36 |
| 模型判断supported | 30条语境，涉及22个候选/引用论文 |
| 模型正常判断insufficient | 6条语境 |
| 连同结构拦截后共insufficient | 24条语境 |
| 仅规则版supported | 0 |
| hybrid离线回放supported | 30 |

30/54是“模型标记支持且通过程序证据校验”的比例，不是准确率。22/60表示当前有至少一条受支持证据的候选比例。背景介绍也可以supported，不代表都采用了目标方法，更不代表正面评价。

受支持证据多标签计数：method_adoption 5、method_extension 1、result_comparison 10、resource_reuse 1、background 16；总数可超过30，因为一条可有多个标签。受支持证据29条neutral、1条positive。覆盖表还计入insufficient证据，因此其中neutral总数31、unknown 22，不能直接作为受支持评价分布。

默认规则在这批真实材料上仍为0，hybrid因此没有获得额外收益：可独立判断的案例都需要模型。不能因为加入了hybrid选项就宣称它比API更准或省调用。

36次实际API调用均成功，无截断、JSON错误、短引定位失败和重试。总计输入38672、输出64413、合计103085 tokens。max_tokens是上限，不是实际消耗。

## 真实例子与抽查

1. Token-Mixer：原文说明structured embedding layer [49]被用于继续编码文本。C输出method_adoption、neutral，证据句由程序精确定位。
2. ReFSQL：`We follow (Qi et al., 2022) to serialize the inputs.` C只确认沿用输入序列化，保留“不能证明复用全部RASAT”的限制。
3. RESDSQL：RASAT+PICARD出现在多模型数值行。C输出result_comparison、neutral，并因表头缺失请求更多语境；没有推断各列指标和优劣。
4. Unifying aspect-based sentiment analysis：相关工作明确描述Lin等的方法提升表现和可解释性。C输出background、positive；没有把背景介绍当成本文实际采用。

以下问题在真实材料中暴露出来，不能仅靠字段校验发现：

| 案例 | B材料/关联问题 | C本轮处理 |
|---|---|---|
| Two-Clustering，CTX_4961dd09bfd48f00ca0f788d | 把数学公式(46)关联到参考文献b45 | 识别数学证明语境，insufficient |
| Graphix-T5，CTX_d6576e10b2b6ec5c9648b1d6 | 书目将RASAT与Pasupat/Liang论文拼接；正文实际是2015年的TableQA | 指出作者、年份与目标不符，insufficient |
| A robust…，CTX_76e28f2edfd9b49434f88c8d | 正文点名RAT-SQL，书目关联却指向RASAT，疑似编号错配 | insufficient，要求核对原文 |
| A robust…的另外两条 | 无方括号的10,11和10,11,60,61没有被结构规则识别为组引用 | 模型识别了并列归属问题，均insufficient |
| Trigger-Guided LoRA | 引用只指向Embedding Similarity，缺少与目标句嵌入方法的明确关系 | insufficient，请求扩读 |

另有一条**支持判断仍值得质疑**：MICE to Meet You被标为method_extension，但模型自己的限制承认无法确认修改的是目标作品的结构化自注意力，还是一般自注意力概念。该条虽机械校验通过，仍应人工复核，不能直接拿来证明“扩展了目标方法”。这提示需要检查“结论与limitations是否互相冲突”。本轮没有为了提高数字而修改或删除该原始判断。

以上是逐例人工式阅读核对，非独立人工金标，未计算语义准确率。

## 接口、回放与剩余动作

C输出包validate通过。用同一批在线响应重新生成c_replay_verified，禁止模型联网，54条证据的语义字段、短引和位置与在线包完全一致。规则对照包c_rules_verified、混合对照包c_hybrid_verified也已保存。

49个候选仍有待执行动作：expand_context 21次、find_alternate_version 23次、verify_author_identity 10次；动作数量与候选数不同，一候选可请求多位作者身份查证。11候选当前无需动作。上述请求尚未执行，verified_identity_count=0。

run退出码2、manifest=partial是预期结果：B仍有20候选缺全文，且存在尚待核实的材料。它不等于API失败，也不等于C输出包无效。

Windows沙箱与在线运行临时目录的访问权限不同，第一次对照脚本读取在线目录时失败；改为在与在线运行相同的执行权限下重放后成功。它不是C证据判定失败。verification_output.txt保存最终核验日志。

可检查产物：summary.json、progress.json、evidence_review.json、c_online/raw/evidence.jsonl、c_online/raw/decision_requests.jsonl、c_online/raw/model_outputs、credential_scan.json。已扫描本次目录内所有文件，实际密钥匹配0；没有将密钥写入代码或提交Git。

## 建议的下一轮顺序

1. 先修B的引用定位：公式编号排除、混杂书目隔离、编号与真实参考文献映射，作者年份冲突时不能标verified。
2. 再修C的语义一致性：像MICE这样的限制若否定了目标特异性，应该降级或补查，不能同时肯定“扩展目标方法”。
3. 为并列引用增加分层策略，先识别无括号数字组合，再区分“共同背景”与“单篇方法采用/评价”，用真实标注样本评估后解除相应限制。
4. 执行已产生的B扩读并resume，检查新材料是否改变判断；缺全文与身份核验另列覆盖指标。
5. 独立人工标注固定样本，分别评估用途、评价、引用归属、证据充分性。支持数、接口通过率和语义准确率分别报告。
