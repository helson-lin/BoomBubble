# Agent P0 / P1 修复待办

> **历史阶段记录。** 本文的勾选只表示当时范围内的验收，不代表当前发布门禁持续通过。当前架构以 [`agent-runtime.md`](agent-runtime.md) 为准；2026-08-12 复核发现的新回归、修复状态与最新命令结果见 [`agent-review-todo-2026-08-12.md`](agent-review-todo-2026-08-12.md)。

状态说明：`[ ]` 未开始，`[-]` 进行中，`[x]` 已完成。优先级是实施顺序，P0 未通过验收前不进入 Creative Skill 开发。

## P0：授权、消息与媒体输入

- [x] **P0-01 结构化审批协议**
  - Agent 请求支持 `approval_id` 与 `approval_decision=approve|reject`。
  - 审批绑定 operation、target、canvas revision、费用上限和过期时间。
  - 自由文本仅作为向后兼容入口；否定表达不得消费审批。
- [x] **P0-02 明确执行模式**
  - 每轮请求支持 `execution_mode=analyze|draft|execute`。
  - `analyze` 禁止画布变更和节点执行；`draft` 允许回复及非付费文本草稿，不授权画布变更；`execute` 才允许 Agent 修改/运行画布。
  - 关键词识别仅用于旧客户端兼容，不能覆盖明确模式。
- [x] **P0-03 修复 AgentRun 消息关联**
  - 拆分触发用户消息与 Assistant 输出消息。
  - 释放、失败或取消运行不得覆盖用户原始消息。
- [x] **P0-04 私有媒体输入链路**
  - 媒体 URI 只解析一次。
  - 私有对象由服务端读取为受大小限制的 data URL，或使用可由模型读取的短期签名 URL。
  - 单个无效视觉输入降级为可观察警告，不让整个 Agent turn 崩溃。
- [x] **P0-05 统一本轮资产上下文**
  - `reference_images` 与 `attachments` 统一进入 `turn_assets` 授权与意图边界。
  - 上传参考图不再绕过只读模式。
- [x] **P0-06 P0 行为测试**
  - 覆盖否定确认、审批 ID/拒绝、只分析不执行、中英文兼容、运行释放、私有图片输入和坏图降级。

## P1-A：运行状态、恢复与任务终态

- [x] **P1-01 AgentRun 生命周期**
  - 使用 `running|waiting_user|waiting_task|completed|failed|cancelled|limit_reached`。
- [x] **P1-02 分离流结束与目标完成**
  - SSE `done` 状态与数据库运行状态一一对应；等待和限额不得记为成功。
- [x] **P1-03 持久化续跑上下文**
  - 保存执行模式、待审批、目标节点、任务 ID、turn scope 与恢复所需上下文。
  - 断线/刷新后能够从数据库解释并继续运行，不依赖进程内对象。
- [x] **P1-04 任务完成唤醒**
  - Agent 媒体任务完成后更新关联 AgentRun，提供服务端幂等恢复入口/调度意图。
  - SSE 是事件订阅者，不是唯一状态所有者。
- [x] **P1-05 失败节点终态**
  - 区分 pending、retryable failed、terminal failed、cancelled；允许 Agent 如实结束并解释终态失败。
- [x] **P1-06 无进展守卫**
  - 仅无效变更和无效重复执行计数；查询、媒体检查不计数。
- [x] **P1-07 前端运行槽竞态**
  - 读取流关闭并刷新服务端状态后再解锁输入框。
- [x] **P1-08 Agent 任务取消联动**
  - 复用现有 CanvasTask 取消端点；释放/停止 Agent 时明确保留或取消已入队任务，状态展示真实。

## P1-B：成本、审计与安全

- [x] **P1-09 预算单位统一**
  - 以计划输出/variant 数作为硬预算单位，同时记录任务数。
- [x] **P1-10 成本阶段模型**
  - 区分媒体估算成本、结算成本和未知成本来源。
- [x] **P1-11 LLM 使用量与成本**
  - 保存 token usage、可用的 LLM 成本和费率快照；未知成本不得显示为 0。
- [x] **P1-12 Actor 与来源审计**
  - AgentRun、画布 revision、任务与事件保存用户、run 和来源关联。
- [x] **P1-13 历史回放**
  - 会话详情返回运行摘要、审批和经过脱敏的工具事件。
- [x] **P1-14 事件脱敏**
  - 不持久化密钥、授权头、签名查询串或不必要的完整 data URL。
- [x] **P1-15 执行时 URI 复核**
  - 优先使用已授权 Asset ID；任务执行前重新校验 URI/资产访问权。

## P1-C：工具与能力契约

- [x] **P1-16 稳定 Capability Registry**
  - 用稳定业务能力标识映射内部工具，策略不直接依赖工具名称。
- [x] **P1-17 Typed Port 工具协议**
  - `canvas_connect` 支持 `from_port` / `to_port`，沿用现有画布端口验证。
- [x] **P1-18 单一节点契约来源**
  - Agent 工具 schema 从后端节点/端口 registry 派生或校验，补充契约一致性测试。
- [x] **P1-19 产品能力表述对齐**
  - 文档明确当前 Agent 是画布协作 Agent；只描述真实已注册能力。

## 阶段验收门槛

1. P0：所有 P0 行为测试通过，明确 `analyze/draft` 模式下零画布变更和零付费任务。
2. P1-A：数据库状态不再用 `success` 表示等待；失败、限额、取消、后台任务均可恢复或解释。
3. P1-B/C：成本与事件可回放且脱敏；typed ports、actor 和 capability policy 有契约测试。
4. 最终：后端完整测试、Dashboard 单测/构建/lint、Alembic 迁移静态检查通过。

## 实施说明

- `waiting_task`、`resume_pending` 通过 `AgentRun.checkpoint_json`、`resume_generation`、`agent_run_tasks` 和 transactional outbox 自动续跑；新用户指令可将旧等待轮次置为 `superseded`。
- 后台恢复使用 Project→AgentRun fence、generation CAS、心跳与 stale recovery；取消或新指令能够阻止旧恢复轮次继续写画布。
- 任务终态提交后再调度 Agent 恢复，并由周期重查补偿崩溃窗口，避免 JobTask/Project/AgentRun 锁序反转。
- 停止/释放 Agent 默认保留已入队 CanvasTask，并在响应中明确数量；物理或逻辑取消继续复用任务面板的既有取消端点。
- 媒体费用区分 `estimated` 与 `settled`，供应商或 LLM 无费率时写入 `unknown_cost_sources`，不显示伪造的 ¥0。
- 会话回放包含本会话的运行、费用和脱敏事件摘要；最多返回 200 个有序事件，不回放完整图、签名查询串或 data URL。
- Dashboard 独立轮询后台 AgentRun，不依赖项目 READY 状态；会话成本只读取匹配 conversation 的运行记录。
- 当前 ReAct Agent 只声明真实注册的画布编排能力；兼容固定流水线能力不再描述为可直接调用工具。
