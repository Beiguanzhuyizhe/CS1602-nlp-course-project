# B · 获取全文并定位引用

## 第四阶段 · 公开调查

新调查由 [D 姓名入口](../D/README.md)调用。首轮解析后，A 按缺全文或未定位两类安排补查。B 按文献标识和来源校验公开版本，提取正文、章节、文章类型、表格和页码，回查阶段可追加 S2 DOI、HAL DOI、OpenAlex 来源。D 按论文去重统计。

本次新选样 60 篇中 55 篇首轮解析、50 篇定位。10 条进入补查，6 条取得合格版本，净增 2 篇独立全文。补查后定位 56 篇，原页核验再找回 1 篇，合计 57 篇。流程复用公开材料，并含 1 条事先核对的公开地址。下方固定输入的空目录测试另计。

A 交来一对论文，B 查找引用论文的可读版本，定位参考文献和正文中的引用标记，保留原句、页码或段落、版本及失败原因。C 据此判断引用用途。

[实测与待验收事项](IMPLEMENTATION_STATUS.md) · [失败恢复](docs/RECOVERY.md) · [引用关联](docs/CITATION_LINKS.md) · [阶段接口](../INTERFACE_CONTRACT.md)

在仓库根目录按[项目说明](../README.md)准备 Python 3.12 环境。联调需显式安装 NumPy。所有新输出请换用尚不存在的目录。

## 1. 只有 Git 仓库

```powershell
python D/baseline.py
python -m unittest discover -s B/tests -v
```

以下第一条会联网，第二条只读第一次保存的响应。无需模型、图书馆登录或 GROBID。它们从[固定 60 条候选](../A/runs/lin_zhouhan_sources_20261210/handoff.json)开始测公开获取和初步解析。结果见 `summary.json` 与 `results/`。复测冷启动应再次执行第一条并换新目录。

```powershell
python D/cold.py A/runs/lin_zhouhan_sources_20261210/handoff.json D/runs/cold01
python D/cold.py A/runs/lin_zhouhan_sources_20261210/handoff.json D/runs/cold_replay01 --replay-cache D/runs/cold01/cache
```

`cold.py` 不生成 B 的交接包。比较覆盖率时分别列出新增与丢失的论文，临时 HTTP 错误可能未缓存。`cache_miss` 只能说明本地缺响应。

## 2. 已有组内第三阶段离线包

按 [D 的说明](../D/README.md)解压。先验证原包，再按需离线重抽引用。两者均无需下载缓存或解析服务。

```powershell
$a = "A/runs/lin_zhouhan_sources_20261210/handoff.json"
$pkg = "D/runs/phase3/b"
python -m module_b validate --a-handoff $a --package $pkg
python -m module_b reextract --a-handoff $a --package $pkg --out B/runs/reextract01 --offline
python -m module_b validate --a-handoff $a --package B/runs/reextract01
```

`validate` 预期 `valid: true`。`run` 和 `reextract` 在部分候选仍缺全文时可返回 2，检查 `manifest.json` 的 `status` 和 `raw/coverage.json`，再单独验证。返回 1 时先处理输入和文件错误。`reextract` 从已有结构化正文重建段落，不恢复历次扩读窗口。**复现原调查始终使用原始 b 目录及其配套的 active.json**。

### 在原包上扩读一处引用

沿用上面的 `$a` 和 `$pkg`。下例的候选和语境 ID 来自固定包。换包时在该包 `raw/contexts.jsonl` 选取同一行的两个 ID，先检查是否已有相同 `parent_context_id` 和范围的子语境。已有扩读时复用原记录，重放同一请求保留原 `request_id`。

```powershell
New-Item -ItemType Directory -Force B/runs | Out-Null
'{"schema_version":"1.0.0","run_id":"demo","request_id":"expand-02","action":"expand_context","candidate_id":"Cc17e8f3bcebaf275bb16","args":{"context_id":"CTX_d988e688f6c3cce78bb46bc1","scope":"section"}}' | Set-Content -Encoding ascii B/runs/expand02.json
python -m module_b tool --a-handoff $a --package $pkg --request B/runs/expand02.json --out B/runs/expanded02 --offline
python -m module_b validate --a-handoff $a --package B/runs/expanded02
```

`tool_result.json` 记录成功与否和新增引用 ID，输出目录是累计包。`expand_context` 保留 `parent_context_id`，没有更大窗口时可返回 `no_additional_context`。`find_alternate_version` 使用当前作品及排除列表，离线模式找不到新来源时不会联网。

## 3. 在线生成新的 B 包

确认本地 GROBID 服务可以接受请求。项目历史运行使用过 0.9.1 的 full 和 crf 镜像，请让配置中的解析器版本与实际服务一致。下例使用 [D 默认的恢复配置](configs/recovery.json)，服务地址为 `http://localhost:8070`。在有相应镜像的 Docker 环境中可另开终端启动服务。

```powershell
docker run --rm -p 127.0.0.1:8070:8070 grobid/grobid:0.9.1-crf
```

```powershell
Invoke-RestMethod http://localhost:8070/api/isalive
$a = "A/runs/lin_zhouhan_sources_20261210/handoff.json"
python -m module_b run --a-handoff $a --config B/configs/recovery.json --out B/runs/online01
python -m module_b validate --a-handoff $a --package B/runs/online01
```

配置的 `cache_dir` 相对于配置文件解析。`run --offline` 依赖已有下载和解析缓存，不能从一个空仓库还原全文。D 另有公开版本补查、页内定位和调查编排，单独运行 B 与完整调查的结果可能不同。

## 交给 C 和 D

| 文件 | 核对内容 |
|---|---|
| `manifest.json`、`assets/`、`effective_config.json` | 实际 A 输入与资源哈希、版本、路径、解析配置 |
| `raw/candidate_status.jsonl`、`raw/coverage.json` | 每个候选一条状态，缺全文、解析失败、未定位与成功分开 |
| `raw/documents.jsonl`、`raw/acquisition_attempts.jsonl` | 读了哪个版本、尝试过哪些地址、为什么停止 |
| `raw/contexts.jsonl`、`raw/trace.jsonl` | 目标书目、正文引用、原文范围、页码或章节、扩读轨迹 |

保留整个包及相对路径。原句应满足 `quote == canonical_text[span_start:span_end]`。PDF 页从物理第 1 页起算。HTML/XML 按章节和段落定位，不能借用另一版本的页码。并列引用保留引用组。严禁把授权材料混入公开包、模型请求或 Git。
