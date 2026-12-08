# A 模块已交付

模块目录：项目根目录下的 `A/`。

主案例为已确认的上海交通大学林洲汉老师。已实现身份消歧、代表作筛选、后续被引检索、作品去重、筛选审计、预算／重试／缓存、离线回放、JSONL／CSV 和严格交接契约。

真实数据结果：52 篇发表记录，按公开规则选出《A Structured Self-attentive Sentence Embedding》和 RASAT，扫描 477 条后续引用记录，最终保留 60 条候选，38 篇有尚未测试的公开全文 URL。

17 项测试通过；交接数据校验通过；离线回放网络请求为 0，交接与覆盖统计一致。

请在 A 目录先看：

- `README.md`：安装、直接运行、密钥配置、离线回放。
- `IMPLEMENTATION_STATUS.md`：当前进度、真实数字、限制与人工节点。
- `docs/REFERENCES.md`：实际使用的开源依赖与借鉴内容。
- `docs/HANDOFF.md`：交给 B／C／D 的接口。
- `runs/lin_zhouhan_final/raw/discovery_report.html`：可直接浏览的 A 发现报告。
- `runs/lin_zhouhan_final/raw/handoff.json`：当前完整交接数据。

本次使用匿名 Semantic Scholar 成功运行，暂时不需要密钥，不需要 DeepSeek API 或模型训练。OpenAlex adapter 已实现，但带 key 的真实运行尚待配置验证。本地 `.env` 已建好，可后续填写。

60 条是后续引用候选，尚未下载或核查正文，不能称为 60 条正向影响证据。首批 10 条候选审核队列已准备好，待 B 补正文后再由 C 与人工确认标签。
