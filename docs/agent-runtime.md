# 通用创作 Agent 与智能画布

> **当前架构唯一事实来源（Living Architecture）：** 本文定义生产环境中 ReAct Agent、手动画布、持久化、权限、费用与兼容边界。其他设计稿、历史 To-do 和阶段验收记录只说明特定日期的方案或结果；与本文冲突时以本文和当前代码/测试为准。最后校准：2026-08-13，P2 专业节点与按需加载收口后。

## 产品定位

BoomBubble 是通用性的视频与图片制作平台，不是商品营销视频平台，也不是节点流程编排工具。

用户从自然语言目标和参考素材开始。Agent 负责理解目标、分析输入、选择能力、生成图片或视频、检查结果并根据反馈继续修改。商品营销、电商内容、短剧、社交媒体素材、产品演示、视觉概念和单次生图/生视频都只是可能的任务类型。

智能画布用于展示和编辑创作过程，但不是 Agent 的唯一输出，也不是用户开始任务前必须选择的模式。

用户也可以完全绕过 Agent：创建空白项目后，直接在画布添加、配置、连接、运行和重跑节点。Agent 是可选辅助，不是项目、节点或执行的前置条件。


## Agent 的职责

Agent 是持续行动的通用创作主体，核心循环是：

```text
用户请求
                ↓
Turn Contract（权限与硬约束）
                ↓
Goal Interpreter（一次结构化总结：要做什么、按什么粒度、什么不做）
                ↓
Coordinator 只按已总结的目标决策一个命令或回复
                ↓
Action Policy → Executor 执行一个原子动作
                ↓
Canvas / CanvasTask Runtime 发布状态事件
                ↓
Deterministic Observer 投影 World State 并计算 diff
                ↓
仅在状态有效变化且任务未结束时再次唤醒 Coordinator
```

当前 Agent 对话是同一条运行时上的 Coordinator–Executor–Observer 循环：Turn Contract 先锁定目标、权限和硬约束；Coordinator 只看有界 World State 与 diff 并选择一个命令；Executor 执行原子动作；确定性 Observer 根据画布 revision 和 CanvasTask 终态投影世界，只有有效变化才再次唤醒 Coordinator。模型不再通过 `canvas_query` 轮询完成态。当前注册的画布命令包括批量 `canvas_patch`、增量创建/配置/连线、执行节点、媒体检查，以及受审批保护的删除/恢复。`canvas_query` 仍保留为只读兼容能力，但不进入 Coordinator 的常规命令表。图片、视频、文本、TTS 以及五个专业视频能力都通过真实画布节点执行；固定 Pipeline 内部模块仍不是当前 Agent 可直接调用的独立工具。

`POST /api/v1/video-jobs/{job_id}/agent-stream` 使用 SSE 输出：`trace`（观察/决策摘要）、`tool.call`、`tool.result`、`message.delta`、`message.done`、`question` 和 `done`。前端以左右消息气泡展示对话，并将结构化调用链折叠在 Agent 消息流中。调试轨迹只展示可解释摘要、工具参数和结果，不保存或暴露模型私有逐字推理。

因此，Agent 不等于一份预先生成后就结束职责的节点计划：

- 简单任务应直接执行，例如根据一张参考图生成图片，或将一张图转成短视频。
- 需要补充信息时，Agent 只追问影响结果的关键问题。
- 追问采用逐问确认：每轮只显示一个问题，并提供 2–4 个推荐选项；用户选择或自行输入并发送确认后，Agent 才提出下一个问题。
- 附件只作为当前会话上下文，不等于授权改动画布。仅上传剧本或只要求阅读、分析、总结时，Agent 不创建节点、不连线、不运行；交付目标不明确时先确认是分析、角色图、场景/分镜图还是视频。
- 剧本文本不能直接连接到生图或生视频节点。Agent 应先提取与目标画面相关的角色、场景、动作和镜头，将筛选后的内容写入对应媒体节点提示词；视觉参考只来自图片素材或图片生成结果。
- 需要多步创作时，Agent 可以创建节点和依赖，便于观察、局部修改和重跑。
- 用户手动创建的节点同样属于 Agent 可读取和继续操作的项目上下文。
- 用户手动创建的节点可以独立执行，不需要先发送 Agent 目标；任何“先发送目标”的提示都不能作为画布操作的有效前置条件。
- Agent 的生图比例与角色设定约束同时覆盖创建和更新路径，包括批量更新。未请求修改比例的增量编辑保留节点原有配置；创建生图节点、将其他节点改为生图节点或写入新的比例/尺寸时，必须使用用户明确选择的比例。比例变化时须清除与之冲突的既有像素尺寸。角色设定图更新仍须保留角色引用语义，不能通过更新改成海报。这些是 Agent 的准入约束，不是手动节点创建、配置和执行的前置条件。
- Agent 应根据执行结果继续判断，直到交付、追问或触发安全限制。
- “设计 / 优化提示词”属于提示词交付任务。Agent 应保持最初目标，把后续回答作为约束逐步收集，最后综合输出可直接使用的提示词；除非用户另行要求执行，否则不得把某条回答直接当作生图提示词运行。

图片、视频、文本和 TTS 都使用同一条 ReAct 能力链路：Agent 识别请求后创建或更新真实画布节点，再调用对应服务。生成状态、失败原因和结果都回写到原节点；复杂任务通过多轮工具调用完成，不创建独立规划任务，也不生成“理解 / 创作 / 评审 / 交付”等概念占位节点。

## Agent、Capability 与 Node

| 概念 | 定义 |
|---|---|
| Agent | 理解目标并持续选择行动的主体 |
| Capability | 稳定的业务能力标识；当前映射到查询、编辑、连线、执行和媒体检查等画布工具 |
| Node | 画布上的能力实例或产物容器，可由 Agent 或用户创建 |
| Artifact | 输入、中间或最终的文本、图片、音频、视频产物 |

关键边界：Node 是交互与执行单元，不是 Agent 的定义。多步任务由 ReAct 循环依据真实 observation 继续调用工具，不通过第二套规划运行时分流。

Agent 画布不自动补“任务输入 / 任务结果 / 整体交付”等首尾占位节点。文本回复直接留在对话中，生成结果由真实图片、视频或音频节点承载；只有对应真实能力或必要执行步骤时才显示节点。

## 决策模型

新项目只有一个 Agent 入口，不显示“流水线 / 自由画布”模式选择。Agent 根据任务复杂度自主选择：

```text
用户目标
   ↓
Agent 判断
   ├─ 信息充分、单能力可完成 → 直接调用能力并返回产物
   ├─ 信息不足 → 追问 1–3 个关键问题
   ├─ 用户希望手动控制 → 创建或更新自由节点
   └─ 多步骤且需要依赖 → 创建真实节点与连线并按结果继续执行
```

固定商品字段、固定营销模板和固定 DAG 不得成为所有请求的前置条件。

### 可选的画风一致性

画风一致性只属于 Agent 参与图片/视频生成时的可选增强策略：

- 用户明确指定画风时，Agent 可以保存 `styleLock`，并让后续相关媒体节点沿用；
- 用户未指定画风时，Agent 可以提示“可选设置画风”，但不得因为缺少风格而暂停或拒绝生成；
- 用户手动运行自由画布节点时，不做 Agent 专用的画风硬校验，允许没有 `styleLock`。


## 单一运行链路

对外只有一个 Agent 运行时：

```text
POST /api/v1/video-jobs/{job_id}/agent-stream
        ↓
编译 Turn Contract，缺硬约束则 waiting_confirmation
        ↓
Coordinator：respond / ask / 一个命令
        ↓
Action Policy → Executor → Canvas CRUD 或 CanvasTask
        ↓
Observer 投影 World State；仅在 diff 有效时再唤醒 Coordinator
```

`CreateVideoJobRequest.agent_runtime` 仅接受 `react`，用于兼容仍显式提交该字段的客户端。新项目不会创建规划任务；固定 `pipeline` 模式只保留为独立的兼容执行路径，不是 Agent 对话的回退路径。

当前同一项目保持单个活动 AgentRun，Coordinator 决策仍运行在 API/SSE 交互边界；媒体和节点任务已在 Worker 执行，等待态通过数据库 checkpoint/outbox 恢复。是否开放并行只读分析、何时迁移独立 Agent Worker，以及对应量化门槛以 [`architecture-decisions/001-agent-run-execution-topology.md`](architecture-decisions/001-agent-run-execution-topology.md) 为准。

## 对话、画布与持久化

- 创建请求可以只包含 `agent_message`，素材和领域字段按需补充。
- 连续输入通过 `POST /api/v1/video-jobs/{job_id}/agent-stream` 进入同一创作会话；`session_id` 用于选择已有会话。
- 对话、自由节点、Agent 创建的节点、连线、参考素材和 artifacts 共同构成项目上下文。
- 新一轮对话可以修改目标或继续迭代现有产物，不应默认清空画布。
- `PLANNING` 表示当前 Agent turn 正在分析或执行，不代表存在单独的规划任务。
- `READY` 表示当前执行已完成；用户仍可以继续对话、修改节点或生成新版本。

### 画布权威数据与兼容镜像

- 生产权威是项目级、不可变且递增的 normalized `CanvasGraph` revision，以及同 revision 下的 `CanvasNode` / `CanvasEdge`。
- 所有画布读取、编辑、Agent 工具、手动执行、批量 scope 解析、任务 claim 与结果写回都必须经过 `CanvasService`；存在 normalized head 后，只能从该 head 决定节点、连线和 revision。
- `video_jobs.metadata.free_graph` 与 `free_graph_revision` 只是旧客户端/旧部署的兼容镜像。尚无 normalized head 的遗留项目可用它完成一次 bootstrap；一旦 normalized head 存在，即使镜像损坏、缺失或漂移，也不得影响展示、执行 scope、费用或任务写回。
- Agent Runtime 内部的 `job_meta.free_graph` 是本轮从 `CanvasService.get_graph()` 得到的有界快照，并在工具成功后用服务端返回值刷新；它不是独立持久化源。
- `workflow_plan`、固定 Pipeline 的 `JobTask.source=pipeline` 和商品营销状态机属于 legacy 兼容能力域。它们不会注册成当前 ReAct 工具，也不会生成当前画布的概念计划节点。

兼容层退出条件：所有生产环境至少完成 Canvas revision backfill；活跃客户端不再直接读取或写入 metadata 镜像；迁移/回滚窗口结束；运行指标连续一个发布周期没有 legacy bootstrap。满足后先停止写镜像，再在后续迁移移除字段。固定 Pipeline 在仍有存量项目期间保持可运行、可审计但与 ReAct 隔离；新项目不再创建该模式，最终按使用量决定迁移为只读历史或退役。

## 当前能力范围

已接入或正在完善的通用视觉能力：

- 文本节点与提示词上下文；
- Seedream 图片生成与多参考图；
- Seedance 视频生成、上游关键帧和额外参考图；
- TTS、基础音频和媒体合成；
- 剧本拆解、角色/道具整理和分镜规划：由 Agent 根据用户目标直接完成；如果用户明确要求可编辑的角色卡、道具卡或场景卡，execute 模式创建多个独立 text 画布节点，角色/道具/场景不得合并，且场景卡显式保存 `duration_sec=15`；不创建旧的专业制作拆解 workflow 节点；
- `media_qa`：通过 FFprobe/FFmpeg 对真实视频测量解码、时长、画幅和音轨；
- `variant_experiment`：绑定至少两个真实媒体候选和外部提供的业务指标，不伪造媒体或指标；
- `publish_video`：要求同一视频的通过态 QA，可选校验胜出实验，只创建项目内可下载交付，不自动投放外部平台；
- 节点连接、局部运行、产物预览与重跑；
- 复杂任务的连续工具调用、状态追踪和可恢复失败。

以上五类专业能力与手动节点使用完全相同的 `NodeExecutionRequest → CanvasTask/outbox/Worker → execute_node` 链路，结构化产物使用严格版本化 schema，确定性本地执行费用为 0。商品营销视频兼容流水线仍保留为隔离能力域；其内部商品校验、合规等模块不属于当前 ReAct 工具注册表，也不会被 Agent 静默当作已执行能力。

运行等待状态由数据库而不是 SSE 持有。媒体任务进入后台后，`AgentRun` 保存有界 checkpoint，并通过 generation/CAS 与 transactional outbox 幂等恢复；刷新或断线不会丢失真实状态，新用户指令会把旧等待轮次标为 `superseded`。

Agent 成本验证由 `REACT_COST_MODE` 控制。默认 `limited` 会执行 LLM/媒体费用估算、单轮媒体输出上限和费用确认；显式配置为 `unlimited` 后，首次运行和后台恢复都会跳过这些成本门禁，不再询问费用或要求费用确认。该配置只放开成本策略，不会绕过执行模式、素材权限、节点能力校验以及删除、断线、恢复版本等破坏性操作确认。

## 扩展原则

新增领域应从最小能力开始，而不是先固化完整流水线：

1. 定义 3–5 个真正需要的 capability；
2. 明确每项能力的输入、输出、限制和失败状态；
3. 让 Agent 在相关上下文中自主选择调用；
4. 用真实节点、连线和工具 observation 表达多步骤依赖；
5. 只有子任务会污染主上下文时才增加专用子 Agent 或 Skill。

平台扩展的目标是增加 Agent 能做的事情，而不是增加用户必须理解的模式和流程。

## 行为评测与发布门禁

`evals/agent_behavior` 是当前 Agent 行为回归入口。CI 以版本化 replay 语料穿过唯一的生产 ReAct、策略、工具、画布和费用/审批链路，并比较 `baseline-v1.json`；报告作为构建 artifact 保存。该模式只证明确定性运行合约没有回归。

模型或系统提示词变更还必须使用显式付费的 live 模式做变更前后对比。live 报告记录模型/Provider/价格、工具选择、任务完成、决策步数、费用和上下文规模；没有 live 结果时，不得把 replay 的 100% 指标解释为真实模型语义准确率。
