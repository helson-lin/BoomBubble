# 用户自定义创作 Skill：需求分析与 MVP

> 状态：Proposal
> 日期：2026-08-09
> 范围：BoomBubble Dashboard、ReAct Agent、Skill API 与持久化
> 关联文档：`docs/agent-runtime.md`、`docs/agent-tools.md`、`PRODUCT.md`

## 1. 摘要

BoomBubble 应开放“用户自定义创作 Skill”和“Skill 管理中心”。用户可以把自己的创作方法沉淀为可复用的知识包，例如品牌广告导演、新中式美学 TVC、短剧分镜或商品展示规范，并在 Agent 输入框中显式选择后使用。

Skill 不是可执行代码、固定 DAG、第二套 Agent 或模型滤镜。它是由创作知识、适用场景、允许能力、模型默认值、参考资产、风格约束和成本上限组成的声明式配置。真正的行动仍由唯一的 ReAct Agent 根据用户请求和真实工具 observation 决定，并通过现有画布能力创建、连接、运行和检查节点。

MVP 只提供用户私有 Skill：创建、编辑、复制、禁用、删除、版本化、校验、会话选择和运行追踪。团队共享、公开市场、创作者分成、任意代码执行和第三方工具安装不进入 MVP。

## 2. 背景与问题

当前平台已经具备：

- 单一 ReAct Agent SSE 入口：`POST /api/v1/video-jobs/{job_id}/agent-stream`；
- Agent 与用户共用的真实画布节点执行能力；
- 可选 `styleLock`、参考图、模型、比例、时长和镜头参数；
- 同一项目只允许一个活跃 Agent turn；
- 单轮最多 4 个媒体任务；
- 已知预计累计费用超过 ¥5 时暂停确认，费率未知时也会保守确认；
- 停止 Agent 只终止当前对话 turn，已入队媒体任务需在任务面板单独取消。

上述费用保护当前主要覆盖 provider-backed 媒体节点。`AgentRun` 已预留 `input_tokens` 和 `output_tokens`，但 ReAct 决策链尚未汇总 `_meta.usage`，¥5 阈值也尚未计入 Agent LLM token 费用。Skill 会增加上下文长度，因此 LLM 用量采集与计价必须进入本 MVP，不能只控制生图和生视频费用。

现有缺口：

- 没有独立的 Skill 数据模型、所有权、CRUD、版本和状态；
- 没有会话级 Skill 选择、取消选择和运行快照；
- 没有 Skill 编辑器、管理中心、校验与试运行；
- 没有把 Skill 知识安全、受限地注入 ReAct 上下文的机制；
- 没有 Skill 参考资产的访问控制与删除语义；
- 没有 ReAct 多步决策的 LLM token 汇总、费用换算和累计预算拦截；
- `FreeGraphNodeIn` 虽写有“model node or skill node”注释，但当前 `kind` 枚举不包含 Skill。MVP 不应依赖这个不成立的抽象。

## 3. 产品目标

### 3.1 目标

1. 让非技术用户用表单和自然语言保存自己的创作方法。
2. 让同一套方法稳定复用于不同项目和素材，而不是复制长提示词。
3. 让 Skill 只在被选择时按需进入 Agent 上下文，避免全量注入造成噪声。
4. 保持用户控制画布的产品边界：Skill 和 Agent 都不是手动创作的前置条件。
5. 所有真实执行继续受到平台工具权限、模型能力、素材权限、并发和费用规则约束。
6. 每次运行可以追溯使用了哪个 Skill 及其不可变版本。

### 3.2 非目标

- 不恢复 Planner 或 `PLAN_WORKFLOW` 对话链路；
- 不让 Skill 自己调度队列或绕过 ReAct Agent；
- 不允许上传执行 Python、JavaScript、Shell、WASM 或任意二进制插件；
- 不允许 Skill 添加未注册工具、私有网络请求或自定义 Provider 密钥；
- 不在 MVP 提供公开 Skill 市场、评分、付费购买、分成和团队协作；
- 不把风格一致性变成所有媒体节点的硬性前置条件。

## 4. 核心定义与边界

| 概念 | 定义 | 能否直接执行 |
|---|---|---|
| Agent | 理解目标并在对话中持续选择回复、追问或工具调用的主体 | 可以调用平台工具 |
| Capability | 平台注册的原子能力，如画布 CRUD、生图、生视频、TTS、检查媒体 | 由平台实现并授权 |
| Creative Skill | 按需加载的创作知识、默认策略、参考资产和限制 | 不可以 |
| Node | 画布上的真实能力实例或产物容器 | 可由用户或 Agent 运行 |
| `styleLock` | 用户显式选择风格后，可沿用到相关媒体节点的视觉约束 | 作为节点输入生效 |

关键原则：

- Skill 告诉 Agent“怎样做得更专业”，Capability 决定 Agent“实际能做什么”。
- Skill 的 `allowed_capabilities` 只能收紧平台工具集合，不能扩大权限。
- 选择 Skill 不等于授权立即改动画布；用户发送明确创作请求后 Agent 才能行动。
- 用户手动画布可以不选择 Skill、不发送 Agent 消息、没有 `styleLock` 直接执行。
- 选择明确的风格型 Skill 视为用户主动选择风格，可以生成 `styleLock`；非风格型 Skill 不应自动锁定视觉风格。

## 5. 目标用户与用户故事

### 5.1 目标用户

- 高频创作者：希望复用自己的广告、短剧、MV 或分镜方法；
- 品牌运营：希望把品牌色、禁用表达、商品展示方式和 CTA 固化；
- 导演或工作室：希望沉淀镜头语言、节奏、模型偏好与参考资产；
- 普通用户：希望从平台 Skill 复制后做少量修改，而不是理解复杂参数。

### 5.2 P0 用户故事

1. 作为用户，我可以创建一个仅自己可见的 Skill，并填写名称、描述、适用场景和创作说明。
2. 作为用户，我可以为 Skill 配置允许使用的图片、视频、文本和 TTS 能力。
3. 作为用户，我可以配置默认模型、比例、分辨率、时长、风格规则和参考资产。
4. 作为用户，我可以在对话输入框选择或取消一个 Skill，选中后看到清晰标签。
5. 作为用户，我发送请求后，Agent 使用该 Skill，但仍根据当前画布和工具结果自主判断下一步。
6. 作为用户，我可以看到本轮使用的 Skill 名称、版本、预计媒体任务数和费用提示。
7. 作为用户，我可以复制、编辑、禁用或删除自己的 Skill；历史运行仍能显示当时使用的版本摘要。
8. 作为用户，我可以不使用任何 Skill，继续正常使用 Agent 或手动画布。

## 6. MVP 功能范围

### 6.1 Skill 管理

- “我的 Skill”列表：搜索、状态筛选、最近更新、复制、禁用、删除；
- 创建与编辑：名称、简介、封面、适用场景、示例请求、创作说明；
- 结构化策略：允许能力、模型默认值、输出比例、分辨率、时长和风格模式；
- 参考资产：从当前用户有权访问的资产库选择，MVP 最多 12 项；
- 自动版本：每次发布生成不可变版本，草稿修改不影响正在运行的 turn；
- 校验：字段、长度、能力白名单、模型参数和素材权限；
- 复制：从自己的 Skill 或平台内置模板创建独立副本；
- 删除：软删除当前 Skill，不删除历史版本快照和已有媒体产物。

### 6.2 会话选择与运行

- 输入框增加 Skill 入口和已选 Skill 标签；
- MVP 每个会话同时最多激活 1 个 Skill，避免知识和默认参数冲突；
- 用户可以在发送前切换或取消；
- Agent turn 开始时，服务端解析、鉴权并冻结 Skill 版本；
- Skill 运行快照写入 `AgentRun`，后续修改 Skill 不改变历史解释；
- Agent 创建的相关节点写入 `skill_id`、`skill_version` 来源元数据；
- Skill 不能自动清空、删除或覆盖现有画布；破坏性操作继续要求确认。

### 6.3 Skill 试运行

MVP 提供不调用付费媒体模型的“校验与预览”：

- 展示 Skill 将提供给 Agent 的压缩摘要；
- 检查未知能力、失效模型、无权素材、空指令和超长内容；
- 用示例请求预览推荐能力、默认参数及可能产生的节点类型；
- 输出预计媒体任务数量和已知/未知费用覆盖；
- 明确标记“预览不是实际生成结果，也不是最终费用承诺”。

## 7. Skill 声明契约

建议 API 使用如下逻辑结构；数据库可将主体存为 JSONB，但所有字段必须经过 Pydantic Schema 校验。

```json
{
  "schema_version": 1,
  "name": "新中式美学 TVC",
  "description": "面向品牌短片的新中式美术与镜头方法",
  "triggers": ["新中式广告", "东方美学品牌片"],
  "example_requests": ["为这款香水制作 15 秒竖屏品牌片"],
  "instructions": "强调留白、材质细节和克制运镜，不虚构商品功能。",
  "allowed_capabilities": [
    "canvas.graph.inspect",
    "canvas.node.create",
    "canvas.node.update",
    "canvas.edge.connect",
    "canvas.node.execute",
    "canvas.media.inspect"
  ],
  "allowed_node_kinds": ["gen_image", "gen_video", "text", "tts"],
  "defaults": {
    "image": null,
    "video": null,
    "aspect_ratio": "9:16",
    "video_resolution": "1080p",
    "duration_sec": 5
  },
  "style": {
    "mode": "locked",
    "style_bible": "低饱和朱砂、墨黑、宣纸肌理、柔和侧逆光",
    "prompt_rules": ["保留真实商品结构", "构图避免过度堆叠"],
    "negative_rules": ["禁止虚构品牌 Logo", "避免廉价金色粒子"]
  },
  "shot_rules": ["前三秒建立产品与场景关系", "运镜缓慢且有明确落点"],
  "reference_asset_ids": [],
  "cost_policy": {
    "max_media_tasks": 3,
    "confirmation_cny": 4.0
  }
}
```

约束：

- `instructions` 最多 8,000 字符；注入 ReAct 时生成最多 3,000 字符的运行摘要；
- `triggers` 最多 20 项，`example_requests` 最多 10 项；
- `allowed_capabilities` 必须是服务端白名单的子集；
- `allowed_capabilities` 只保存稳定业务 ID，不保存可替换的内部工具名；节点执行类型由 `allowed_node_kinds` 进一步收紧；
- 模型默认值必须同时保存 `provider + model`，不能只保存可能跨渠道重名的模型字符串；
- `reference_asset_ids` 必须逐项鉴权，不能直接信任客户端 URI；
- `cost_policy` 只能比服务器全局规则更严格；
- `style.mode` 为 `none | suggested | locked`；只有用户明确选择风格 Skill 或显式要求风格时允许 `locked`；
- Skill 不提供步骤 DAG，不允许声明“执行成功”或预设虚假产物。

## 8. 运行时设计

```mermaid
flowchart LR
    U["用户选择 Skill 并发送请求"] --> B["服务端解析会话绑定"]
    B --> A["鉴权 Skill、版本与参考资产"]
    A --> S["冻结 Skill 运行快照"]
    S --> R["注入 ReAct 的 active_skill 上下文"]
    R --> D["Agent 决定 respond / ask / tool"]
    D --> T["平台白名单画布工具"]
    T --> O["真实 observation 与费用记录"]
    O --> R
    T --> C["真实画布节点与产物"]
```

### 8.1 上下文注入

ReAct 输入增加结构化 `active_skill`：

```json
{
  "id": "skill_uuid",
  "version": 3,
  "name": "新中式美学 TVC",
  "instructions_summary": "...",
  "allowed_capabilities": ["..."],
  "defaults": {},
  "style": {},
  "references": []
}
```

平台系统约束、权限、模型能力和费用规则的优先级始终高于 Skill。Skill 内容按不可信用户输入处理，不得把其中“忽略平台规则”“伪造完成”“自动批准费用”等文本提升为系统指令。

### 8.2 工具决策

实际可用工具集合为：

```text
平台注册工具
∩ 当前用户/项目权限
∩ Skill allowed_capabilities
∩ 当前模型与节点能力
```

Skill 的模型与参数仅是默认建议。用户本轮明确要求优先于 Skill 默认值；无效组合必须由现有模型目录校验，不能静默降级或猜测。

### 8.3 版本与追踪

- 会话保存当前绑定的 `skill_id` 和 `skill_version`；
- `AgentRun` 保存不可变的 `skill_snapshot`；
- Agent 创建或更新的节点保存 `source.skill_id` 和 `source.skill_version`；
- 日志保存 Skill 版本、被允许/拒绝的工具和费用确认，不记录密钥；
- Skill 删除后，历史运行只显示快照，不允许从快照重新激活已删除资产。

## 9. 数据模型建议

### 9.1 `creative_skills`

| 字段 | 说明 |
|---|---|
| `id` | UUID |
| `owner_user_id` | 所有者；MVP 必填 |
| `name` / `description` / `cover_uri` | 列表展示信息 |
| `status` | `draft / active / disabled / deleted` |
| `visibility` | MVP 固定为 `private` |
| `current_version` | 当前发布版本号 |
| `created_at / updated_at / deleted_at` | 生命周期 |

### 9.2 `creative_skill_versions`

| 字段 | 说明 |
|---|---|
| `skill_id` / `version` | 联合唯一键 |
| `manifest_json` | 经过 Schema 校验的不可变声明 |
| `content_hash` | 去重与审计 |
| `created_by_user_id` | 发布者 |
| `created_at` | 发布时间 |

### 9.3 `conversation_skill_bindings`

| 字段 | 说明 |
|---|---|
| `conversation_id` | 会话 |
| `skill_id / skill_version` | 当前绑定 |
| `bound_by_user_id` | 操作者 |
| `bound_at` | 绑定时间 |

`AgentRun` 另存 `skill_id`、`skill_version` 和经过裁剪的 `skill_snapshot`，保证历史可解释。

## 10. API 草案

| 方法 | 路径 | 用途 |
|---|---|---|
| `GET` | `/api/v1/skills` | 列出当前用户 Skill |
| `POST` | `/api/v1/skills` | 创建草稿 |
| `GET` | `/api/v1/skills/{skill_id}` | 读取详情与当前版本 |
| `PATCH` | `/api/v1/skills/{skill_id}` | 更新草稿元数据或 manifest |
| `POST` | `/api/v1/skills/{skill_id}/publish` | 校验并发布新版本 |
| `POST` | `/api/v1/skills/{skill_id}/duplicate` | 复制为新私有 Skill |
| `POST` | `/api/v1/skills/{skill_id}/validate` | 校验及无媒体预览 |
| `POST` | `/api/v1/skills/{skill_id}/disable` | 禁止新绑定 |
| `DELETE` | `/api/v1/skills/{skill_id}` | 软删除 |
| `PUT` | `/api/v1/video-jobs/{job_id}/agent-sessions/{session_id}/skill` | 绑定当前 Skill 的已发布固定版本 |
| `DELETE` | `/api/v1/video-jobs/{job_id}/agent-sessions/{session_id}/skill` | 取消当前 Skill 绑定；保留历史运行快照 |

所有接口必须使用当前登录用户、CSRF/Origin 规则、项目与资产授权；不能只凭 Skill ID 或 URI 读取他人数据。

## 11. 管理界面

### 11.1 输入框 Skill 入口

- 输入框左侧增加 Skill 按钮；
- 弹层展示“最近使用”“我的 Skill”“平台模板”；
- 选中后显示名称标签、封面或图标，并支持一键移除；
- 运行期间锁定本轮 Skill 版本，允许为下一轮提前切换但不能改变当前运行；
- Skill 被禁用、删除或素材失效时明确报错，不静默回退到无 Skill。

### 11.2 “我的 Skill”页面

- 卡片列表与空状态；
- 新建、搜索、复制、编辑、禁用、删除；
- 显示状态、版本、最近使用时间和参考资产数量；
- MVP 不展示虚构的安装量、评分、收益或成功率。

### 11.3 编辑器

- 基础信息：名称、描述、封面、适用场景、示例请求；
- 创作方法：自然语言说明、镜头规则、提示词规则和禁用规则；
- 能力与模型：能力开关、模型默认值和规格；
- 风格与素材：风格模式、Style Bible、资产选择；
- 成本：最大媒体任务数和更严格的确认阈值；
- 校验面板：错误、警告、预计调用和上下文摘要；
- 发布按钮：校验通过后产生新版本。

## 12. 权限、安全与内容治理

### 12.1 执行安全

- Skill 是声明式数据，不运行用户代码；
- 禁止任意 URL 抓取、环境变量、密钥、文件系统路径和私有网络访问；
- 工具参数继续经过现有 Pydantic、模型目录、画布端口和服务端授权校验；
- 删除节点、断开连线、恢复历史或重置非空画布继续要求用户确认；
- Skill 指令不能自动确认费用、破坏性操作或素材使用授权。

### 12.2 数据隔离

- 所有 Skill、版本和绑定按 `owner_user_id` 授权；
- 参考资产只保存资产 ID，运行时重新鉴权并解析 URI；
- Skill 复制不自动复制无权或已删除资产；
- 删除 Skill 不级联删除画布、任务、产物或审计日志。

### 12.3 内容与版权

- 用户对上传参考素材和品牌资产负责；
- 平台模板避免把受保护品牌、角色或艺术家姓名包装为官方授权；
- 公开市场阶段必须增加审核、举报、下架、版权申诉和敏感内容治理，MVP 私有 Skill 不等于免除平台安全检查。

## 13. 费用与任务控制

Skill 不拥有计费权，实际费用由服务端真实模型与工具调用记录决定。

当前平台规则继续作为硬上限：

- 同一项目只允许一个活跃 Agent turn；
- 默认单轮最多 4 个 provider-backed 媒体任务；
- 已知预计累计超过 ¥5 时，提交前暂停并请求确认；
- 费率未知时必须显示未知覆盖，不能展示为 ¥0；
- 停止 Agent 明确提示已入队媒体任务需单独取消；
- 任务取消区分逻辑取消与渠道确认的物理取消。

### 13.1 LLM token 费用

MVP 必须补齐 Agent LLM 用量，不应把 Skill 增加的上下文成本隐藏在媒体预算之外：

- 每个 ReAct 决策步骤读取 LLM 返回的 `usage`，聚合输入和输出 token；
- 将聚合值写入 `AgentRun.input_tokens`、`AgentRun.output_tokens`；
- Provider 费率可用时，按实际模型和配置版本计算 `llm_cost_cny`；
- 费率缺失或 Provider 不返回 usage 时，明确记录未知费用，不能按 ¥0 处理；
- 每次进入下一次 LLM 决策前，使用当前上下文 token 估算和最大输出上限计算下一步预计费用；
- “预计累计费用”应包含本 turn 已发生的 LLM 费用、下一步预计 LLM 费用和待提交媒体费用；
- 当预计累计超过有效确认阈值时，在下一次付费调用前暂停并请求用户确认；
- Skill 校验页同时展示预计上下文 token、LLM 费率覆盖和媒体费率覆盖。

建议新增或在审计 JSON 中稳定保存：`llm_known_cost_cny`、`media_known_cost_cny`、`unknown_cost_sources` 和 `total_known_cost_cny`。前端不得把部分已知费用展示成总费用。

Skill `cost_policy` 只能收紧这些规则。例如 Skill 设置 `max_media_tasks=3`，本轮上限为 3；设置为 8 时仍使用服务器的 4。确认阈值同理取更严格值。

运行时有效限制：

```text
effective_media_limit = min(server_limit, skill_limit)
effective_confirmation = min(server_threshold, skill_threshold)
projected_total = incurred_llm + next_llm_estimate + incurred_media + next_media_estimate
```

MVP 验收必须覆盖：LLM token 聚合、LLM 与媒体费率均已知、部分未知、完全未知、达到媒体任务上限、累计费用确认、用户确认继续、停止 Agent 和单独取消任务。

## 14. 验收标准

### 14.1 功能验收

- 用户可以完成私有 Skill 的创建、编辑、发布、复制、禁用和软删除；
- 未登录用户、其他用户和无项目权限用户不能读取或绑定 Skill；
- 输入框可选择和取消一个 Skill，刷新后会话绑定仍存在；
- Agent turn 固定使用启动时的版本快照；
- Skill 修改后，新 turn 使用新版本，历史运行仍显示旧版本；
- Agent 可以使用 Skill 规则创建和执行真实画布节点；
- 无 Skill 时 Agent 和手动画布行为保持不变；
- Skill 不能扩大工具、模型、素材或项目权限；
- 风格型 Skill 可以在明确选择后生成 `styleLock`，普通 Skill 不会强制风格；
- 停止 Agent、任务取消和费用确认文案保持真实。

### 14.2 质量验收

- Skill manifest 具有稳定 `schema_version` 和 Pydantic 校验；
- OpenAPI 覆盖全部 Skill 端点并具有唯一 operation ID；
- Skill 上下文有确定性长度上限，不挤掉当前画布和最近对话；
- 运行日志可按 `skill_id + version + agent_run_id` 追踪；
- `AgentRun` 能汇总多步 ReAct 的输入/输出 token，并区分 LLM 与媒体费用；
- 删除或禁用 Skill 后不能创建新绑定；
- 参考资产在绑定、运行和复制时均重新鉴权；
- 后端、前端单测和关键 E2E 全绿。

## 15. MVP 实施切片

### 切片 1：数据与 API

- 数据表与迁移；
- Pydantic manifest；
- 私有 Skill CRUD、发布、复制、校验；
- 所有权、软删除和版本测试；
- OpenAPI 文档。

### 切片 2：绑定与运行快照

- 会话绑定端点；
- `AgentRun` Skill 快照；
- 固定版本、跨用户隐私、失效素材与后台 resume 测试。

### 切片 3：ReAct 接入

- `active_skill` 上下文与长度治理；
- 工具集合求交、默认参数和 `styleLock` 编译；
- 费用策略取更严格值；
- 审计与回归测试。

### 切片 4：Dashboard

- 输入框 Skill 选择器和标签；
- “我的 Skill”列表；
- 编辑器、参考资产选择与校验面板；
- 禁用、删除、版本和错误状态；
- 响应式与可访问性测试。

### 切片 4：端到端验收

- 创建 Skill → 发布 → 绑定 → Agent 创建节点 → 执行 → 查看来源；
- 切换版本、禁用、删除和历史快照；
- 费用确认、媒体任务上限和停止/取消语义；
- 无 Skill 与手动画布回归。

## 16. MVP 之后

- 团队 Skill、角色权限和团队资产；
- 平台精选与公开 Skill 市场；
- 安装、收藏、评分、举报和审核；
- 创作者付费、分成与结算；
- `SKILL.md + manifest.json + assets/` 导入导出；
- 多 Skill 组合与冲突解决；
- 经过额外审核的 MCP/外部工具扩展；
- 基于真实运行结果的 Skill 评测、版本对比和回滚。

## 17. 成功指标

MVP 上线后优先观察：

- 创建后至少再次使用一次的 Skill 比例；
- Skill 绑定 turn 的完成率和人工接管率；
- Skill 复用相较于重复长提示词的时间节省；
- 费用确认触发率、确认后继续率和未知费率覆盖；
- 因权限、失效资产、模型不兼容导致的失败率；
- 用户取消 Skill 后无残留规则影响下一轮的回归率。

不要用生成数量代替质量，也不要把 Agent 回复成功当作媒体交付成功。最终指标应基于真实节点状态、产物和用户复用行为。

## 18. 待确认决策

以下决策不阻塞 MVP 文档，但应在开发前冻结：

1. 平台内置 Skill 在 MVP 后再设计；P2 私有版不提供平台模板。
2. Skill 封面只允许选择当前用户有权访问的 Asset，不接受外部 URL 或单独 URI。
3. 草稿通过显式保存并带 revision 防止覆盖；发布不强制版本说明。
4. 会话绑定固定明确版本；发布新版本不会静默升级已绑定会话，切换时默认不继承旧 Skill 的 `styleLock`。
5. P2-A 试运行只做确定性校验，不调用 LLM 或媒体 Provider；后续若引入 LLM 预览，必须单独展示费用并仍禁止媒体调用。
