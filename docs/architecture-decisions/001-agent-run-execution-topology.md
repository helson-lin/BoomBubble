# ADR-001：AgentRun 并发与执行拓扑

- 状态：已采纳
- 日期：2026-08-13
- 适用范围：当前 ReAct Agent、AgentRun、SSE、CanvasTask 与后台恢复

## 决策

1. 当前继续保持“同一项目只允许一个活动 AgentRun”。不同会话的只读分析也不并行；新一轮用户指令按现有 generation/CAS 语义取代旧的等待轮次。
2. 当前不把完整 ReAct 决策循环迁移到独立 Worker。API/SSE 负责当前交互轮次，媒体和画布节点继续经 CanvasTask、transactional outbox 与 Arq Worker 执行；等待媒体时由数据库 checkpoint 和后台 resume 恢复同一个 `ReactAgentRuntime`。
3. 任何未来演进必须复用现有 `AgentPolicy`、`DecisionLoop`、`ToolExecutor`、Finalizer 和 CanvasTask 执行边界，不能建立第二套 ReAct 或 DAG 运行时。

## 为什么暂不放开并行分析

当前运行生命周期、项目状态镜像、停止入口和部分前端状态仍以项目为主要作用域。只读分析虽然不写画布，但会写会话、消息、AgentRun、用量和 checkpoint；在完成 run/session 级隔离及双会话验证前放开，会引入状态串线、错误停止和过期画布判断风险。

只有满足以下任一产品信号，才重新评估同项目并行只读分析：

- 连续两周因跨会话分析造成的排队或 supersede 比例达到 2%，且每周至少 30 次；
- 只读分析的排队等待 p95 超过 30 秒。

放开前必须同时满足以下安全条件：

- 只读分析获得带基础 Canvas revision 的 read lease；每项目最多 2 个、每会话最多 1 个；
- `draft`、`execute`、后台 resume 和所有画布写操作使用 exclusive write lease，并继续通过 revision/CAS 串行化；
- 状态、停止、SSE 事件与重放游标全部按 `run_id + session_id` 隔离；分析结果标记其基础 revision，过期时明确提示；
- 至少 1000 次双会话并发回归中，跨会话消息/用量/停止串线和未授权副作用均为 0，写操作全部被排队或拒绝。

## 为什么暂不迁移完整 ReAct 循环

当前长耗时媒体工作已经在 Worker 中执行，API 进程只保留有界的模型决策步骤；每轮最多 32 步，模型调用和后台任务均有超时，等待态已持久化且可跨断线恢复。现在迁移完整循环会增加事件重放、订阅和部署复杂度，但尚无容量证据证明收益大于成本。

满足以下任一运行指标时，启动独立 Agent Worker 设计与压测：

- 7 天内 Agent 中断、孤儿 run、发布导致的不可恢复失败合计超过 1%；
- 超过 10% 的前台轮次持续 120 秒以上且造成连接或交互问题；
- Agent 流量使非 Agent API p95 恶化超过 20%，或事件循环延迟超过 100 ms 并持续 5 分钟；
- 活跃 SSE 达到已验证安全容量的 70% 并持续 15 分钟；
- Agent 运行内存超过 API pod 预算的 25%；
- 产品明确要求跨部署零中断的长时间 Agent 任务。

未来拓扑仍由 API 创建 AgentRun 和 transactional outbox；Agent Worker 调用同一个 `ReactAgentRuntime`，事件以 `run_id + monotonic sequence` 持久化，SSE 只订阅事件并支持 `Last-Event-ID` 重放。Canvas 修改和媒体执行仍走现有 CanvasService/CanvasTask 边界。

## 复核方式

每个发布周期查看 AgentRun 排队、supersede、SSE 时长、孤儿 run、API 延迟和内存指标。未达到上述触发条件时，本决策保持有效；达到条件只代表开始设计和压测，不代表自动放宽权限或切换拓扑。
