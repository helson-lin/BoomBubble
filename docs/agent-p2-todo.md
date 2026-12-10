# Creative Skill P2 优化待办

> **历史阶段记录。** 下列通过数和勾选是 2026-08-09～10 的阶段快照，不能替代当前 CI。当前架构以 [`agent-runtime.md`](agent-runtime.md) 为准；E2E/真实 PostgreSQL 后续回归、勘误、修复与最新门禁结果见 [`agent-review-todo-2026-08-12.md`](agent-review-todo-2026-08-12.md)。对应轮次的原始 contract/evaluation 保存在 `docs/implementation/creative-skills-p2/`。

状态说明：`[ ]` 未开始，`[-]` 进行中，`[x]` 已完成。P2 延续 Agent P0/P1 的安全边界，但作为独立产品阶段编号。

## 已冻结产品决策

- Creative Skill 是声明式创作知识与约束，不执行代码、不定义 DAG、不注册新工具。
- Skill 使用稳定 capability ID；内部工具名不得写入已发布 manifest。
- 节点类型通过独立 `allowed_node_kinds` 收紧，不能依赖通用执行 capability 表达。
- 模型默认值必须同时保存 provider 与 model，避免同名模型歧义。
- 封面与参考素材只引用现有 Asset ID，不接受 URI、URL 或文件路径。
- 校验预览是确定性纯校验，不调用 LLM 或媒体 Provider，不产生任务和费用。
- 默认成本策略采用所有合法服务配置都可接受的最严格值：最多 1 个媒体任务、0 元起确认。
- 会话绑定固定到明确版本；发布新版本不会静默改变已绑定会话，用户需要重新选择。
- 禁用后的 Skill 只能通过重新发布一个新版本恢复为 active，不提供绕过校验的直接启用接口。
- Skill 与 Agent 都保持可选；空项目和手动画布不依赖 Skill、Agent 消息或 `styleLock`。

## P2-A：私有 Skill 数据与 API

- [x] **P2-01 严格 Manifest v1**
  - Pydantic `extra=forbid`，稳定 `schema_version=1`。
  - 校验 capability、node kind、provider+model、内容长度、资产 ID 和成本收紧策略。
- [x] **P2-02 私有 Skill 数据模型**
  - 建立 `creative_skills` 与 `creative_skill_versions`。
  - 草稿与已发布版本分离；版本不可变；删除为软删除。
- [x] **P2-03 草稿 CRUD**
  - 当前用户可列表、创建、读取和带 revision 更新自己的草稿。
  - 其他用户对所有 Skill ID 操作统一得到 404。
- [x] **P2-04 校验与零费用预览**
  - 返回错误、警告、压缩上下文摘要、预计上下文 token 和能力覆盖。
  - 明确 `will_execute=false`、`media_tasks_created=0`。
- [x] **P2-05 发布与不可变版本**
  - 发布时锁定 Skill 行、重新校验素材和模型，原子创建递增版本。
  - 后续草稿修改不得改变历史版本 JSON 与 hash。
- [x] **P2-06 复制、禁用和软删除**
  - 复制仅允许自己的 Skill，并重新鉴权素材。
  - 禁用/删除不删除历史版本；删除后不能继续操作。
- [x] **P2-07 审计与 OpenAPI**
  - 写入不含完整 instructions、URI、素材内容或凭据的审计摘要。
  - 所有端点具有唯一、稳定的 operation ID。
- [x] **P2-08 P2-A 验收**
  - 迁移、schema、API、所有权、版本、资产和无副作用测试通过。
  - Agent、画布、Dashboard 既有测试全绿。

### P2-A 验收记录（2026-08-09）

- 后端全量：475 passed，4 skipped。
- Creative Skill 真实 PostgreSQL：1 passed，覆盖跨用户 404、并发发布、版本不可变、素材失效重验和软删除保留。
- Dashboard：90 passed；production build 与 lint 通过。
- Ruff、OpenAPI、迁移静态契约、`git diff --check` 通过；本地数据库已位于 Alembic `016 (head)`。
- 后端与测试架构只读终审均为 PASS，无 blocker/high。
- 全库 `alembic check` 仍报告 P2 前已存在的索引/约束 metadata drift；Creative Skill 表没有 drift，遗留项不并入本轮提交。

## P2-B：会话绑定与运行快照

- [x] **P2-09 会话 Skill 绑定**
  - 增加绑定/取消接口；每个会话最多一个固定版本。
- [x] **P2-10 AgentRun 不可变快照**
  - turn 启动事务内重新鉴权并复制 exact version snapshot。
  - 后台 resume 只读取 AgentRun snapshot，不追随当前草稿或新版本。
- [x] **P2-11 禁用、删除与素材失效语义**
  - 禁止新绑定；历史快照仍可解释但不能重新激活失效素材。

### P2-B 验收记录（2026-08-09）

- 会话绑定选择 Skill 的当前已发布版本并保存明确版本号；后续发布不会自动升级，重新绑定才会切换。
- Agent turn 在创建消息与 `AgentRun` 前锁定并复核绑定、版本、素材与配置，随后复制不可变快照；失效绑定不会覆盖旧后台轮次或创建空运行。
- 后台 resume 只校验并读取原 `AgentRun` 快照，不查询当前会话绑定；解绑不删除历史快照。
- 跨用户 Skill 绑定返回 404；共享项目中的其他成员只能看到 `private` 摘要，不能读取 Skill ID、名称、hash 或 instructions。
- 后端全量：482 passed，5 skipped；P2-A/P2-B 真实 PostgreSQL：2 passed；Dashboard：91 passed，build 与 lint 通过。
- Ruff、OpenAPI、迁移静态契约和 `git diff --check` 通过；本地数据库位于 Alembic `017 (head)`。
- 全库 `alembic check` 仍只报告 P2 前已存在的索引/约束 metadata drift；017 新表与字段没有新增 drift。
- P2-B 不向 ReAct 注入 Skill，也不改变工具或节点权限；这些边界留在 P2-C。Dashboard 管理和选择入口留在 P2-E。

## P2-C：ReAct 安全接入

- [x] **P2-12 active_skill 上下文治理**
  - 作为不可信用户数据注入，确定性限制在 3,000 字符以内。
- [x] **P2-13 Capability 与 Node Kind 求交**
  - 平台能力、用户权限、Skill capability、节点类型与执行模式共同收紧。
- [x] **P2-14 默认参数与风格编译**
  - 用户本轮明确要求优先；无效 provider/model 组合显式拒绝。
  - 只有显式选择 `style.mode=locked` 的 Skill 才允许生成可审计风格锁。
- [x] **P2-15 节点来源追踪**
  - 画布 canonical schema 保存受控的 `skill_id + version + agent_run_id` 来源。

### P2-C 验收记录（2026-08-10）

- `active_skill` 以 `trust=untrusted_user_data` 注入 ReAct user payload；指令摘要复用 `compile_context_summary`，硬上限 3000 字符。
- 工具集合 = 平台注册 ∩ 执行模式 effect ∩ Skill `allowed_capabilities`；节点 kind 与 `canvas_run_node` 受 `allowed_node_kinds` 收紧。
- Skill defaults 仅填充缺失字段；显式 provider/model 优先；目录外组合返回 `skill_node_policy_rejected`。
- 仅 `style.mode=locked` 编译可审计 `styleLock`；创建节点写入 `source.skill_id/version/agent_run_id`。
- 无 Skill 时工具与手动画布行为保持原状。

## P2-D：LLM 与媒体联合预算

- [x] **P2-16 Usage 缺失语义**
  - 区分真实 0 token 与 Provider 未返回 usage。
- [x] **P2-17 LLM 费率与快照**
  - 按 provider、model、配置版本记录输入/输出费率和人民币成本。
- [x] **P2-18 下一步费用预测与联合确认**
  - 预计累计费用包含已发生 LLM、下一步 LLM、媒体费用与未知来源。
  - Skill 成本策略只能取更严格上限。

### P2-D 验收记录（2026-08-10）

- `chat_structured` 以 `usage_present` 区分真实 0 token 与缺失 usage；缺失不会记为已知 ¥0。
- ProviderConfig `pricing.input_per_1k_tokens/output_per_1k_tokens` 写入 `AgentRun.rate_snapshot.llm`，已知费率时累计 `llm_estimated_cost_cny`。
- 媒体提交前联合投影 `incurred_llm + incurred_media + next_media`；已知累计超阈值或媒体费率未知时要求确认。
- Skill `cost_policy` 与服务器取 `min`，只能收紧 `max_media_tasks` 与 `confirmation_cny`。
- 后台 resume 继续使用 AgentRun 快照中的 Skill 与已累计 LLM/媒体费用。

## P2-E：Dashboard 与端到端

- [x] **P2-19 输入框 Skill 选择器**
  - 选择、取消、固定版本标签、刷新恢复和明确错误状态。
- [x] **P2-20 我的 Skill 管理页**
  - 列表、搜索、创建、编辑、校验、发布、复制、禁用和删除。
- [x] **P2-21 参考素材与校验面板**
  - 只从当前有权资产中选择；显示上下文和费用覆盖，不伪造执行结果。
- [x] **P2-22 E2E 与零回归**
  - 创建→发布→绑定→执行→来源追踪完整闭环。
  - 无 Skill Agent 与手动画布保持原行为。

### P2-E 验收记录（2026-08-10）

- Dashboard 侧栏增加「Skill」页：`SkillsPanel` 支持列表/搜索/新建/编辑/校验/发布/复制/禁用/软删除。
- 编辑器含能力与节点 kind 开关、风格模式、参考素材多选（仅当前有权资产）、成本策略与校验面板（`will_execute=false`）。
- Composer 输入栏左侧 Skill 选择器：绑定已发布版本、展示 `name · vN`、取消绑定；会话详情恢复 `active_skill`；不可用状态明确报错。
- API 客户端补齐 `/api/v1/skills*` 与会话 bind/unbind；单测覆盖列表/创建/绑定序列化。
- Playwright E2E（`e2e/creative-skills.spec.ts` + fake-api skills 路由）：创建草稿 → 校验（`will_execute=false`）→ 发布 v1 → 手动画布仍可运行 → 新建会话绑定 → Agent 流式回复 → 取消绑定。
- 无 Skill 时 Agent/手动画布路径保持可选；后端既有 P2-A～D 契约不变。
- Dashboard 全量单测 98 passed；`tsc -b` 通过；creative-skills e2e 1 passed。
