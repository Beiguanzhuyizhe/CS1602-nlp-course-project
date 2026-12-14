> **历史记录** · 下文保留当时的输入、实测范围和限制。当前运行请从[项目首页](../../README.md)进入，任务与验收见[协作说明](../../git-cooperate-readme.md)。

# C证据流程补丁验收（2026-12-11）

分支：fix/c-evidence-model-flow。仅本地修改，未提交、未推送。

## 自动测试

C共26项测试通过：原17项保留，新增9项覆盖Unicode定位、旧模型错误位置、真实录制案例、不存在/重复短引、格式拒收、带反馈重试与离线回放、输出截断停止、语义不足保留补查，以及hybrid分流。其中一项完整CLI测试证明截断产生合法partial包，不误请求B扩读。

测试命令（仓库根目录，PowerShell）：

```powershell
$env:PYTHONPATH="$PWD/C/src;$PWD/C"
$env:TMP=(New-Item -ItemType Directory -Force ../tmp).FullName
$env:TEMP=$env:TMP
& B/.venv/Scripts/python.exe -X utf8 -B -m unittest discover -s C/tests -v
```

fixtures/real_quote_regressions.json保留此前三条真实语境和模型判定，其中Token-Mixer包含旧模型报错的位置。测试确认程序补充正确位置、不改其语义字段。这里的语义标签是模型历史输出，并非独立人工金标。

## DeepSeek真实调用

固定采用前轮相同的三条B语境：thinking enabled、reasoning_effort low、max_tokens 16384、max_attempts 1，服务返回deepseek-flash。

| 真实论文 | 新结果 | 程序定位的短引起点 |
|---|---|---|
| Token-Mixer | method_adoption / neutral / supported | 479，复制完整采用句 |
| RESDSQL | result_comparison / neutral / supported | 0，复制当前完整表格片段 |
| ReFSQL | method_adoption / neutral / supported | 257，沿用输入序列化方式 |

三次均finish_reason=stop、通过精确短引定位与既有最终校验，无重试。最终轮合计输入2936、输出4151、总计7087 tokens，耗时分别9.16、12.81、6.84秒。API模型输出不含字符位置。

此前同三例思考测试严格校验通过2/3；本轮3/3。引用位置机械校验问题已在这些案例中解决，不能据此宣称语义准确率100%。RESDSQL缺表头，结论限于“列为比较项”，没有推断指标含义或性能优劣；ReFSQL仅支持输入序列化复用，不支持采用完整RASAT。

中间一次在线试验因提示词“quote字符串”的歧义，三次返回字符串数组而被拒收。最终明确对象数组JSON示例后复测通过；失败响应也保留。另一轮沙箱网络受限，返回network_error，未混入成功统计。

## 完整C包与回放

使用B的完整60候选包，但只提供上述3条在线录制作为回放缓存，离线生成C包。得到3条supported证据，33条cache_miss；其余按现有规则处理或缺正文。run退出码2表示预期partial；validate退出码0，说明包内引用、位置、上游关联和契约校验通过。没有对另外51条语境在线调用，也没有完成D的最终总装。

本地实验目录：C/runs/deepseek_flow_verified_20261211/。含results.json、summary.json、raw/model_outputs、replay_config.json、c_offline、pipeline_summary.json与credential_scan.json，均在Git忽略目录。中间失败记录位于deepseek_flow_online_20261211和deepseek_flow_20261211。

密钥只从仓库外用户指定文件读取并作官方API认证。已扫描Git跟踪文件、未跟踪且未忽略的文件及本轮最终输出目录，实际密钥匹配数0；扫描不打印密钥。

## 下一步的效果评估

这轮验证的是流程可靠性。默认仍为rules，真实运行需明确选择API或hybrid并注入环境变量。建议下一轮先独立人工标注一组包含背景、否定、并列引用、表格和明确采用的固定样本，再比较API与hybrid的标签准确率及误判。并列引用当前仍保守拒绝supported，需要单独评估归属策略。
