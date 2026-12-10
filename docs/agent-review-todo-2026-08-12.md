# Agent 当前 Review 修复 To-do（2026-08-12）

本文记录当前 Agent 功能、产品设计、运行架构和交付验证中仍未解决的问题。它是对既有 `agent-p0-p1-todo.md`、`agent-p2-todo.md` 历史验收记录的增量复核，不回写或伪造旧阶段状态。

状态说明：`[ ]` 未开始，`[-]` 进行中，`[x]` 已完成，`[!]` 被阻塞。

优先级说明：

- **P0**：生产发布阻塞项，涉及任务永久卡住、费用错误、用户意图或画布状态被破坏。
- **P1**：Beta 完整性与可维护性问题，应在下一轮稳定性迭代完成。
- **P2**：规模化、体验优化或后续专业能力建设。

## 不可破坏的产品边界

- 手动画布始终是主创作面；空项目不依赖 Agent 消息、Skill 或风格锁即可创建、配置、连线、运行和重跑节点。
- Agent 只是可选控制面；分析或附件上传不自动授权改动画布或产生付费任务。
- 手动执行与 Agent 执行必须进入同一真实服务端能力和同一权限、锁定、费用、快照及任务状态规则。
- 风格一致性保持可选；没有显式风格时不得阻塞手动或 Agent 生成。
- 不新增第二套 Agent/DAG 运行时；专业工作流优先通过现有 ReAct、Skill 和真实画布节点扩展。

## P0：任务与画布状态一致性

- [x] **AR-P0-01 修复混合缓存批次永久等待**
  - 当前风险：缓存命中复用旧任务，后续新任务保留原始 `batch_sequence`；新批次缺少前序任务时永远无法 claim。
  - 实现要求：缓存命中时在新批次创建 `cached` 占位任务，或只对本批次实际任务连续重新编号；响应中的所有任务必须具有一致、可解释的批次关系。
  - 验收：覆盖“首节点缓存、后续节点新建”“中间节点缓存”“全部缓存”“无缓存”四种批次；任何 pending 任务都能进入终态，不产生无限 outbox 重投。

- [x] **AR-P0-02 修复 Agent Resume 用量和费用重复累计**
  - 当前风险：Runtime 从历史累计值开始，完成事件仍返回累计值，持久化时再次执行 `prior + collected`。
  - 实现要求：明确用量聚合器只处理本次增量，或将 Runtime 累计值直接覆盖数据库；Token、LLM 成本、媒体成本、任务数和输出数使用同一语义。
  - 验收：同一 AgentRun 连续恢复至少三次，最终累计值等于各阶段真实增量之和；审批阈值、API 返回和历史回放一致。

- [x] **AR-P0-03 防止异步完成复活已删除节点**
  - 当前风险：Provider 运行期间节点可被删除；任务完成后无存在性或运行身份检查，`upsert_node` 会重新创建残缺节点。
  - 实现要求：完成写回前验证目标节点仍存在，并匹配任务启动时的节点身份、revision 或 fingerprint；不匹配时只保留任务和资产历史，不修改当前画布。
  - 验收：覆盖运行中删除、删除后同 ID 重建、运行中恢复旧版本和普通成功写回；旧任务不得覆盖或复活当前节点。

- [x] **AR-P0-04 保留串行批次后续任务的不可变快照**
  - 当前风险：`sequence > 0` 领取时重建 `input_json`，丢失入队时的 snapshot、input fingerprint 和 Provider 配置版本。
  - 实现要求：如需重新解析上游产物，只更新依赖输入，并重建或保留完整快照；用户可编辑配置和 Provider 配置必须保持入队时语义。
  - 验收：批次等待期间修改节点参数或 Provider 配置，后续任务仍按已确认快照运行；runHistory、缓存键、费用和审计记录完整。

- [x] **AR-P0-05 将 locked 与运行 scope 收口到服务端执行边界**
  - 当前风险：Dashboard 会排除 locked 节点，但 durable `/canvas-tasks` 和 Agent 路径可绕过；`all/downstream/selected` 的节点闭包主要由客户端计算。
  - 实现要求：在共享 `CanvasTaskService` 入队边界验证 locked、可执行类型、scope、依赖顺序和授权；旧单节点接口、手动批量和 Agent 复用同一策略。
  - 验收：直接 API、Dashboard 和 Agent 对同一图返回相同节点集合；locked 节点不会入队或产生费用；伪造 scope/node_ids 不会绕过规则。

## P1：产品功能与交互闭环

- [x] **AR-P1-01 为未落库新项目提供稳定草稿恢复**
  - 当前风险：`/projects/new` 使用随机 draft key，首次运行前仅写 localStorage；刷新或再次新建后旧草稿没有可见入口。
  - 方案二选一：首次有效画布编辑即创建服务端 Project，或持久化稳定 draft ID 并在项目页提供草稿列表、恢复和删除入口。
  - 验收：添加并配置节点后刷新、关闭重开、再次点击新建，原草稿均可明确恢复；不同草稿不会互相覆盖。
  - 已完成：首次添加真实节点后以 draft-scoped single-flight 自动创建 `free` Project、保存 normalized graph 并切换稳定 URL；编辑序列 fence 保留创建期间的新改动，项目切换 fence 防止并发草稿互相覆盖。无需运行节点或发送 Agent 消息即可刷新恢复并进入项目列表。

- [x] **AR-P1-02 展示 Agent 后台生命周期状态**
  - 当前风险：`waiting_task`、`resume_pending`、`limit`、`waiting_user` 等状态已在 App 中计算，但 Composer 没有渲染。
  - 实现要求：在对话区或工具栏显示“后台生成、恢复中、等待确认、已暂停、失败、完成”，并区分 SSE 断开与目标完成。
  - 验收：刷新页面和切换会话后状态可恢复；后台任务完成到 Agent 自动继续的状态变化可见且不会重复闪烁。
  - 已完成：新增单一 lifecycle presentation 映射与独立状态 chip；轮询、刷新和会话历史恢复共用 persisted run status，`waiting_task → resume_pending → completed` 可见；SSE 连接中断明确显示为“仍在确认”，不冒充完成。

- [x] **AR-P1-03 对齐默认分析模式与直接创作承诺**
  - 保留 `analyze` 的安全默认，不通过关键词静默提升权限。
  - 对明确生图、生视频、配音或运行请求，提供清晰的“一键切换执行并继续”，并解释本轮最大影响范围。
  - 验收：分析请求保持零画布变更；明确生成请求在未授权时不会假装完成，用户一次确认后可继续原目标。
  - 已完成：只有服务端结构化返回 `agent_execution_mode_forbidden` 才显示继续入口；按钮说明最大影响，并以 `execute` 复用原目标一次续跑。关键词不会静默升级，Playwright 同时断言首次零节点副作用与两次 payload 的模式边界。

- [x] **AR-P1-04 明确定义 analyze 与 draft 的产品契约**
  - 当前风险：两种模式的工具权限相同，差异主要依赖模型自由理解。
  - 实现要求：定义稳定输出边界，例如 analyze 只解释/评估，draft 允许生成不落画布的文本草稿；将差异写入系统契约和行为测试。
  - 验收：同一代表性请求在三种模式下产生可预测且互斥的最大副作用。
  - 已完成：`execution_mode_contract` 将 analyze 固定为分析/建议、draft 固定为完整文本草稿、execute 固定为目标范围内真实执行；契约注入每轮 `turn_goal` 与系统提示，未知模式 fail closed，三种模式的 deliverable、allowed effects 和 canvas side effect 有确定性测试。

- [x] **AR-P1-05 隔离 legacy 计划节点与当前 ReAct 视图**
  - 当前风险：前端仍从旧 `workflow_plan` 构造只读任务节点；空态只检查自由节点，可能在已有 legacy 节点时覆盖“空白工作室”。
  - 实现要求：旧项目进入明确兼容视图或迁移流程；当前 ReAct 项目只展示真实能力节点，空态按所有可见节点判断且不遮挡交互。
  - 验收：新项目不出现概念计划节点；旧项目仍可读且不会与自由画布空态重叠。
  - 已完成：按 `work_mode` 选择 `react_canvas` 或 `legacy_pipeline`；agent/free 项目忽略残留 `workflow_plan`，旧项目显示只读兼容横幅与计划节点。空态同时检查自由节点和可见 legacy 节点。

- [x] **AR-P1-06 调整 Agent 面板默认视觉层级**
  - 当前风险：首次访问默认展开，窄屏可占据大部分画布，与“画布主导、Agent 可选”略有冲突。
  - 实现要求：根据屏幕尺寸采用收起、半展开或非遮挡布局，并记忆用户选择。
  - 验收：桌面和移动视口首次进入都可直接操作画布；Agent 仍可一键打开且不会丢失对话状态。
  - 已完成：无偏好时移动端默认收起、桌面保留侧边浮层；移动端展开为 62vh 底部面板且禁用拖拽，开合偏好继续记忆。画布仅在桌面且面板真实展开时让位，组件开合不卸载会话或输入草稿。

## P1：架构收敛

- [x] **AR-P1-07 提取统一 AgentRun Finalizer 与 Usage Accumulator**
  - 首次 SSE 和后台 Resume 共用事件聚合、终态映射、费用写入、unknown sources、rate snapshot、消息完成和 run checkpoint 逻辑。
  - 已完成：任务级媒体费用预约持久化、实际/零费用终态统一结算，以及首次 SSE/后台 Resume 共用 `AgentUsageAccumulator`、`AgentRunEventState` 和事务级 `finalize_agent_run_turn`。
  - Message、Conversation、AgentRun、审批、checkpoint、费用快照及等待任务恢复调度在同一 Project→AgentRun 锁序下落库；Job meta 兼容镜像也由同一构造器生成。
  - 验收：首次完成、等待任务、恢复完成、失败、取消和超限由同一状态转换表驱动；删除任一入口的重复记账代码。

- [x] **AR-P1-08 拆分 ReAct Runtime 职责**
  - 建议边界：`AgentPolicy`、`AgentContextBuilder`、`DecisionLoop`、`ToolExecutor`、`RunRecorder/Finalizer`。
  - 路由只负责鉴权、请求解析、启动/订阅和响应；Provider 与存储依赖继续限制在 Worker/Executor 边界。
  - 验收：核心策略和状态转换可独立测试；不得引入第二套运行时或改变现有工具行为。
  - 已完成：提取 `AgentPolicy`、`DecisionLoop`、`ToolExecutor`、目标相关的 `VisualContextSelector`，并将运行终态/用量收口到共享 Finalizer；路由与后台 Resume 仍构造同一个 `ReactAgentRuntime`。LLM、CanvasTask 与媒体价格以显式依赖边界注入，线上默认仍使用原 Provider/Worker/Canvas 服务，没有新增运行时。

- [x] **AR-P1-09 拆分 Dashboard Agent 与 Canvas 状态控制**
  - 从大型 `App.tsx` 提取草稿恢复、AgentRun 轮询/SSE、CanvasTask 队列和画布持久化控制器或 hooks。
  - 验收：项目切换、断线恢复、Agent 写图和本地编辑冲突仍有回归测试；组件只消费明确状态，不重复推导生命周期。
  - 已完成：新增项目 scoped 的 `useAgentRunController`，统一 AgentRun 轮询、SSE 运行态、费用、失败、断线、释放与后台完成通知；延迟响应由 project fence 丢弃，首次瞬时失败会继续轮询，项目切换同步清空旧生命周期。CanvasTask 队列继续由 `canvasTasks` 状态机管理，草稿/冲突与保存继续由 `CanvasPersistenceController` 管理，三者职责不再在组件中重复推导。Vitest 覆盖 reducer、session 隔离、瞬时失败与 fence，Playwright 覆盖失败重试和项目切换；既有 Agent 写图、本地编辑冲突与任务队列用例继续保留。

- [x] **AR-P1-10 改为目标相关的按需视觉上下文**
  - 当前风险：第一步最多向模型注入九张项目/历史图片，增加成本并干扰判断。
  - 实现要求：优先使用用户显式附件、目标节点、上游节点和最近产物；其他媒体先提供元数据，通过 `canvas_inspect_media` 按需读取。
  - 验收：视觉输入记录来源和选择理由；大型项目不会默认发送所有可用图片；私有素材大小与授权限制保持不变。
  - 已完成：视觉选择按显式附件、目标节点、上游依赖、检查目标和最近产物分级；每项输入记录 source/source_id/selection_reason。非目标媒体保留在有界画布元数据中，只有 `canvas_inspect_media` 会把指定产物带入下一次视觉决策；私有 data URL 继续执行单图与总 payload 限额。

- [x] **AR-P1-11 明确兼容层的权威来源与退出计划**
  - `CanvasGraph` immutable revision 是生产权威；`job.meta.free_graph` 仅作为兼容镜像。
  - legacy Pipeline 不再被描述为当前 ReAct 可调用能力，并定义迁移、只读或退役条件。
  - 验收：代码、API 和文档对图权威来源表述一致；兼容镜像漂移不会影响执行。
  - 已完成：`CanvasService` 的 normalized head 是唯一生产读写来源；metadata 只允许无 head 的一次性 bootstrap，并由合并保护阻止普通 Job meta 更新覆盖兼容镜像。首次 SSE 与后台 Resume 都在构造 Runtime 前显式读取 authoritative graph，漂移镜像不会误导模型决策。文档同时定义 metadata 镜像和固定 Pipeline 的停止写入、只读迁移与退役条件。

## P1：测试与交付门禁

- [x] **AR-P1-12 修复当前四项 Dashboard E2E 漂移**
  - 修复 Creative Skill “新建”按钮选择器歧义。
  - 更新两处请求 payload 断言，覆盖 `execution_mode` 与 `client_request_id`。
  - 按实际自定义 Select 交互更新模型选择测试。
  - 验收：当前 11 项 Playwright 全绿，失败时保留可诊断截图、trace 和请求记录。

- [x] **AR-P1-13 修复 opt-in PostgreSQL 安全测试桩**
  - 让 `fake_serve_uri` 与生产 `serve_media_uri(..., as_download, download_name)` 签名同步。
  - 验收：当前五项真实 PostgreSQL 测试全部通过，且测试继续断言授权边界而非只兼容签名。

- [x] **AR-P1-14 扩充 CI 发布门禁**
  - CI 至少执行：Python 全量测试、Ruff、Dashboard Vitest、build、lint、Playwright、迁移静态检查。
  - 可缓存依赖并拆分并行 job，但任何必需门禁不得只保留在人工运维文档中。
  - 验收：PR 能阻止后端、前端、API schema、构建和迁移回归；所有 job 状态可见。
  - 已完成：保留原 `Dashboard E2E / manual-canvas` check 名称，并新增可见的 Backend、Dashboard 与 Contracts jobs；覆盖 Python 全测、Ruff、Vitest、build、lint、Playwright、OpenAPI 契约和 Alembic 单链完整性。浏览器失败继续上传 report、trace 与请求诊断。

- [x] **AR-P1-15 增加 PostgreSQL + Redis + Worker 无费用冒烟链路**
  - 使用真实 PostgreSQL、真实 Redis/Arq 和 Worker，运行确定性的 text 节点，不调用付费 Provider。
  - 验收：覆盖 API 入队、outbox 投递、Worker claim、结果写回、任务终态和画布 revision 更新。
  - 已完成：opt-in `test_real_worker_smoke.py` 使用隔离 PostgreSQL 数据库和 Redis DB 15，真实执行迁移、API 入队、transactional outbox、Arq Worker claim、text 节点结果写回、终态与 revision 递增；用例清理自身队列和表数据，不调用付费媒体 Provider。

- [x] **AR-P1-16 增加 Agent 后台恢复集成测试**
  - 使用可控的 LLM/媒体 Provider sandbox，覆盖 `waiting_task → resume_pending → completed`。
  - 验收：验证 generation fence、任务关联、一次性恢复、最终消息、费用和用量；不依赖 fake SSE 固定回复。
  - 已完成：同一真实 PostgreSQL/Redis/Worker 冒烟链路注入可控 LLM 与媒体执行边界，先由真实 ReAct 创建并入队节点，再由 Worker 写回并通过 outbox 恢复 Agent；断言 waiting_task、resume_pending、completed、generation fence、唯一恢复、最终消息、token 与 ¥0.20 媒体结算。

- [x] **AR-P1-17 建立 Agent 行为评测集**
  - 覆盖分析、明确生成、附件歧义、已有画布续作、失败修正、费用确认、删除审批和专业视频任务。
  - 验收：记录工具选择正确率、无授权副作用率、任务完成率、平均决策步数、费用与上下文规模；模型或提示词变更前后可对比。
  - 已完成：`evals/agent_behavior/v1.json` 提供 12 类版本化语料；replay 模式穿过生产 ReAct、结构化解析、Policy、ToolExecutor、CanvasService、费用预约/结算和审批指纹，只替换存储、任务队列与 Provider 外部边界。报告记录工具/副作用/完成率、步数分位、token、已知/未知费用、上下文与截断，并用 fingerprint 与版本化 baseline 做 CI 回归；显式 cost-gated live 模式用于模型或系统提示词前后比较，文档不把 replay 结果冒充模型语义质量。

## P1：文档校准

- [x] **AR-P1-18 指定当前架构唯一事实来源**
  - 以 `docs/agent-runtime.md` 作为当前 ReAct 行为与边界的权威文档。
  - `product-video-agent-design.md` 明确标记为专业能力蓝图，不能把未注册能力描述为当前可调用工具。
  - 已完成：`agent-runtime.md` 声明为 Living Architecture；专业视频文档按“当前已注册 / 兼容运行域 / 蓝图能力”分栏，未注册能力不得冒充线上工具。

- [x] **AR-P1-19 更新工具与持久化文档**
  - `canvas_run_node` 当前进入 durable CanvasTask，不再描述为直接调用 `/free-nodes/run`。
  - 画布权威存储是 normalized `CanvasGraph` revision，不再描述为仅存在 `job.meta.free_graph`。
  - 时间线已经使用真实 FFmpeg 合成，移除“FFmpeg 混流待接”的过期表述。
  - 已完成：工具清单统一到 `POST /canvas-tasks` / `CanvasTaskService.enqueue_explicit`、immutable `CanvasGraph` revision 和已实现 FFmpeg 合成，并说明旧单节点端点仅保留兼容响应形状。

- [x] **AR-P1-20 修正历史验收状态与当前事实的关系**
  - 保留旧文档的历史记录，但为已回归或已失效的 E2E 验收增加明确勘误链接。
  - 验收记录包含日期、commit、命令与结果，不以历史通过替代当前门禁。
  - 已完成：两份历史 To-do 均标记为阶段快照并链接当前复核；本文件下方记录当前范围的日期、commit、逐条命令与结果，并明确记录不能替代 CI。

## P2：规模化与专业能力

- [x] **AR-P2-01 评估项目级单活 AgentRun 的协作限制**
  - 明确是否需要允许同项目不同会话并行只读分析；任何并发写仍须通过 revision/CAS 串行化。
  - 已完成：当前继续项目级单活，不提前放开并行分析；ADR 定义 read/write lease 的未来形态、跨会话安全门槛，以及排队/supersede 达到 2% 且每周至少 30 次或只读 p95 等待超过 30 秒时的重新评估条件。

- [x] **AR-P2-02 评估将长时 ReAct 循环迁移到独立 Agent Worker**
  - 当 API 并发或 SSE 生命周期成为瓶颈时，再迁移到可恢复事件流；当前阶段不提前建设第二套调度系统。
  - 已完成：保留当前 API/SSE + CanvasTask Worker 的混合拓扑，复用同一 `ReactAgentRuntime`；ADR 用中断率、前台时长、API p95、event-loop lag、SSE 容量和内存预算定义迁移触发器及可重放事件流目标，明确不得新增第二套运行时。

- [x] **AR-P2-03 建设真实的专业视频能力，而非文档占位**
  - 依据用户价值逐步提供脚本拆解、分镜、媒体 QA、变体实验和发布能力。
  - 每项能力应落为可审计的 Skill、工具或真实节点，并具备确定输入、输出、权限、费用和验收测试。
  - 已完成：新增 `script_breakdown`、`storyboard`、`media_qa`、`variant_experiment`、`publish_video` 五种真实画布节点和 typed ports。手动与 Agent 共用 CanvasTask/outbox/Worker/`execute_node`；严格 v1 schema、真实 FFprobe/FFmpeg 证据、真实变体哈希/指标和 QA 门禁交付可审计，本地节点不调用 Provider、费用为 0，发布仅限项目内下载。

- [x] **AR-P2-04 优化 Dashboard 包体与按需加载**
  - 对 Agent/Skill 管理、时间线编辑器和低频面板进行代码分割。
  - 验收：生产主包不再触发当前大 chunk 警告，首屏画布能力不被延迟。
  - 已完成：资产/Skill/Provider 面板、Composer 与时间线编辑器按需加载，React 运行时拆成稳定 framework chunk；项目入口、核心画布卡片和节点 Inspector 保持同步可用，生产构建不再产生大 chunk warning。

## 推荐实施顺序

1. 完成 AR-P0-01～05，并为每个故障增加失败复现和回归测试。
2. 完成 AR-P1-07、AR-P1-11，先统一状态机、记账和权威数据边界。
3. 完成 AR-P1-01～05，补齐草稿、后台状态和执行授权体验。
4. 完成 AR-P1-12～16，把现有本地验证变成持续交付门禁和真实链路测试。
5. 完成 AR-P1-08～10、AR-P1-18～20，降低模块耦合并消除文档漂移。
6. 在行为评测稳定后再进入 P2 扩展，避免用新功能掩盖运行时一致性问题。

## 当前基线

记录日期：2026-08-12。

- 后端：520 passed，5 skipped。
- Dashboard Vitest：141 passed。
- Dashboard build、Ruff、lint：通过；lint 有 7 个 Fast Refresh 警告，build 有主 chunk 体积警告。
- Playwright：7 passed，4 failed。
- Opt-in PostgreSQL：4 passed，1 failed。
- 已覆盖真实 PostgreSQL + Redis + Worker 的无费用 text 链路，以及可控 LLM/媒体边界下的 Agent 自动恢复全链路；真实付费 Provider 仍不进入常规 CI。

### P0 修复复验（2026-08-12）

- 后端全量：`607 passed, 5 skipped`。
- P0/Provider 快照定向回归：`179 passed`。

- Provider 来源、协议、公开参数与 Agent Resume 定向回归：`169 passed`。
- Dashboard Vitest：`141 passed`；TypeScript/Vite build 与 oxlint 通过。
- Ruff：全量通过。
- Provider 执行快照固定公开配置与模型，凭证从当前安全配置注入；管理员显式停用仍作为紧急停止开关。
- Provider 快照现绑定配置来源与数据库行 ID；删除重建、跨环境/数据库来源重绑、凭证目标变更均在调用前 fail closed，同一行同端点且已测试的密钥轮换仍可执行。
- 图像/视频缺省生成参数在入队时解析并同时写入任务正文与缓存指纹；Tencent AIArt 协议端点/版本和 TTS codec、采样率、语速、音量、项目 ID 不再随 Worker 当前配置漂移。
- Agent 初次运行与后台 Resume 共用同一 LLM Provider 快照、模型和价格配置；checkpoint 会跨多次恢复原样保留，旧的无身份快照明确拒绝恢复。
- RunningHub 初始执行、超时查询与物理取消共用同一 Provider 配置身份，避免跨账号查询或取消任务。
- 排队任务保存服务端节点 incarnation/config binding；首次 claim、自动重试、手动 retry 与完成写回都拒绝已被删除重建或修改语义的目标。
- 显式非默认 Provider 不再继承默认 Provider 的模型或配置版本；Tencent 执行协议随任务快照固定。

### 交付门禁修复复验（2026-08-12）

- Playwright：`11 passed`；Creative Skill、新请求字段和自定义模型 Select 测试已与当前产品交互对齐。
- opt-in PostgreSQL 授权冒烟：`1 passed`；媒体测试桩与生产下载参数签名同步。
- 修复 Skill 菜单打开时在 React state updater 内触发父组件更新的问题；菜单准备回调改为事件阶段调用。

### AgentRun Finalizer 修复复验（2026-08-13）

- 后端全量：`621 passed, 5 skipped`；Ruff 全量通过。
- AgentRun 生命周期、Resume、会话 API 与节点执行定向回归：`91 passed`。
- Dashboard Vitest：`141 passed`；TypeScript/Vite build 与 oxlint 通过。
- Playwright：`11 passed`；opt-in 真实 PostgreSQL：`5 passed`。
- 首次 SSE、后台 Resume、运行时失败与用户停止共用事务级 Finalizer；Worker 被取消时仍保留可恢复语义，只刷新已产生的用量，不误记为用户取消。

### 画布权威来源与文档校准复验（2026-08-13）

- 验证 commit：`1799cdc`（`docs: establish agent architecture authority`）。
- `.venv/bin/ruff check .`：通过。
- `APP_ENV=test .venv/bin/pytest -q`：`627 passed, 5 skipped`。
- `cd apps/dashboard && npm test -- --run`：`141 passed`。
- `cd apps/dashboard && npm run build`：通过；保留既有主 chunk 体积警告。
- `cd apps/dashboard && npm run lint`：通过；保留 7 个既有 Fast Refresh warning。
- 本节是绑定具体 commit 的人工复验记录，不替代后续 CI 发布门禁；CI 状态仍以 AR-P1-14 的必需 jobs 为准。

### P1 产品交互闭环复验（2026-08-13）

- 验证 commit：`21f7245`（`feat: complete agent product interaction loop`）。
- `.venv/bin/ruff check .`：通过。
- `APP_ENV=test .venv/bin/pytest -q`：`632 passed, 5 skipped`。
- `cd apps/dashboard && npm test -- --run`：`156 passed`。
- `cd apps/dashboard && npm run build`：通过；保留既有主 chunk 体积警告。
- `cd apps/dashboard && npm run lint`：通过；保留 7 个既有 Fast Refresh warning。
- `cd apps/dashboard && npm run test:e2e`：`15 passed`，覆盖未运行草稿恢复、移动端 Agent 层级、分析→执行续跑和后台生命周期恢复。

### P1 完整收口复验（2026-08-13）

- 行为评测实现 commit：`927b171`（`test: add agent behavior regression gate`）；版本化 baseline 绑定该实现、corpus、系统提示、价格和 Provider fingerprint。
- `.venv/bin/ruff check .`：通过。
- `APP_ENV=test .venv/bin/pytest -q`：`651 passed, 7 skipped`。
- `cd apps/dashboard && npm test -- --run`：`161 passed`。
- `cd apps/dashboard && npm run build`：通过；保留既有主 chunk 体积 warning。
- `cd apps/dashboard && npm run lint`：通过；保留 7 个既有 Fast Refresh warning。
- `cd apps/dashboard && npm run test:e2e`：`16 passed`；新增覆盖 Agent 状态轮询瞬时失败与项目切换 fence。
- opt-in 真实链路：`RUN_REAL_INTEGRATION=1 ... pytest -q tests/test_real_worker_smoke.py`：`2 passed`，覆盖无费用 text Worker round-trip 和 Agent `waiting_task → resume_pending → completed`。
- `APP_ENV=test .venv/bin/python scripts/check_migration_chain.py`：18 个 revision，head=`018`。
- `python -m evals.agent_behavior.run --mode replay --baseline ... --fail-on-regression`：12/12 通过；工具选择正确率、无授权副作用率、任务完成率均为 `1.0`，未授权工具尝试 `0`，平均决策步数 `2.416667`，LLM 固定费率成本 `¥0.006048`，媒体结算成本 `¥1.86`，单次最大上下文 `18438` 字符。
- 本节是本地最终复验记录，不替代 PR 上的必需 CI jobs；真实付费模型/Provider 的语义与质量仍须在具体模型或提示词变更时运行 cost-gated live 前后对比。

截至本次复验，本文列出的 P0 与 P1 条目、必需发布门禁、真实无费用链路和可控 Provider 下的 Agent 恢复链路均已完成；当前 Agent 达到“生产候选”标准。真实付费 Provider live 评测属于具体发布配置验收，不进入常规 CI。

### P2 收口与安全边界复验（2026-08-13）

- 产品文案修正：媒体质检 Inspector 提示移除已下线的“字幕可选”输入描述，与 `media_qa` 仅接受单个视频端口的真实端口一致。
- 发布节点安全边界结论：旧单节点兼容接口 `POST /free-nodes/run` 无法绕过发布节点的 QA 产物来源校验。所有 `publish_video` 任务无论来自 `/canvas-tasks`、旧单节点接口还是 Agent，都在 Worker claim 边界无条件执行 `validate_professional_input_provenance`（qa/experiment 输入必须携带当前项目内成功任务产出的真实产物身份，fail closed）；发布执行器额外要求 QA 通过且 `qa.source.sha256` 与待发布视频字节哈希完全一致。未发现内联执行路径。
- 修复 Dashboard 流式竞态：会话历史回放（run settlement 触发的 `loadAgentSessions`）不再在流式中途覆盖正在渲染的 Agent 消息，也不再清空用户未发送的输入草稿；同一会话的历史刷新保留流式尾部与草稿，仅真实切换会话时清空。该竞态此前导致 Agent 会话 E2E 确定性失败和多个 Agent 用例约 50% 概率间歇失败。
- `.venv/bin/ruff check .`：通过。
- `APP_ENV=test .venv/bin/pytest -q`：`664 passed, 7 skipped`；`test_llm_config` 补清除 `DEEPSEEK_LLM_API_KEY` 首选别名，消除本机导出密钥造成的非 hermetic 失败。
- `cd apps/dashboard && npm test -- --run`：`180 passed`。
- `cd apps/dashboard && npm run build`：通过，主包约 293 KB，无大 chunk 警告。
- `cd apps/dashboard && npm run lint`：通过；保留 7 个既有 warning（均在未修改文件）。
- `cd apps/dashboard && npm run test:e2e`：连续 5 轮 `16 passed`。
- `APP_ENV=test .venv/bin/python scripts/check_migration_chain.py`：18 个 revision，head=`018`。
- `python -m evals.agent_behavior.run --mode replay --baseline ... --fail-on-regression`：12/12 通过。
- 本地评测报告输出目录 `artifacts/` 已加入 .gitignore，不进入仓库。
