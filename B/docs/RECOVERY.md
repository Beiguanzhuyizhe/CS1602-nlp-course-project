# 按失败原因恢复全文获取

本文说明 `module_b run` 的 [recovery.py](../src/module_b/recovery.py) 路径。[默认配置](../configs/default.json)和 [D 使用的配置](../configs/recovery.json)均启用恢复。`configs/enriched.json` 保留作早期对照。恢复队列每篇最多 8 轮，临时错误单个请求最多尝试 2 次（含首次）。这个上限不覆盖首次 PDF 尝试或 D 另行编排的公开来源搜索。

处理顺序：原有 PDF 路径 → 对响应分类 → 已声明 PDF/跳转链接 → PMC 官方 XML → DOI 元数据替代位置 → 停止并保留未知。禁止覆盖旧包。

- 正常 PDF 继续用已有 GROBID 流程。
- HTML 保存页面标题、最终地址、状态、类型和下一步动作；识别 citation_pdf_url 与声明式跳转。已访问地址不重复排队。
- 有明确文章身份、方法/正文小节与引用链接的结构化 HTML 可以转为规范正文。摘要、参考文献列表和购买页不算全文。当前 HTML 适配器只覆盖具有明确 section/data-title 结构的布局，其他布局标为不支持。
- 原 URL 含 PMCID，或 DOI 经官方 ID Converter 得到 PMCID 时，尝试 PMC OAI-PMH 完整文章 XML。核对文章 DOI 与题名，解析 body、ref-list 和 xref；不把 abstract 代替 body。
- XML/HTML 没有 PDF 物理页，page_count/page_start/page_end 为 null，以 section/paragraph_id 回查。沿用公共契约的网页位置 kind=html，实际 media_type 分别为 application/xml/text/html；不会伪造 PDF 页码。
- 403 不反复重试同一地址；超时、连接失败、429 和临时服务错误有限重试。公开版本找不到时输出 stop_with_unknown。没有实现登录、付费权限绕过或自动浏览器接管。

acquisition_attempts.jsonl 增加兼容的诊断字段：final_url、status_code、content_type、page_title、page_kind、response_sha256/response_path、next_action 和停止原因。响应字节随包保存，既可检查真正返回的内容，也可通过已有 hash 规则检查是否被改动。

PDF 缓存与恢复 HTTP 响应缓存在配置的 cache_dir；恢复缓存带 -recovery 后缀。--offline 只读缓存、不发网络请求。跨机器从头重放需复制缓存；已生成的文档包及 assets 可直接离线 validate、扩读和交给 C，不需要网络。

固定候选的公开冷启动另走 [D/cold.py](../../D/cold.py)，组合 A 的公开版本检索与 B 的替代版本、附件及 PMC 处理。命令、产物差异与缓存要求见 [B 运行说明](../README.md)。早期实测见 [12 月 10 日记录](../../INTEGRATION_20261210.md)。

官方接口依据：https://pmc.ncbi.nlm.nih.gov/tools/developers/ 、https://pmc.ncbi.nlm.nih.gov/tools/oai/ 。不依赖已停用的旧 OA Web Service。
