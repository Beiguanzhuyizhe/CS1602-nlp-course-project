> **历史记录** · 下文保留当时的输入、实测范围和限制。当前运行请从[项目首页](../../README.md)进入，任务与验收见[协作说明](../../git-cooperate-readme.md)。

# 开源参考与实际使用记录

记录日期：2026-12-06。区分“运行依赖”“API 服务”“借鉴思想”，避免把读了 README 写成复现了完整系统。

| 来源 | 推荐度 | 实际使用 | 落点／保留的限制 |
|---|---:|---|---|
| [Semantic Scholar Academic Graph API](https://www.semanticscholar.org/product/api) | 4.5/5 | **真实运行数据源**；作者详情、发表列表和后续 citations 分页 | providers.S2；主页给出 ID 后再确认。匿名共享限流，数据仍需正文核查 |
| [OpenAlex API](https://help.openalex.org/api/) | 5/5 | 已实现 adapter；本次匿名作者查询 429，尚未完成带 key 的端到端实测 | providers.OpenAlex；`cites` 查询后续论文，记录 cursor 与上限，不查询目标的参考文献冒充后续被引 |
| [PyAlex](https://github.com/J535D165/pyalex) | 4.5/5 | **实际安装 0.21、实际 import**；使用 Authors/Works 的 search/filter/sort/url 构造请求 | 不重新手拼复杂 filter；自有 Transport 管理缓存、凭据、预算和日志。已读上游 README、api.py 和 MIT LICENSE；安装版本锁定 |
| [Pydantic](https://github.com/pydantic/pydantic) | 5/5 | **实际运行依赖**，严格数据模型、交接交叉引用验证、JSON Schema 导出 | models.py；拒绝额外字段、悬空 work ID 和重复独立引用边；不把结构有效等同事实正确 |
| [Tenacity](https://github.com/jd/tenacity) | 4/5 | **实际运行依赖**；临时 HTTP 错误的有限重试与抖动退避 | transport.py；结合 Retry-After、请求上限和时长，失败不无限循环 |
| [Requests](https://github.com/psf/requests) | 4.5/5 | **实际运行依赖**，HTTP session 与 URL 编码 | transport.py；不关闭 TLS 验证，不将认证 URL 写日志 |
| [python-dotenv](https://github.com/theskumar/python-dotenv) | 4/5 | **实际运行依赖**，本地 .env 加载 | cli.py；仅本地配置，默认不覆盖进程已有环境变量 |
| [PaperQA2](https://github.com/Future-House/paper-qa) | 借鉴5/5 | 借鉴“先检索与留证，再综合回答”的分层；**未安装、未复现整套** | A 输出图谱候选与来源，不越权生成正文结论。全文问答更适合 B/C/D 接入后评估 |
| [OpenScholar](https://github.com/AkariAsai/OpenScholar) | 借鉴4.5/5 | 借鉴证据不足时补检索与保留出处；**未部署大型索引／模型** | 主页直接链接优先于模糊搜索，身份未定不硬选；不构造超大 peS2o 索引 |
| [Open Deep Research](https://github.com/langchain-ai/open_deep_research) | 借鉴4.5/5 | 借鉴工具事件与有预算的研究流程；**未引入其框架或 agent 团队** | pipeline/transport 的 action-observation-reason-result、停止与失败记录；A 无需多 agent 编排 |

PyAlex 文档对额度的描述与 OpenAlex 当前官方认证页可能不同；额度与权限以 [OpenAlex 当前官方页](https://help.openalex.org/api/authentication/) 和实际返回为准，不将第三方旧 README 的速率写死为可用保证。S2 的共享匿名限流与默认 key 速率也以官方当前说明为准。

## 身份与代表作依据

- [林洲汉个人主页](https://hantek.github.io/)：姓名、上海交通大学身份、作者记录链接与精选论文，是输入身份和代表作范围的原始依据。
- [吴小宝个人主页](https://bobxwu.github.io/)：姓名、上海交通大学身份和 S2 作者记录链接；已核对并提供配置，未执行其完整引用调查。
- 林老师主页直接链接 `Semantic Scholar author 3146592`；吴老师直接链接 `13901559`。ID 是从页面读出，不是凭模型记忆猜出。
- 主页文本与图谱响应的真实快照在联网 run 的 replay_cache 中，source_manifest 可按 hash 回查。

不复制第三方整套源码，不宣称实现其论文效果。PyAlex 安装包采用 MIT，依赖许可证以锁定安装版本为准；保留上游许可证副本在本目录 references 中。API 数据与文献全文的使用条件与软件许可证分开处理。
