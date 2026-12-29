# 商品营销视频 Agent 专业能力蓝图

> **文档状态：专业能力蓝图，不是当前工具清单。** 本文描述 BoomBubble 中“商品营销视频”能力域的目标方案，并标明已经产品化的真实节点；文中其余 Agent/模块命名不代表已注册。当前生产行为、权限、持久化与 10 个 ReAct 工具以 [`agent-runtime.md`](agent-runtime.md) 和 [`agent-tools.md`](agent-tools.md) 为准。

## 概述

本文档给出商品营销视频这一能力域的目标工程方案。理想形态运行在通用 ReAct Agent 入口之下：用户先用自然语言描述目标，Agent 根据真实画布上下文选择已经注册的稳定 capability。剧本拆解、角色/道具整理和分镜规划由 Agent 直接完成；专业制作画布只保留媒体 QA、变体实验和项目内发布等需要可审计执行的生产节点。[cite:5][cite:10]

该方案适用于商品推荐视频、数字人口播视频、短剧带货视频和参数对比类视频。相较于单体式“一个大模型做全流程”，ReAct 控制面与独立能力执行器更适合处理素材校验、失败重试、并行生成、质量评分和多版本 A/B 测试。[cite:5][cite:11]

> 当前实现只有一个 Agent 对话运行时：ReAct SSE。固定 DAG 仅作为隔离的兼容 Pipeline；它的内部模块不是 ReAct 的回退路径或可调用工具。本文后续使用“Agent”命名时，除非明确标记“当前已注册”，均表示目标职责/模块，而不是线上工具。

### 当前实现与蓝图的边界

| 能力 | 当前状态 |
|---|---|
| 画布查询、节点创建/更新、typed-port 连线、执行、媒体检查、受审批删除/恢复 | 当前 ReAct 已注册；以 `agent-tools.md` 为准 |
| 图片、视频、TTS、文本和时间线处理 | 通过真实画布节点与 durable CanvasTask 执行 |
| `media_qa`、`variant_experiment`、`publish_video` | 当前真实画布节点；手动与 Agent 共用 CanvasTask/Worker。发布仅生成项目内下载，不外投 |
| 固定商品 Pipeline 的商品校验、合规、媒体生成、TTS 和 FFmpeg 合成 | 兼容运行域已具备部分/全部实现，但不属于 ReAct 工具注册表 |
| Product Parser、独立 Compliance、外部 Publisher 与自动投放 | 蓝图能力；未注册前不得在产品文案或 Agent 回复中冒充已执行 |

### 已产品化的最小专业链路

```text
Agent（剧本/角色/道具/分镜）→ 生图/生视频 → media_qa → variant_experiment → publish_video
video → media_qa ───────────────┐
video variants → variant_experiment ─→ publish_video → project_download
```

- 三个专业制作节点通过通用 `canvas_add_node` / `canvas_connect` / `canvas_run_node` 被 Agent 编排，并不是新的顶层 ReAct 工具。
- QA、实验和发布文档都有严格版本化 schema；产物可回放、可审计。剧本拆解与分镜结果属于 Agent 对话产物，不再作为专业制作节点暴露。
- QA 读取真实媒体解码信息；实验只绑定真实候选和用户/系统提供的真实指标；发布必须匹配已通过 QA，连接完成态实验时必须发布胜出候选。
- 这些本地确定性步骤不调用 Provider、费用为 0；上游生图、生视频和 TTS 仍按各 Provider 的真实价格与审批规则执行。
- `publish_video` 只复制不可变项目交付并生成 manifest，不调用任何外部平台 API。

## 目标与边界

系统目标是将单个商品或商品列表转化为可发布的 9:16 营销视频，输出最终视频文件以及脚本、字幕、封面文案、分镜、评分等中间产物，支持后续复用与优化。[cite:5][cite:6][cite:8]

首版系统不追求“完全自由生成”的影视效果，而以“模板化生产 + 生成式增强”为核心原则。行业工作流通常先确定营销目标、准备脚本和品牌素材，再进行 AI 视频生成、预览和微调，这种方式更适合电商批量生产场景。[cite:10][cite:8]

### MVP 范围

- 输入：商品标题、基础卖点、价格、3–10 张商品图、可选品牌信息
- 输出：3 个 15–30 秒视频变体，适配 9:16 平台格式
- 固定模板：开头钩子、痛点/卖点展示、证据段、CTA
- 能力范围：脚本生成、字幕生成、TTS、商品图动效、模板合成、基础审核
- 暂不包含：复杂剧情角色一致性、长视频、多平台自动投放

## 总体架构

目标系统可划分为四层：编排层、验证/预处理层、内容生成层和后处理/投放层。下表是演进方向，不是当前 ReAct 工具注册表。多 Agent 视频系统的常见分层方式也是由编排器调度任务，再由校验、脚本、语音、视频和交付模块分工完成生产流程。[cite:5]

### 分层说明

| 层级 | 目标组件 | 主要职责 |
|---|---|---|
| 编排层 | ReAct Agent、CanvasService、Orchestrator | 操作真实节点图、状态管理、重试补偿与 Pipeline 兼容调度 [cite:5] |
| 验证层 | Product Validator、Asset Validator、Compliance Agent | 校验商品字段、图片/视频素材、敏感词与合规风险 [cite:5][cite:11] |
| 生成层 | Script Agent、Storyboard Agent、Voice Agent、Avatar/Scene Agent、Subtitle Agent | 生成脚本、分镜、配音、画面片段、字幕和封面 [cite:5][cite:6] |
| 后处理层 | Editor Agent、QA Agent、Experiment Agent、Publisher | 合成视频、评分、A/B 变体生成、导出与发布 [cite:5][cite:8][cite:10] |

### 目标逻辑数据流

1. API 接收商品任务并写入任务表。
2. Orchestrator 创建工作流实例和子任务 DAG。
3. Validator 检查输入完整性与素材质量，不通过则回退人工补录。
4. Script Agent 生成多个 hook 和主脚本，Compliance Agent 做文案风控。
5. Storyboard Agent 依据脚本拆分镜头、字幕和时间线。
6. Asset/Voice/Avatar 等媒体 Agent 并行生成可编辑素材。[cite:5]
7. Editor Agent 使用 FFmpeg 或模板引擎合成成片。
8. QA Agent 输出质量评分，Experiment Agent 生成多个变体。
9. Publisher 写入对象存储并通知运营或下游投放系统。

## Agent 设计

### 1. Orchestrator

Orchestrator 负责接收商品任务、生成工作流、控制状态流转和重试策略。编排器不直接执行媒体生成，而是协调各专用 Agent，这是多 Agent 视频生产方案的典型设计。[cite:5]

**输入**
- `job_id`
- `product_id`
- `requested_platform`
- `template_family`
- `priority`

**输出**
- workflow instance
- task graph
- 每个子任务的状态与重试记录

**关键职责**
- 构建 DAG
- 并行调度可独立任务
- 管理超时、取消、重试、补偿
- 统一审计日志与 tracing id

### 2. Product Parser Agent

该 Agent 将商品标题、详情、参数、评论摘要和素材元数据转成统一商品卡。行业实践通常强调先建立标准化商品 brief，再由脚本、后期和视频模块复用，以保证批量视频输出风格一致。[cite:6]

**输出字段建议**
- 商品名、类目、价格、促销信息
- 目标人群
- 痛点列表
- 卖点列表
- 证据点（参数、评论、销量、对比）
- 平台建议风格

### 3. Script Agent

Script Agent 根据商品卡生成多个短视频脚本候选。营销视频工作流通常先定义目标和受众，再生成脚本，并明确开场钩子、卖点表达和 CTA。[cite:10]

**输入**
- 结构化商品卡
- 视频时长
- 平台风格
- 品牌语气

**输出**
- 3 个 hook
- 1–3 个脚本版本
- CTA 文案
- 封面标题建议

**脚本结构建议**
1. 0–3 秒：问题/冲突钩子
2. 3–10 秒：核心卖点与利益点
3. 10–18 秒：证据或使用场景
4. 18–25 秒：价格/优惠/CTA

### 4. Storyboard Agent

Storyboard Agent 将口播脚本拆解成镜头序列、字幕块和媒体需求单。它是连接语言生成和媒体生成的关键层，负责把语义转成时间轴结构。[cite:5]

**输出示例**
- shot 1：近景商品特写，字幕 A，时长 2.5 秒
- shot 2：用户痛点场景，字幕 B，时长 3 秒
- shot 3：参数卡片/对比镜头，字幕 C，时长 4 秒
- shot 4：CTA 结尾卡，时长 2 秒

### 5. Asset Agent

Asset Agent 处理原始图片与素材，包括分辨率检查、抠图、背景替换、轻量动效、补充 B-roll 和格式标准化。多 Agent 视频架构里，输入素材的验证和预处理通常作为独立模块存在，以避免下游视频生成失败。[cite:5]

**可实现能力**
- 图片尺寸和清晰度校验
- 自动抠图与主体检测
- 背景虚化或统一品牌底板
- 生成简单 Ken Burns 动效参数
- 生成字幕安全区参考

### 6. Voice Agent

Voice Agent 根据脚本输出语音文件，控制音色、语速、停顿和情绪。营销视频生成流程通常支持 AI 配音或上传自有旁白，以便统一品牌表达。[cite:10]

**关键参数**
- 音色 id
- 语速
- 情绪标签
- 句间停顿时长
- 发音纠错词典

### 7. Avatar / Scene Agent

该 Agent 可选，用于生成数字人口播片段、图生视频片段或短剧情景片段。电商品牌常用 AI avatar 视频来规模化生产产品演示、购买指南和售后内容。[cite:6]

**两种落地模式**
- MVP：不用数字人，只做素材动效 + TTS
- 高阶版：接入固定品牌主播数字人，输出口播片段

### 8. Editor Agent

Editor Agent 将视频片段、商品图、字幕、配音、BGM、贴纸和 CTA 卡片合成为最终成片。行业通用流程也强调在脚本和素材准备后，通过模板与视觉效果完成视频拼装，再导出适配各平台的格式。[cite:10][cite:8]

**建议输出**
- `final.mp4`
- `cover.jpg`
- `subtitle.srt`
- `timeline.json`

### 9. QA Agent

QA Agent 对输出视频做程序化质检和规则评分。多 Agent 视频工作流会在交付前检查音频存在性、时长、文件完整性和输出格式，以便发现失败任务并触发回退。[cite:5]

当前最小实现是 `media_qa` 画布节点：使用 FFprobe/FFmpeg 测量真实文件的可解码性、时长、尺寸/画幅和音轨，并输出 `media-qa/v1`。字幕越界、首帧质量、文音相似度和黑帧/静音段仍属于后续蓝图，不能从当前分数推断。

**检查项**
- 视频时长是否在目标范围
- 分辨率是否为 1080x1920
- 是否存在音轨
- 字幕是否越界
- 首帧是否可作为封面
- 口播和字幕文本相似度
- 黑帧/静音段检测

### 10. Experiment Agent

Experiment Agent 用于生成多个版本做 A/B 测试，例如更换前 3 秒 hook、CTA、字幕风格或封面标题。营销视频场景通常支持从同一脚本或商品 brief 派生多个变体，以优化点击率和转化率。[cite:8][cite:5]

当前最小实现是 `variant_experiment` 画布节点：它不会生成新媒体，只对至少两个内容不同的真实视频记录变量与指标；只有每个候选都有真实目标指标时才计算 winner。自动派生变体和投放数据回流仍属于后续蓝图。

## 统一数据模型

统一 schema 是整个系统可维护性的核心。如果每个 Agent 各自定义字段，后期会出现 prompt 不兼容、任务难回放和指标无法归因的问题。[cite:5]

### ProductBrief

```json
{
  "product_id": "sku_001",
  "product_name": "SonicBrush Pro",
  "category": "oral-care",
  "price": 199,
  "currency": "CNY",
  "target_audience": ["学生", "上班族"],
  "pain_points": ["刷不干净", "充电麻烦"],
  "selling_points": ["声波清洁", "90天续航", "IPX7防水"],
  "evidence_points": ["高频震动", "便携旅行盒", "用户好评摘要"],
  "promo": {
    "discount_text": "限时立减30元",
    "cta": "点击下方链接立即购买"
  },
  "assets": {
    "images": ["s3://bucket/p1.jpg"],
    "videos": [],
    "logo": "s3://bucket/logo.png"
  },
  "brand": {
    "tone": "clean, trustful, energetic",
    "colors": ["#101010", "#ffffff"]
  },
  "platform": "douyin",
  "duration_sec": 20,
  "style": "ugc"
}
```

### ScriptPackage

```json
{
  "job_id": "job_xxx",
  "hooks": [
    "还在用刷不干净的牙刷吗？",
    "每天两分钟，口气和牙渍真的会差很多",
    "学生党想省事，电动牙刷别乱买"
  ],
  "main_script": [
    {"start": 0.0, "end": 2.8, "text": "还在用刷不干净的牙刷吗？"},
    {"start": 2.8, "end": 7.5, "text": "这支声波电动牙刷，高频震动，牙缝也能更干净。"},
    {"start": 7.5, "end": 13.0, "text": "续航能到90天，出差旅行不用一直带充电器。"},
    {"start": 13.0, "end": 19.5, "text": "现在入手还有优惠，点下方链接直接看。"}
  ],
  "cover_titles": [
    "学生党电动牙刷别瞎买",
    "90天续航真的省事",
    "这支牙刷把清洁和颜值都做到了"
  ]
}
```

### StoryboardTimeline

```json
{
  "job_id": "job_xxx",
  "shots": [
    {
      "shot_id": "s1",
      "start": 0.0,
      "end": 2.8,
      "visual_type": "product_closeup",
      "asset_ref": "p1.jpg",
      "subtitle": "还在用刷不干净的牙刷吗？",
      "motion": "slow_zoom_in"
    },
    {
      "shot_id": "s2",
      "start": 2.8,
      "end": 7.5,
      "visual_type": "usage_demo",
      "asset_ref": "generated_clip_1.mp4",
      "subtitle": "高频震动，牙缝清洁更到位",
      "motion": "cut"
    }
  ]
}
```

## 状态机与工作流设计

建议采用显式状态机，确保任务可恢复、可重放、可审计。多 Agent 视频工作流的一大价值就在于清晰分层和可处理失败路径。[cite:5][cite:11]

### Job 状态

```text
CREATED
-> VALIDATING
-> SCRIPTING
-> STORYBOARDING
-> ASSET_PROCESSING
-> VOICE_SYNTHESIS
-> VIDEO_RENDERING
-> QA_CHECKING
-> EXPERIMENTING
-> READY
-> PUBLISHED
```

失败分支：

```text
ANY_STATE -> FAILED_RETRYABLE
ANY_STATE -> FAILED_MANUAL_REVIEW
```

### DAG 依赖

```text
validate_product
  -> generate_script
    -> compliance_review
      -> generate_storyboard
        -> [process_assets, synthesize_voice, generate_avatar_clips]
          -> compose_video
            -> qa_check
              -> generate_variants
                -> publish
```

## API 设计

建议使用 FastAPI 或 Go Fiber 提供同步 API，耗时任务全部异步化。这样可以把在线请求耗时压缩到创建任务与查询状态两个阶段，媒体生成放在 worker 层执行。

### REST API

#### 创建任务

```http
POST /api/v1/video-jobs
Content-Type: application/json
```

```json
{
  "product_id": "sku_001",
  "platform": "douyin",
  "duration_sec": 20,
  "style": "ugc",
  "variant_count": 3
}
```

返回：

```json
{
  "job_id": "job_20260803_xxx",
  "status": "CREATED"
}
```

#### 查询任务状态

```http
GET /api/v1/video-jobs/{job_id}
```

#### 获取产物

```http
GET /api/v1/video-jobs/{job_id}/artifacts
```

#### 人工修改脚本并重跑

```http
POST /api/v1/video-jobs/{job_id}/rerun
```

## 数据库设计

推荐使用 Postgres 存业务表，Redis 做队列和缓存，对象存储保存媒体产物。

### 核心表

#### `video_jobs`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid | 主键 |
| product_id | text | 商品 id |
| platform | text | douyin / reels / shorts |
| style | text | ugc / avatar / short-drama |
| duration_sec | int | 目标时长 |
| status | text | 当前状态 |
| priority | int | 优先级 |
| created_at | timestamptz | 创建时间 |
| updated_at | timestamptz | 更新时间 |

#### `job_tasks`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid | 主键 |
| job_id | uuid | 关联任务 |
| task_name | text | 子任务名称 |
| agent_name | text | 执行 agent |
| status | text | pending/running/success/failed |
| retry_count | int | 重试次数 |
| input_json | jsonb | 输入快照 |
| output_json | jsonb | 输出快照 |
| started_at | timestamptz | 开始时间 |
| ended_at | timestamptz | 结束时间 |

#### `artifacts`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid | 主键 |
| job_id | uuid | 关联任务 |
| artifact_type | text | script/subtitle/video/cover/audio |
| uri | text | 对象存储地址 |
| version | int | 版本号 |
| metadata | jsonb | 分辨率、时长、语言等 |

#### `quality_scores`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid | 主键 |
| job_id | uuid | 关联任务 |
| version | int | 版本 |
| score_total | numeric | 总分 |
| score_hook | numeric | 前3秒吸引力 |
| score_visual | numeric | 画面质量 |
| score_audio | numeric | 音频质量 |
| score_compliance | numeric | 合规评分 |
| detail_json | jsonb | 明细 |

## 消息队列与并发模型

适合采用“API 层 + 工作流引擎 + 独立 worker 池”的并发模型。多 Agent 视频系统强调可以并行处理素材检查、脚本写作、语音合成、视频渲染和交付，以提升吞吐和故障隔离能力。[cite:5]

### 推荐实现

- 工作流引擎：Temporal、Celery 或 Arq
- 队列主题：`validate`, `script`, `asset`, `voice`, `avatar`, `render`, `qa`, `publish`
- 并发限制：按模型供应商和 GPU 资源分别限流
- 超时策略：媒体生成任务单独设置长超时，文本任务短超时

### 幂等性

- 每个任务使用 `job_id + task_name + version` 作为幂等键
- 重试不覆盖旧产物，统一递增版本号
- 回调接口要求签名与去重

## Prompt / Agent 契约设计

LLM Agent 必须输出严格 JSON，避免自然语言漂移影响下游系统。对于脚本、分镜和审核类 Agent，最好使用固定 schema 校验。

### Script Agent Prompt 模板

```text
你是电商短视频脚本策划 Agent。
目标平台：抖音
视频时长：20 秒
视频风格：UGC 种草
受众：学生 / 上班族
商品信息：{product_brief_json}

请输出 JSON：
{
  "hooks": [3个中文短句],
  "main_script": [{"start": number, "end": number, "text": string}],
  "cta": string,
  "cover_titles": [3个标题]
}

要求：
1. 前3秒必须有钩子
2. 避免绝对化夸张表述
3. 每句口播不超过28字
4. 必须突出痛点、卖点、利益点
```

### Storyboard Agent Prompt 模板

```text
你是短视频分镜 Agent。
输入：脚本 JSON、商品素材清单、平台规格
输出：shots 数组
每个 shot 必须包含：开始时间、结束时间、画面类型、素材引用、字幕、动效建议
所有时间段必须连续且覆盖整个视频。
```

### Compliance Agent Prompt 模板

```text
你是营销内容审核 Agent。
检查脚本中是否存在：绝对化宣传、虚假承诺、敏感医疗功效、违规价格表述。
输出 JSON：
{
  "risk_level": "low|medium|high",
  "issues": [{"type": "...", "text": "...", "suggestion": "..."}],
  "approved_script": "..."
}
```

## 合成渲染方案

MVP 阶段建议采用模板化合成，因为可控、低成本且易于稳定生产。AI 营销视频常见流程是先准备脚本和视觉素材，再通过模板、字幕和转场完成成片导出。[cite:10]

### FFmpeg 合成链路

1. 商品图转视频片段（zoom/pan）
2. 拼接口播音频
3. 对齐字幕时间轴
4. 添加底板、标题贴纸、价格条、CTA 条
5. 混入 BGM
6. 导出 H.264 + AAC，1080x1920

### 目录结构示例

```text
services/
  api/
  orchestrator/
  workers/
    script_worker/
    storyboard_worker/
    asset_worker/
    voice_worker/
    render_worker/
    qa_worker/
  shared/
    schemas/
    prompts/
    ffmpeg/
    storage/
```

## 评分与实验系统

要想真正优化转化，系统必须保留可比较的版本和指标。营销视频工具通常支持用同一商品信息派生多个视频版本，并根据表现迭代内容结构与创意。[cite:8]

### 版本变量

- hook 文案
- CTA 文案
- 音色
- 字幕样式
- 封面标题
- 节奏快慢

### 离线质量分

建议总分由以下部分组成：
- Hook 吸引力
- 文案可读性
- 合规风险
- 音频清晰度
- 画面稳定度
- 字幕布局

### 在线业务指标

- 3 秒完播率
- 5 秒留存率
- 点击率
- 下单转化率
- 不同模板家族的 ROI

## 可观测性与运维

视频生成系统必须具备细粒度可观测性，因为失败点不仅来自模型，还来自素材、队列、存储和第三方回调。视频 Agent 开发实践也强调上线后持续监控、记录失败并把异常纳入后续优化闭环。[cite:11]

### 监控项

- 工作流总耗时
- 每个 Agent 成功率
- 每个供应商模型耗时与错误率
- 队列积压长度
- GPU/CPU 使用率
- 对象存储上传失败率

### 日志与追踪

- 统一 `trace_id`
- 保存 prompt、模型版本、素材版本、配置版本
- 产物版本化，不覆盖历史结果
- 失败任务进入死信队列供人工复盘

## 安全与合规

营销视频系统需要将内容风险控制前置。商品脚本在生成后最好立即进入规则引擎和 LLM 双重审核，避免违规文案进入渲染阶段，减少资源浪费。[cite:11]

### 风控建议

- 违禁类目黑名单
- 敏感词规则库
- 价格和功效类话术模板限制
- 供应商 API 密钥分级管理
- 所有媒体下载与上传走签名 URL

## 参考实现目录

```text
product-video-agent/
├── apps/
│   ├── api/
│   └── dashboard/
├── services/
│   ├── orchestrator/
│   ├── script-agent/
│   ├── storyboard-agent/
│   ├── asset-agent/
│   ├── voice-agent/
│   ├── avatar-agent/
│   ├── render-agent/
│   ├── qa-agent/
│   └── compliance-agent/
├── packages/
│   ├── schemas/
│   ├── prompts/
│   ├── ffmpeg-templates/
│   └── storage-sdk/
├── infra/
│   ├── docker/
│   ├── k8s/
│   └── terraform/
└── docs/
    └── architecture.md
```

## 开发路线图

### 第一阶段：MVP

- 完成 ProductBrief schema
- 打通 API、任务队列、对象存储
- 实现 Script / Storyboard / Voice / Render / QA 最小链路
- 生成 9:16 商品营销视频
- 支持人工修改脚本后重新渲染

### 第二阶段：规模化

- 引入多模板体系
- 增加 A/B 变体自动生成
- 引入数字人口播
- 增加投放数据回流，建立内容效果评分闭环

### 第三阶段：智能化

- 按商品类目自动选模板
- 用历史投放结果训练模板选择器
- 做人群细分脚本生成
- 接入多平台分发与自动发布

## 最终建议

最稳妥的工程路径不是直接追求“全自动短剧带货”，而是先把商品营销视频的标准化生产跑通，再逐步增加数字人、短剧情节和个性化推荐能力。多 Agent 架构之所以适合这类系统，是因为它天然支持任务拆分、并行生成、失败隔离和规模化交付。[cite:5][cite:6][cite:11]

在实现层面，最值得优先投入的是统一 schema、显式状态机、产物版本化和 QA 评分体系。这些基础设施会直接决定系统能否从 Demo 演进到可稳定交付的生产平台。[cite:5][cite:11]
