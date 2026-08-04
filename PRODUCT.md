# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

**Primary:** 电商运营与店主（自用）。  
在已有商品标题、卖点、价格与多角度实拍图的前提下，需要快速产出可发布到抖音等平台的 **9:16 短视频成片**，而不是从零剪辑。

**Job to be done:**  
「用一句话描述目标，让 Agent 自己理解、追问并设计可执行流程」，并能在智能画布上看清每一步。商品营销视频是当前最完整的一条能力链路。

**Secondary (inferred, not primary persona):**  
后续可能服务代运营/多 SKU 团队；当前产品与 Dashboard 以单任务自助生产为主。

## Product Purpose

**BoomBuble** 是通用任务 Agent 操作台：用户从自然语言目标开始，Agent 判断意图、补齐必要上下文并规划节点，再调用已注册的能力完成任务。商品信息、素材和成片是其中一个能力域，不是全局输入前提。

**Success means:**

- 用户能在 Dashboard 用底部对话描述任意当前支持的任务，由 Agent 追问必要信息、生成节点计划，并在智能画布上看到流程与产物预览。
- 单次任务可在合理时间内得到 **15–30 秒、9:16** 可用成片（或明确失败原因与可重跑点）。
- 商品外观以用户上传的实拍多角度图为身份锚点，避免「AI 乱画成另一台设备」。

## Positioning

相对「一个大模型黑盒一键出片」或纯模板工具，可同时主张且已部分落地：

1. **Agent 规划、节点可观测、可局部重跑** — Planner Agent 根据自然语言意图选择并连接能力；商品视频只是当前最完整的节点域，任务状态与 artifacts 可追踪。  
2. **商品实拍一致性优先** — 多角度真机图；特写等镜头可原图锁定，场景镜再做多参考生图。  
3. **国内云链路默认可用** — 火山 Seedream 生图 / Seedance 图生视频；LLM 可接方舟或 OpenAI-compatible；TTS（腾讯云等）**可选**，可改用视频模型原生有声。

## Operating Context

- **工作流:** 打开新项目 → 在 Agent 对话中描述目标 → Agent 判断意图并按需追问 → Planner Agent 生成 WorkflowPlan → 已注册能力按依赖执行 → 智能画布节点点亮 → 交付结果或继续对话。  
- **环境:** 本地/开发默认 Postgres + Redis（Docker Compose），API `:8000`，Dashboard Vite `:5180`，Worker Arq。  
- **材料:** 由 Agent 根据任务类型按需收集；商品视频通常需要商品信息、卖点、时长和参考图。  
- **主交互台:** 智能画布 + 底部 Agent 对话；领域参数只作为可选上下文，不作为新项目的必填表单。

## Capabilities and Constraints

### Confirmed capabilities (implemented or in active MVP path)

- Product brief → video job API（创建 / 查询 / artifacts / rerun）
- 通用 Planner Agent + Orchestrator + Arq 动态 DAG（商品视频能力域已接入执行器）
- LLM：脚本 / 合规 / 分镜（口播字数与目标时长对齐）
- 生图：Seedream + 商品参考 / 原图锁定策略
- 视频：Seedance i2v，`generate_audio` 与 TTS 策略互斥可配
- TTS：可选（默认关闭时跳过，使用模型原生音频）
- FFmpeg 成片拼接；外部 TTS 开启时混入口播
- Dashboard：通用 Agent 智能画布 + 对话 Composer + 媒体预览代理

### Constraints / non-goals (MVP)

- 成片时长 **15–30s**，画幅 **9:16**；不做长视频
- **不做** 数字人、复杂角色一致性、多平台自动投放
- 边界仍在演进：PRODUCT 以**已实现与用户确认的边界**为准，规划能力不写成已交付承诺

### Terminology

| Term | Meaning |
|------|---------|
| Job | 一次商品成片任务 |
| Agent / Task | Planner 选择的一项通用或领域能力（research、create、script、compose…） |
| Artifact | 中间/最终产物（脚本、图、音、视频等） |
| Product ref (p1/p2…) | 用户上传的多角度商品实拍 |
| TTS optional | 外部口播非硬依赖 |

### Open decisions

- 生产环境部署形态与品牌对外名称是否仅限内部代号 BoomBuble — 未决  
- 付费/配额/多租户 — 未纳入 MVP

## Brand Commitments

- **Name:** BoomBuble（代码与 README 统一）  
- **Product line description:** 通用任务 Agent（当前包含商品营销视频能力域）  
- 无已确认的对外 logo / 色板 / 字体锁定（视觉世界不在本文件定义）  
- 用户未要求固定「大厂套皮」风格；表达空间留给后续 DESIGN / new-work

## Evidence on Hand

| Asset | Path / note |
|-------|-------------|
| 工程设计 | `docs/product-video-agent-design.md` |
| 技术选型 | `docs/mvp-tech-stack.md` |
| README 与快速开始 | `README.md` |
| 后端 | `boombuble/`（API、worker、agents、media） |
| Dashboard | `apps/dashboard/`（画布 + Composer） |
| 本地任务产物样例 | `data/storage/jobs/`、`data/storage/uploads/` |

**Do not fabricate:** 客户证言、GMV/转化数据、未上线功能的截图营销文案、竞品对标数字。

## Product Principles

1. **计划可见优于黑盒一键** — Agent 生成的节点、依赖、状态、产物与失败原因都可见，支持局部重跑。  
2. **真机身份高于生成花活** — 商品外观以用户实拍为准，生成只做可控增强。  
3. **可选能力不挡主路径** — 如 TTS 可关，不因配音服务拖死成片。  
4. **模板化生产 + 生成式增强** — 固定营销结构（钩子→痛点/卖点→证据→CTA），生成填充而非纯自由电影。  
5. **国内可跑通优先** — 默认链路以国内云与本地依赖可启动为准。
6. **Agent 决策、服务端约束** — Planner 可以选择能力和依赖，但只能输出受 schema 约束的节点图；服务端负责校验、区分概念步骤与可执行能力并提供安全 fallback。

## Accessibility & Inclusion

无单独合规标准声明。Dashboard 为 Web 操作台，后续设计应保持可读对比度与键盘可达的基础操作（发送、节点查看）；具体 WCAG 等级未承诺。
