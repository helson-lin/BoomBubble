# Agent 工具清单（Tool Inventory）

> Agent 是**画布编排者**：通过画布 API（后端端点）创建/更新项目画布、添加节点（技能节点/模型节点）、配置连线、触发执行与查询状态。不再直接生成内容——内容生成全部发生在画布节点内。

## 画布 API（后端开放端点）

前缀 `/api/v1/video-jobs/{job_id}`：

| 操作 | 端点 | 说明 |
|---|---|---|
| 创建/更新项目 | `POST /api/v1/video-jobs` | 建项目画布（`work_mode=agent`） |
| 全量写画布 | `PUT /free-graph` | 一次性写入 nodes/edges（agent 与 free 模式均可） |
| 读取画布 | `GET /free-graph` | 返回 `{nodes, edges}` |
| 添加节点 | `POST /free-graph/nodes` | 技能/模型节点（`gen_image`/`gen_video`/`tts`/`text`） |
| 更新节点 | `PUT /free-graph/nodes/{node_id}` | 合并更新配置（prompt/模型/比例/分辨率/时长…） |
| 删除节点 | `DELETE /free-graph/nodes/{node_id}` | 连带删除关联边 |
| 添加连线 | `POST /free-graph/edges` | `{from, to}`（上游 → 下游） |
| 删除连线 | `DELETE /free-graph/edges/{edge_id}` | 按边 id 删除 |
| 触发执行 | `POST /free-nodes/run` | 执行单个节点（上游产物自动注入） |
| 查询状态 | `GET /{job_id}`、`GET /artifacts` | 任务状态、节点产物 |

核心实现：`boombuble/orchestrator/canvas.py` 的 `CanvasService`（节点/连线 CRUD，路由端点与 Agent 工具共用）；画布持久化于 `job.meta.free_graph`。

## Agent 工具（6 个画布编排工具）

`boombuble/agents/react_agent.py` — ReAct 循环，每轮三选一（tool / ask / respond）：

| 工具 | 对应端点 | 参数 | 边界 |
|---|---|---|---|
| `canvas_init` | `PUT /free-graph` | `nodes`、`edges`（数组） | 全量重置画布 |
| `canvas_add_node` | `POST /free-graph/nodes` | `kind`、`prompt`、`content`、`title`、`model`、`aspect_ratio`、`image_size`、`video_resolution`、`video_mode`、`duration_sec`、`provider`、`voice`、`reference_uris` | kind 限 `gen_image`/`gen_video`/`tts`/`text`；text 节点的实际正文必须写入 `content`，不传 id 时自动生成 |
| `canvas_update_node` | `PUT /free-graph/nodes/{id}` | `node_id` + 同上字段 | 合并更新，不覆盖未涉及字段 |
| `canvas_connect` | `POST /free-graph/edges` | `from`、`to`（节点 id） | 拒绝自环/重复/未知节点 |
| `canvas_run_node` | `POST /free-nodes/run` | `node_id`、可选 `force` | 支持 `gen_image`/`gen_video`/`tts`/`text`；上游连线节点产物（remoteUrl/outputUri/artifactIds）自动作为参考图/输入，text 节点只校验并确认文案就绪，不生成媒体；生视频需上游生图或 `reference_uris`；已成功且有产物的节点默认跳过，只有用户明确要求重跑时才使用 `force=true`；执行后状态写回原节点 |
| `canvas_query` | `GET /free-graph`、`GET /{job_id}` | 可选 `node_id` | 返回画布/节点状态 |

## 运行时边界

- Agent 工具是画布的辅助控制面，不是用户使用画布的入口门槛。用户创建的空白项目可以直接通过自由节点 API 添加、配置和执行节点。
- `canvas_run_node` 与用户手动运行使用同一执行能力；没有 Agent 消息或 `styleLock` 不能作为普通节点执行的前置条件。

- 每轮最多 **32 步**（`react_max_steps=32`）作为最后的安全熔断，正常任务会在完成、追问或检测到重复动作时提前结束；到顶后会保存调用记录并显示“继续执行”选项。该上限不是按节点数或生成次数计费，而是按 ReAct 的 tool/ask/respond 决策次数计数。
- 工具失败写入 observation，必须读错误、修正节点配置或向用户说明，不允许假装成功
- `ask` 一次只问一个问题，给 2–4 个选项
- 编排原则：先搭节点与连线（生图 → 生视频 → 配音），再按依赖序执行、逐步查询
- 画风一致性是 Agent 生成媒体时的可选增强：用户明确指定画风才保存并继承 `styleLock`；未指定时只能提示，不得阻断 Agent 生成。手动自由节点不经过该提示。

## 能力注册表（供画布节点执行与未来技能节点）

`boombuble/agents/registry.py` — `build_agent_registry()`：

```
demo 全量 + 真实替换：
  PLAN_WORKFLOW       → WorkflowPlannerAgent   （LLM 规划）
  GENERATE_SCRIPT     → LLMScriptAgent         （LLM 脚本）
  COMPLIANCE_REVIEW   → LLMComplianceAgent     （LLM 合规）
  BREAKDOWN_SCRIPT    → LLMBreakdownAgent      （LLM 拆解）
  GENERATE_STORYBOARD → LLMStoryboardAgent     （LLM 分镜）
  SYNTHESIZE_VOICE    → TencentVoiceAgent      （腾讯 TTS）
  PROCESS_ASSETS      → VolcAssetAgent         （Seedream 生图）
  COMPOSE_VIDEO       → VolcRenderAgent        （Seedance 图生视频）
```

## 能力边界总结

- **Agent 能做**：编排画布（建节点/连线/执行/查询）；内容生成由画布节点执行（火山生图/生视频、腾讯配音）
- **不能（当前）**：QA 审查、多变体实验（demo 占位）；FFmpeg 混流成片（待接）
- **节点约束**：生视频节点需上游生图或参考图；`mode` 支持 `first_frame`/`last_frame`/`reference`（Seedance 2.0 使用 content 级 `role`：`first_frame`/`last_frame`/`reference_image`）
