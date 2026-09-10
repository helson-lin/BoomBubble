# Agent 设计与代码 Review 修复 To-do（2026-09-09）

本文记录 2026-09-09 对 `boombuble/agents/` 的一次只读代码与设计审查结论。审查范围：`boombuble/agents/` 全部 26 个模块（约 13k 行，核心 `react_agent.py` 3690 行），以及 `docs/agent-runtime.md`（架构唯一事实来源）和 `AGENTS.md` 产品边界。

本文是增量复核，不回写、不覆盖 `agent-review-todo-2026-08-12.md`、`agent-p0-p1-todo.md`、`agent-p2-todo.md` 的历史验收状态。条目编号使用 `AR2-` 前缀，避免与既有 `AR-` 条目冲突。

状态说明：`[ ]` 未开始，`[-]` 进行中，`[x]` 已完成，`[!]` 被阻塞。

优先级说明：

- **P0**：生产发布阻塞项，涉及用户显式约束被绕过、费用错误，或系统对任务状态做出错误判定。
- **P1**：正确性与安全边界问题，应在下一轮稳定性迭代完成。
- **P2**：可维护性与架构收敛，决定后续扩展成本。

## 审查确认没有回归的部分

以下机制在本次审查中被确认设计正确，后续改动不得削弱：

- 能力表驱动的工具解耦：`capabilities.py` 用稳定 capability id + `effect` 描述工具，`tool_allowed_in_mode` 是 execution_mode 的唯一判定点。
- 双重授权：`run()` 决策后与 `ToolExecutor.execute` 内各校验一次 `AgentPolicy.authorization_rejection`，模型无法绕过 execution_mode 或 Skill 工具白名单。
- 上下文预算化：`_canvas_context` 按 node/edge/node_index 三段分配字符预算并保留 JSON 结构；仅对最近失败的工具附完整 schema。
- 审批链路：fingerprint 绑定 operation + target + revision + max_cost_cny，`AgentApproval` 行级 `with_for_update`、一次性 consume、项目与会话归属校验齐全。
- 运行 fence：`_lock_run_fence` 按 Project → AgentRun 顺序上锁，与 API slot 释放顺序一致。
- 媒体费用：预留与结算分离，dedup 命中的任务不重复计费。
- 行为评测：`evals/agent_behavior` 为 replay 门禁，且文档已明确 replay 不等于模型语义准确率。

## P0：约束绕过与状态误判

- [x] **AR2-P0-01 图片比例硬约束只覆盖创建路径，更新路径可绕过**
  - 当前风险：`_apply_requested_image_ratio` 仅挂在 `canvas_init`、`canvas_patch.create_nodes`、`canvas_add_node` 三处（`react_agent.py:2604`、`:2664`、`:2752`）。`canvas_update_node`（`:2781`）与 `canvas_patch.update_nodes`（`:2677`）没有任何比例校验，而 `CanvasUpdateNodeInput` 继承 `_NodeFields`，`aspect_ratio` 可写。模型可以先创建合规节点再用 update 改掉用户确认过的比例，或在用户从未选择比例时通过 update 自行指定。`_image_node_constraint`（`:2139`）只做模型能力校验，拦不住这条路径。同一问题影响 `_stamp_character_sheet_node` 与 `_character_sheet_rejection`，二者同样只覆盖创建路径。
  - 实现要求：把「skill 策略 → 比例 → character_sheet → 模型能力约束」抽成单一准入函数（例如 `_admit_node(node, *, creating: bool)`），create、init、patch-create、patch-update、update 全部经过它；`creating=False` 时不套用 Skill 默认值，但比例与 character_sheet 规则必须生效。
  - 验收：新增用例覆盖「update 单独设置 aspect_ratio」「patch.update_nodes 设置 aspect_ratio」「用户已确认比例后 update 试图改写」三种情况，均返回 `image_aspect_ratio_required` 或保持用户已确认值；现有 `tests/test_react_agent.py` 中创建路径用例保持通过。
  - 2026-09-10 完成：共享 `_admit_agent_node_change` 覆盖 init、add、单节点更新、批量创建与更新；在实际合并后的节点上检查比例、角色设定与模型配置。增量编辑保留未修改的比例/尺寸，明确改比例时清除冲突像素尺寸；其他类型转为生图、同批创建后更新、重复更新同一节点以及 add 复用既有 ID 均纳入校验，批量拒绝不落部分修改。未改动手动画布服务或媒体执行器。
  - 验证：14 个相关测试模块共 278 项通过，包含 `tests/test_agent_image_admission.py` 的 18 项真实 CanvasService 持久化回归；使用内存会话替身，未调用真实模型或媒体 provider。其余 AR2 条目仍未完成。

- [ ] **AR2-P0-02 用中文关键词裁剪 Coordinator 命令表造成静默降级**
  - 当前风险：`_coordinator_allowed_tools`（`react_agent.py:1190`）根据 `turn_contract.goal` 的中文子串决定是否暴露 `canvas_connect`（需含「连线/连接/接入/串联」）、`canvas_inspect_media`（需含「检查/查看/比较/验收/分析画面」）以及全部破坏性工具（`_DESTRUCTIVE_TOOL_MARKERS`）。英文或换一种中文说法即拿不到工具，且模型看不到工具缺失的原因，只能改换动作或空转到 `no_progress_streak >= 4`。`_allows_force_rerun`（`:2283`）同类：`force=true` 被静默降级为 false，`canvas_run_node` 返回「已跳过重复执行」，模型无从判断真实原因。
  - 实现要求：优先移除裁剪，改为在 prompt 中表达工具偏好，把授权判定完全交给 `AgentPolicy`；若确认裁剪对上下文规模有实测收益，则必须在 coordinator payload 中输出 `withheld_commands: {tool: reason}`，并让 `force` 被拒时返回显式错误而不是静默改写。
  - 验收：英文与非模板中文表述的连线、删除、重跑请求都能进入正常的工具调用或显式拒绝路径；不再出现「模型请求了某能力但既无工具也无原因」的轨迹；破坏性操作的审批流程在非中文模板表述下同样触发。

- [ ] **AR2-P0-03 Observer 吞掉任务查询异常后谎报世界状态**
  - 当前风险：`_world_snapshot`（`react_agent.py:1111`）对任务列表查询使用 `except Exception: tasks = []`。一次数据库抖动即让 World State 显示零任务、`pending_node_ids` 为空，`_response_blocker` 随之放行，模型可以在媒体任务仍在运行时宣布本轮完成。这与 `agent-runtime.md` 中「完成由系统判定、Observer 为确定性投影」的约定直接冲突。`_interpret_turn_contract` 的 `except: spec = None`（`:1500`）属于同一类：静默退回关键词合约，且不产生任何 trace 事件。
  - 实现要求：任务查询失败时把降级标记写入 world 的 `blocked`（例如 `observer_degraded`），本轮按 waiting 结束而不是 complete；interpret 失败时产生一条 `status=warning` 的 trace，并在 contract 中标记 `interpreted=false` 的降级原因。
  - 验收：注入任务查询异常后，运行以 `waiting` 结束且携带降级原因，不出现「宣布完成但仍有 pending 任务」的事件序列；注入 interpret 异常后轨迹中可见降级说明。

## P1：费用、审批与不可信输入

- [ ] **AR2-P1-01 joint_cost 审批在越过阈值后每步重复弹出**
  - 当前风险：审批的 `max_cost_cny` 是签发时刻的累计投影，而累计费用单调递增；`_consume_approval`（`react_agent.py:2401`）要求 `max_cost_cny <= approved_cost`，因此一旦越过 `cost_confirmation_cny`，之后每一步 LLM 决策都会重新签发 `joint_cost` 审批。此外 fingerprint 绑定 `revision`，用户确认后只要发生任何画布变更，审批立即失效并重新询问。
  - 实现要求：`joint_cost` 改为「授权额度上限」语义——用户批准到 ¥X 为止，期间不再重复询问，直到投影超过 X 才重新确认；`joint_cost` 不绑定 canvas revision（媒体审批绑定 revision 是正确的，须保留）。
  - 验收：单轮多步执行且累计费用越过阈值时，只出现一次确认；确认后发生画布变更不触发重复确认；实际投影超过已批准上限时必须重新确认。

- [ ] **AR2-P1-02 自由文本审批兜底对付费路径过于宽松**
  - 当前风险：`_consume_approval` 的 legacy 分支（`react_agent.py:2366`）在 `approval_response` 缺失时用整句精确匹配确认短语。`_COST_APPROVAL_MARKERS` 含「已确定」「确定了」「已经确定了」，用户在谈论其他事情时的一句「确定了」即可放行付费媒体任务。整句精确匹配已优于历史上的子串匹配，但这几个词本身歧义过大。
  - 实现要求：该兜底仅保留给 `persistent_approvals=False` 的旧部署；从费用场景的短语表中移除泛化确认词，只保留明确指向费用的表述。
  - 验收：新增用例确认「确定了」不再放行 `media_cost`；`persistent_approvals=True` 时不走文本兜底；旧部署的既有兼容用例保持通过。

- [ ] **AR2-P1-03 画布文本作为不可信输入进入 prompt 时缺少标注**
  - 当前风险：`active_skill` 已有明确的 `skill_notice` 不可信声明（`react_agent.py:1169`），处理正确；但 `project_source_texts` 把画布 text 节点正文原样注入 interpret（`:1300`）与 coordinator payload（`:1183`）。剧本节点内容可能来自用户上传附件或上一轮生成结果，属于同级不可信输入，具备提示词注入面。
  - 实现要求：为 `source_texts` 增加与 `skill_notice` 同级的不可信数据声明与定界，明确其只作为素材内容、不得改变任务目标或权限。
  - 验收：含指令式文本的画布节点不会改变 request_kind、execution_mode 或审批要求；相关回归用例进入 `evals/agent_behavior` 语料。

- [ ] **AR2-P1-04 工具结果与画布负载共享同一命名空间**
  - 当前风险：`_execute_authorized` 的所有分支返回 `{"message": ..., "ok": ..., **graph}`，且 `**graph` 位于末尾。目前 `CanvasService.get_graph` 只返回 `job_id/nodes/edges/styleLock/revision`（`boombuble/orchestrator/canvas.py:821`）因此未发生冲突，但 `_record_turn_progress` 读取的 `output["status"]`、`output["ok"]`、`output["task_id"]` 与画布字段共处同一层；画布 schema 一旦新增同名字段即静默污染任务进度判定。
  - 实现要求：改为 `{"result": {...}, "graph": {...}}` 的嵌套结构，一次性收口所有分支与读取点（含 `run()` 中的 `output.get(...)` 分支与 SSE `output` 负载）。
  - 验收：工具结果与画布字段不再可能重名；Dashboard 与 SSE 消费方同步更新且现有画布展示行为不变。

## P2：架构收敛与可维护性

- [ ] **AR2-P2-01 拆分 `ReactAgentRuntime` god object**
  - 当前风险：`__init__` 有 45 个关键字参数（`react_agent.py:606`）；`_execute_authorized` 是 580 行 if 链（`:2583`）；`run()` 是 490 行生成器，其中 `:1471-1479` 与 `:1543-1551` 完全重复。新增一个工具需要同时修改 `_TOOL_INPUT_MODELS`、`TOOL_DESCRIPTIONS`、`CAPABILITIES` 与 if 链四处并行维护的表。
  - 实现要求：工具实现改为按 capability 注册的处理器表，输入模型、描述与实现在同一注册点声明；`run()` 拆为 preflight、interpret、step loop 三段并消除重复块。不改变对外 SSE 事件序列。
  - 验收：新增一个工具只需改一处注册；`evals/agent_behavior` replay 与 `tests/test_react_agent.py` 全绿且事件序列逐字节一致。

- [ ] **AR2-P2-02 单场景业务规则下沉为可插拔 domain policy**
  - 当前风险：`docs/agent-runtime.md` 明确平台是通用创作平台，但运行时内核硬编码了具体题材规则：`_ATTACHMENT_CREATION_MARKERS` / `_ATTACHMENT_READ_ONLY_MARKERS` / `_ATTACHMENT_VISUAL_SCOPE_MARKERS`（`react_agent.py:144` 起）、`turn_contract.py:411` 的角色卡海报改写、`ReactDecision.ensure_question_options` 的题材化 fallback 选项表（`react_agent.py:386`）。每新增一个题材都要改核心运行时。
  - 实现要求：抽出 domain policy 接口（识别、约束、追问选项三类钩子），角色设定卡作为第一个实现迁出核心；核心只保留通用合约与权限逻辑。
  - 验收：移除角色卡 policy 后核心运行时仍可通过通用用例；角色卡相关行为用例在 policy 注册后全部保持通过。

- [ ] **AR2-P2-03 清理死代码与语义不符的 API**
  - 当前风险：`_turn_goal` 将 `requires_mutation` 与 `requires_media_delivery` 恒置 `False`（`react_agent.py:1040`），而 `_response_blocker`（`:1096`）保留了两个永远不触发的分支；`_project_image_urls`（`:1934`）全仓仅被 `tests/test_react_agent.py:2211` 使用；`media_cost_unknown = False` 的 setter 会 `settled_unknown_sources.clear()`（`:856`），清除的是全部未知费用来源而不只是 media 一条，行为与名称不符。
  - 实现要求：删除恒假分支与仅测试使用的方法（同步调整用例）；修正 setter 使其只增删自身 marker。
  - 验收：`_done_media_budget` 与 joint 投影在混合未知来源场景下保持正确；无行为变化的删除由 replay 门禁确认。

- [ ] **AR2-P2-04 统一节点准入的错误返回通道**
  - 当前风险：同一条创建路径上并存三套哨兵约定——`_prepare_agent_node` 返回 `dict | str`（str 表示错误）、`_apply_requested_image_ratio` 返回 `dict | None`（None 表示需要追问）、`_media_budget_rejection` 返回 `None | {approval_consumed} | {ok: False}` 三态。调用点需依赖注释才能读懂。
  - 实现要求：引入统一的 `Ok/Rejected` 结果类型，配合 AR2-P0-01 的准入函数一次性替换。
  - 验收：准入相关函数签名不再出现联合类型哨兵；错误码与消息保持不变。

- [ ] **AR2-P2-05 收敛 ReAct 命名漂移**
  - 当前风险：模块名 `react_agent.py`、常量 `REACT_SYSTEM`、字段 `agent_runtime="react"` 与实际的 Coordinator–Executor–Observer 架构不符，且当前 prompt 已明确禁止用 `canvas_query` 轮询，即循环本身已不是 ReAct 的 observe-loop。新读者会按错误的心智模型理解这套循环。
  - 实现要求：对外 `CreateVideoJobRequest.agent_runtime` 字段值保持兼容不变；内部模块名、系统提示词常量名与注释统一到 Coordinator–Executor–Observer 术语。
  - 验收：文档、模块名与代码术语一致；对外 API 契约与 OpenAPI 快照不变。
