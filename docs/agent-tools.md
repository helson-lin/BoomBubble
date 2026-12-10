# Agent 工具清单（Tool Inventory）

> 本清单是 [`agent-runtime.md`](agent-runtime.md) 的工具级补充；当前架构与持久化边界以该文档为唯一事实来源。最后校准：2026-08-13（含 P2 专业视频节点）。

> Agent 是**画布编排者**：通过画布 API（后端端点）创建/更新项目画布、添加节点（技能节点/模型节点）、配置连线、触发执行与查询状态。不再直接生成内容——内容生成全部发生在画布节点内。

## 画布 API（后端开放端点）

前缀 `/api/v1/video-jobs/{job_id}`：

| 操作 | 端点 | 说明 |
|---|---|---|
| 创建/更新项目 | `POST /api/v1/video-jobs` | 建项目画布（`work_mode=agent`） |
| 全量写画布 | `PUT /free-graph` | 一次性写入 nodes/edges（agent 与 free 模式均可） |
| 读取画布 | `GET /free-graph` | 返回 `{nodes, edges}` |
| 添加节点 | `POST /free-graph/nodes` | 图片、视频、文本、音频、时间线、图像处理和专业视频能力节点 |
| 更新节点 | `PUT /free-graph/nodes/{node_id}` | 合并更新配置（prompt/模型/比例/分辨率/时长…） |
| 删除节点 | `DELETE /free-graph/nodes/{node_id}` | 连带删除关联边 |
| 添加连线 | `POST /free-graph/edges` | `{from, to}`（上游 → 下游） |
| 删除连线 | `DELETE /free-graph/edges/{edge_id}` | 按边 id 删除 |
| 触发执行 | `POST /canvas-tasks` | 按服务端解析的 `selected/downstream/all` scope 创建 durable CanvasTask；上游产物自动注入 |
| 兼容单节点执行 | `POST /free-nodes/run` | 保留旧响应形状，内部仍只创建同一种 durable CanvasTask，不直接调用 Provider |
| 查询状态 | `GET /{job_id}`、`GET /artifacts` | 任务状态、节点产物 |

核心实现：`boombuble/orchestrator/canvas.py` 的 `CanvasService`（节点/连线 CRUD，路由端点与 Agent 工具共用）。生产权威存储是项目级 immutable `CanvasGraph` revision 及其 normalized nodes/edges；`job.meta.free_graph` 仅是 legacy bootstrap 与兼容镜像，漂移不会影响执行。

## Agent 工具（画布编排命令）

`boombuble/agents/react_agent.py` — Coordinator 每轮三选一（tool / ask / respond）。World State 由确定性 Observer 投影，Coordinator 不得用 `canvas_query` 轮询进度。

| 工具 | 对应端点 | 参数 | 边界 |
|---|---|---|---|
| `canvas_init` | `PUT /free-graph` | `nodes`、`edges`（数组） | 全量重置画布 |
| `canvas_patch` | 一次 canvas revision | `create_nodes`、`update_nodes`、`create_edges` | 把多个创建/更新/连线提交为一次图编辑；不含 run |
| `canvas_add_node` | `POST /free-graph/nodes` | `kind`、`prompt`、`content`、`title`、`model`、比例/分辨率/时长、`provider`、`voice`、`reference_uris`、`operation_config` | 支持运行时 `CanvasNodeKind` 注册的生成、时间线、图像处理和专业视频节点；text/脚本正文写入 `content`，不传 id 时自动生成 |
| `canvas_update_node` | `PUT /free-graph/nodes/{id}` | `node_id` + 同上字段 | 合并更新，不覆盖未涉及字段 |
| `canvas_connect` | `POST /free-graph/edges` | `from`、`to`（节点 id）、可选 `from_port` / `to_port` | 复用手动画布 typed-port 校验，拒绝不兼容端口、自环、重复或未知节点 |
| `canvas_run_node` | `CanvasTaskService.enqueue_explicit`（与 `POST /canvas-tasks` 共用执行边界） | `node_id`、可选 `force` | 创建 durable CanvasTask，由 outbox/Worker 调用真实 Provider；只使用显式上游连线或节点 `reference_uris`。已成功节点默认跳过，明确重跑时才用 `force=true` |
| `canvas_query` | `GET /free-graph`、`GET /{job_id}` | 可选 `node_id` | 只读兼容能力；重复且无变化时结束本轮，有未完成任务时进入 waiting_task，不再作为进度轮询 |
| `canvas_delete_node` | `DELETE /free-graph/nodes/{node_id}` | `node_id` | 需要与节点、画布版本绑定的一次性确认 |
| `canvas_disconnect` | `DELETE /free-graph/edges/{edge_id}` | `edge_id` 或 `from`+`to` | 需要与连线、画布版本绑定的一次性确认 |
| `canvas_restore_version` | 画布版本恢复 | `version` | 恢复为新的头版本，需要一次性确认 |
| `canvas_inspect_media` | 读取节点媒体 | `node_id` | 将指定图片/缩略图加入下一次视觉判断；没有视频缩略图时只读取元数据 |

## 运行时边界

- Agent 工具是画布的辅助控制面，不是用户使用画布的入口门槛。用户创建的空白项目可以直接通过自由节点 API 添加、配置和执行节点。
- `canvas_run_node` 与用户手动运行使用同一执行能力；没有 Agent 消息或 `styleLock` 不能作为普通节点执行的前置条件。

- 每轮最多 **32 步**（`react_max_steps=32`）作为最后的安全熔断，正常任务会在完成、追问或检测到重复动作时提前结束；到顶后会保存调用记录并显示“继续执行”选项。该上限不是按节点数或生成次数计费，而是按 ReAct 的 tool/ask/respond 决策次数计数。
- 工具失败写入 observation，必须读错误、修正节点配置或向用户说明，不允许假装成功
- `ask` 一次只问一个问题，给 2–4 个选项
- 编排原则：先搭节点与连线（生图 → 生视频 → 配音），再按依赖序执行、逐步查询
- 画风一致性是 Agent 生成媒体时的可选增强：用户明确指定画风才保存并继承 `styleLock`；未指定时只能提示，不得阻断 Agent 生成。手动自由节点不经过该提示。

### 专业视频节点

| 节点 | 确定输入 | 真实输出与边界 |
|---|---|---|
| Agent 对话 | 剧本、角色、道具、场景和分镜需求 | 未要求落画布时直接返回结构化拆解；明确要求角色卡、道具卡或场景卡时，使用多个独立 text 节点保存可编辑卡片，场景卡保留 `duration_sec=15`；不创建旧的专业制作拆解 workflow 节点 |
| `media_qa` | 一个真实视频 | `media-qa/v1`；由 FFprobe/FFmpeg 测量解码、时长、尺寸、画幅和音轨，失败报告仍可审计 |
| `variant_experiment` | 至少两个内容不同的真实视频、可选真实指标 | `variant-experiment/v1`；不生成媒体、不虚构指标，指标完整时才给 winner |
| `publish_video` | 一个视频、该视频通过态 QA、可选实验报告 | 不可变视频交付与 `publish-manifest/v1`；仅 `project_download`，不会外部投放 |

这些节点不是五套新 Agent 工具。用户可手动创建/运行，Agent 也可经现有 `canvas_add_node`、`canvas_connect`、`canvas_run_node` 编排；二者进入同一 CanvasTask/Worker、权限、锁、费用与写回边界。五个本地确定性节点的 Provider 调用与执行费用均为 0。

## 稳定 Agent Capability Registry

`boombuble/agents/capabilities.py` 为当前 ReAct 工具提供稳定业务 ID、展示标签和 `read | mutate | execute` effect。执行模式策略依赖 capability effect，不依赖自然语言关键词或可替换的内部工具名。节点类型和端口集合以 `boombuble/orchestrator/canvas_ports.py` 为准，并由契约测试校验 Agent schema 未漂移。

## 兼容流水线能力注册表（不属于当前 ReAct 工具）

`boombuble/agents/registry.py` — `build_agent_registry()` 供固定流水线 Worker 使用，不代表这些名称已注册为 ReAct 工具：

```
demo 全量 + 真实替换：
  GENERATE_SCRIPT     → LLMScriptAgent         （LLM 脚本）
  COMPLIANCE_REVIEW   → LLMComplianceAgent     （LLM 合规）
  Agent 对话           → Script/Storyboard Agent（直接完成剧本、角色、道具和分镜规划）
  SYNTHESIZE_VOICE    → TencentVoiceAgent      （腾讯 TTS）
  PROCESS_ASSETS      → VolcAssetAgent         （Seedream 生图）
  COMPOSE_VIDEO       → VolcRenderAgent        （Seedance 图生视频）
```

## 能力边界总结

- **Agent 能做**：编排画布（建节点/连线/执行/查询）；内容生成和五个专业步骤都由真实画布节点执行。QA、实验和发布不是独立 ReAct 工具，但 Agent 可像其他节点一样编排它们。
- **固定 Pipeline 已实现但不属于 ReAct 工具**：商品校验、合规、其内部脚本/分镜/媒体生成/TTS 与 FFmpeg 合成模块；Agent 不得声称已直接调用这些兼容模块。
- **当前仍不能做**：自动外部投放、伪造实验指标或把未注册的 Product Parser/Compliance/Publisher 模块冒充已执行；项目内 `publish_video` 只产生可下载交付。
- **节点约束**：生视频节点需上游生图或参考图；`mode` 支持 `first_frame`/`last_frame`/`reference`（Seedance 2.0 使用 content 级 `role`：`first_frame`/`last_frame`/`reference_image`）
