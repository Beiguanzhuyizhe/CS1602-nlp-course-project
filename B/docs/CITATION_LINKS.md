# 引用关联诊断与引用组

citation_links.py不猜测新的参考文献编号映射，而是审核解析器已有链接。parse_tei保持规范正文不变，增加顺序定位、完整引用组及书目年份信息；extract保留原始语境，遇到冲突降级为ambiguous并记录link_diagnostics。

目前诊断：数学证明语境中的公式编号、书目多年份拼接、书目或正文作者年份与目标年份冲突，以及明确“exemplified by”等命名与目标缩写冲突。诊断覆盖已发现错例，并非所有解析错误；年份差异可能来自不同版本，因此降级而非删除。

支持[18,2]、作者年份并列及无方括号10,11。保留完整组marker，members只列解析器有明确target链接的书目；不按b10等ID推测真实引用编号。部分成员可能缺失。

真实最小TEI回归样本位于fixtures/citation_link_regressions.json。离线重建必须重新parse_tei，再extract；旧index未包含这些元数据，不能只换代码直接复用旧提取结果。B的validate也会重新检查verified链接是否有诊断冲突。

可运行`python -m module_b reextract --a-handoff <A/handoff.json> --package <旧B包> --out <新B包> --offline`。它先核查输入包hash，然后仅从包内结构化正文重建，不访问下载缓存或网络，不覆盖旧包。
