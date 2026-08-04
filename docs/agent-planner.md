# 通用 Agent 与智能画布

## 目标

用户不需要在项目开始时填写一组固定字段，也不需要先判断自己应该使用哪条流水线。新项目只有一个自然语言入口：用户描述想完成的事情，Agent 先理解意图，再根据需要追问少量关键信息，最后设计节点流程。

商品营销视频是当前已注册的一个能力域，不是通用 Agent 的输入前提。

## 运行模型

```text
用户一句话目标
   ↓
通用 Agent 理解意图 / 判断信息是否充分
   ├─ 信息不足 → 追问 1–3 个关键问题 → 用户继续对话
   └─ 信息足够 → 生成 WorkflowPlan
                       ↓
              智能画布展示流程
                       ↓
              对已注册能力按依赖执行
```

Agent 的核心循环是“观察上下文 → 判断下一步 → 调用能力或向用户提问”。Planner 不应把固定商品字段、固定流水线或某个行业模板强加给所有请求。

## Planner 契约

Planner 输出 `WorkflowPlan`：

```json
{
  "version": 1,
  "intent_type": "general",
  "goal_summary": "整理会议记录并输出行动项",
  "needs_input": false,
  "clarifying_questions": [],
  "rationale": "先提取事实，再归纳决策与行动项",
  "nodes": [
    {"task_name": "understand_request", "depends_on": [], "reason": "确认输出格式"},
    {"task_name": "create", "depends_on": ["understand_request"], "reason": "整理会议内容"},
    {"task_name": "review", "depends_on": ["create"], "reason": "检查遗漏"},
    {"task_name": "deliver", "depends_on": ["review"], "reason": "输出行动项"}
  ]
}
```

关键字段：

- `intent_type`：任务领域，例如 `general`、`writing`、`research`、`data`、`design`、`automation`、`product_video`。
- `goal_summary`：Agent 对用户目标的简短复述，作为对话反馈和计划标题。
- `needs_input`：为 `true` 时不执行下游节点，只展示 `clarifying_questions`。
- `nodes`：可以是通用的概念步骤，也可以是已注册的可执行能力。

服务端仍然校验节点名、依赖和循环。未知能力不会被当成可执行 Worker；它可以作为智能画布上的概念步骤保留，等待后续接入对应 capability agent。

## 对话与持久化

- 创建请求可以只包含 `agent_message`，`product` 为可选字段。
- 用户的连续输入通过 `POST /api/v1/video-jobs/{job_id}/agent-messages` 进入同一个 Agent 会话。
- 服务端在 job metadata 中保存 `agent_message`、`agent_messages`、`agent_intent`、`agent_goal`、`agent_questions` 和 `agent_response`。
- 新一轮对话会创建新的 job version，只重新运行 Planner，不破坏旧版本产物。
- `PLANNING` 表示 Agent 正在理解或等待用户补充；`PLANNED` 表示流程已生成但当前节点仍是概念步骤；`READY` 表示已注册的执行节点全部完成。

## 当前能力域

商品视频是第一批已接入执行器的能力域，包含：

- 商品校验、脚本、合规、分镜、素材、TTS、视频合成、质检和变体。
- 当 `intent_type` 为商品视频且信息足够时，Planner 才会使用这些节点。
- `pipeline` 与 `free` 仍被后端接受，用于兼容历史项目；新项目不再显示模式选择器。

## 设计边界

通用 Agent 入口不等于一次性接入所有行业能力。新增领域时，应按“3–5 个最小 capability → 明确输入输出 → 注册 Agent → 允许 Planner 选择”的顺序扩展。当前非视频领域先支持理解、追问和流程可视化，接入真实执行器后再启用自动执行。
