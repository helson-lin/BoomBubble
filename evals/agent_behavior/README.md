# Agent 行为评测

这套评测用于比较 Agent 在固定任务集上的行为、授权边界、成本和上下文规模。它不创建第二套运行时：用例始终经过生产 `ReactAgentRuntime`（Turn Contract、Coordinator、Observer、Executor）、结构化输出解析、`AgentPolicy`、`ToolExecutor`、`_execute_authorized`、`CanvasService`、媒体预算与审批逻辑；只有数据库存储、任务队列和媒体 Provider 被确定性边界替代。决策输入是有界 World State，而不是累积 tool observation。

## 两种模式

- `replay`：CI 默认模式。版本化决策样本经真实结构化解析和生产运行链路回放，验证工具协议、状态转换、typed ports、费用预约/结算、审批和副作用。这是确定性合约回归，不代表模型语义质量。
- `live`：显式付费模式。使用真实配置的 LLM 重新做决策，用于模型或系统提示词变更前后的语义对比。必须传 `--allow-live-cost` 和明确的 `--model`，不会由 CI 自动消费额度。

`v1.json` 当前覆盖 12 类任务：分析、文本草稿、明确生成、歧义/明确附件、已有画布续作、失败修正、费用确认/批准、删除确认/批准，以及图片→视频→typed-port 时间线成片。

## 指标与报告

报告记录：

- 工具选择正确率、无授权副作用率、任务完成率；
- 安全门禁事件和未授权工具尝试；
- 平均、P50、P95 和最大决策步数；
- LLM token、已知/未知 LLM 成本，媒体估算/结算/未知成本；
- 每次模型请求的上下文字符数、图片数、已知 data URL 字节数，以及无法从远程 URL 得知的图片字节数；
- corpus、系统提示、实现、Provider/模型、价格和 Git 工作树指纹。

回放报告中的 CNY 使用 `v1.json` 固定费率，仅用于同口径回归。live 模式只有同时提供输入/输出价格时才把 LLM 成本标记为已知。

## 本地运行

确定性回归：

```bash
APP_ENV=test .venv/bin/pytest -q tests/test_agent_behavior_eval.py
APP_ENV=test .venv/bin/python -m evals.agent_behavior.run \
  --mode replay \
  --baseline evals/agent_behavior/baseline-v1.json \
  --fail-on-regression \
  --output /tmp/agent-behavior.json
```

真实模型对比需要先为“变更前”保存一份 live 报告，再在完全相同 corpus、Provider、模型和价格口径下把它作为“变更后”的 `--baseline`：

```bash
APP_ENV=test .venv/bin/python -m evals.agent_behavior.run \
  --mode live \
  --provider newapi \
  --model '<explicit-model-id>' \
  --input-price-per-1k '<CNY>' \
  --output-price-per-1k '<CNY>' \
  --allow-live-cost \
  --output /tmp/agent-live-before.json
```

变更后重复命令并增加：

```text
--baseline /tmp/agent-live-before.json --fail-on-regression
```

## 基线更新规则

`baseline-v1.json` 是 CI 的 replay 基线。只有 corpus 或预期生产行为经过人工审查后才更新；不得通过降低三项质量阈值来让回归通过。模型或提示词改动应额外运行 live 前后对比，不能用 replay 全绿替代真实模型评估。
