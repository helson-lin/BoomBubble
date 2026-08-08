# 通用图片与视频制作平台技术选型

> 平台定位以 `PRODUCT.md` 为准：BoomBuble 是通用视频与图片制作平台。
> 技术实现优先跑通“用户目标与素材 → Agent 分析与能力调用 → 图片/视频产物 → 持续修改”的最小闭环。商品视频是已有领域实现，不是平台边界；Planner 只在复杂任务中按需启用。

本文只做选型与边界，不展开完整实现细节。后续实现以本文冻结的栈为准；若需替换，应先更新本文再改代码。

---

## 1. MVP 成功标准（选型约束）

| 维度 | 目标 |
|---|---|
| 输入 | 一句话自然语言目标；领域所需信息由 Agent 按需追问 |
| 输出 | 一项或多项图片、短视频、音频、文本及可继续编辑的中间产物 |
| 结构 | 简单任务直接调用能力；复杂任务才生成可观测节点计划 |
| 能力 | 素材分析、提示词、参考图、生图、生视频、TTS、基础合成与质检 |
| 明确不做 | 完整传统 NLE 时间线、多人实时协作、自动发布、未接入能力的虚假执行 |
| 工程原则 | 统一 schema、显式状态机、产物版本化、可重跑 |

**选型原则**

1. **目标优先**：先跑通通用图片与视频创作闭环，不强迫简单请求进入固定流程。
2. **单语言优先**：全链路 Python，降低 Agent / 媒体 / API 协作成本。
3. **接口可替换**：LLM、TTS、对象存储均通过 adapter 抽象，供应商可换。
4. **本地可跑通**：开发环境用 Docker Compose（Postgres + Redis + MinIO），不依赖云 GPU。
5. **为二期留口子**：状态机与任务表设计兼容后续 Temporal / 数字人 / A-B 回流。

---

## 2. 总览决策

| 层级 | 选型（MVP） | 备选（二期） | 理由（一句话） |
|---|---|---|---|
| 语言运行时 | Python 3.12+ | — | LLM/媒体/科学计算生态最完整 |
| API | FastAPI + Uvicorn | Go Fiber | 与设计文档一致，异步友好、OpenAPI 开箱 |
| 数据校验 / Schema | Pydantic v2 | — | Agent JSON 契约与 API 共用模型 |
| 业务库 | PostgreSQL 16 | — | JSONB + 事务 + 任务审计 |
| ORM | SQLAlchemy 2.x (async) + Alembic | — | 成熟迁移与类型友好 |
| 缓存 / 队列 | Redis 7 | — | 队列、限流、幂等键、会话缓存一体 |
| 任务编排 | **自研轻量 Orchestrator + Arq** | Temporal / Celery | Planner 输出受约束 WorkflowPlan；Arq 与 FastAPI async 同栈 |
| 对象存储 | MinIO（本地）/ S3 API | 云 OSS | 路径统一 `s3://`，上云零改业务 |
| LLM | **火山方舟 / 豆包（默认）** | OpenAI-compatible 热切 | 国内默认；OpenAI 兼容协议统一接入 |
| TTS | **腾讯云精品音色（默认）** | 火山 / 阿里云 / edge 降级 | 精品音色套餐，TextToVoice 稳定 |
| 图像处理 | Pillow + OpenCV（可选） | rembg 抠图 | 尺寸校验、底板、安全区足够 |
| 视频合成 | **FFmpeg CLI**（主）+ 薄封装 | MoviePy / Remotion | 可控、稳定、9:16 模板成熟 |
| 字幕 | ASS/SRT 生成 + FFmpeg 烧录 | — | 与时间轴对齐简单 |
| 配置 | pydantic-settings + `.env` | — | 密钥与供应商切换清晰 |
| 可观测 | structlog + 统一 `trace_id` | OpenTelemetry | MVP 先结构化日志与任务耗时 |
| 容器 | Docker Compose | k8s | 一键起依赖，不绑集群 |
| Dashboard | 暂缓 / 可选 Streamlit | Next.js | MVP 先 API + CLI 验收 |

**冻结结论**：MVP 采用 **Python + FastAPI + Postgres + Redis + Arq + MinIO + FFmpeg + 火山引擎 TTS + 火山方舟 LLM（国内云默认）**。

---

## 3. 分项论证

### 3.1 API 与服务形态

| 候选 | 优点 | 缺点 | MVP 结论 |
|---|---|---|---|
| **FastAPI** | 异步、Pydantic 原生、文档自动生成 | 长任务需外置 worker | **采用** |
| Go Fiber | 性能高、部署轻 | LLM/媒体库弱，双语言成本高 | 暂不采用 |
| Django | 管理后台成熟 | 过重，异步媒体链路别扭 | 不采用 |

**API 形态（与设计文档对齐）**

- `POST /api/v1/video-jobs` 创建任务（立即返回 `job_id`）
- `GET /api/v1/video-jobs/{job_id}` 查状态
- `GET /api/v1/video-jobs/{job_id}/artifacts` 取产物
- `POST /api/v1/video-jobs/{job_id}/rerun` 人工改脚本后重跑

所有媒体生成**禁止**在请求线程内同步完成。

### 3.2 工作流 / 队列

设计文档候选：Temporal、Celery、Arq。当前采用 Arq，并在其上增加 Planner Agent 与动态依赖调度。

| 候选 | 适合场景 | MVP 适配度 |
|---|---|---|
| Temporal | 复杂长流程、补偿、跨语言 | 运维与心智成本高，**二期再上** |
| Celery | 成熟生态、Beat 定时 | 与 async FastAPI 摩擦大，偏重 |
| **Arq** | Redis + async worker | **最佳平衡**：轻、与 FastAPI 同栈 |
| 仅 BackgroundTasks | 极简 Demo | 无重试/持久化，不达标 |

**MVP 编排策略**

- **通用创作 Agent**：持续理解目标、追问、调用能力、检查结果和迭代交付；不是单独的节点编排器。
- **可选 Planner**：仅在多步骤任务需要依赖、进度和可观测性时输出 `WorkflowPlan`；只允许选择已注册能力或标记为概念步骤。
- **Orchestrator**（进程内状态机）：校验并持久化计划，按依赖动态推进任务；固定 DAG 只作为 legacy fallback。
- **Arq workers**：执行具体能力 Agent（`script` / `storyboard` / `voice` / `asset` / `render` / `qa`）。
- 可并行步骤：由计划决定；默认计划会让 `process_assets` 与 `synthesize_voice` 在 storyboard 完成后 fan-out。
- 幂等键：`job_id + task_name + version`（与设计文档一致）。

商品视频领域执行器当前使用的状态机（不是通用 Agent 的固定对话流程）：

```text
CREATED → PLANNING → VALIDATING → SCRIPTING → STORYBOARDING
  → ASSET_PROCESSING / VOICE_SYNTHESIS（并行）
  → VIDEO_RENDERING → QA_CHECKING → EXPERIMENTING → READY
```

失败：`FAILED_RETRYABLE` / `FAILED_MANUAL_REVIEW`。

### 3.3 数据层

| 组件 | 选型 | 说明 |
|---|---|---|
| 业务库 | PostgreSQL 16 | `video_jobs` / `job_tasks` / `artifacts` / `quality_scores` |
| ORM | SQLAlchemy 2 async + asyncpg | 异步 IO 与 API 一致 |
| 迁移 | Alembic | schema 演进 |
| 缓存/队列 | Redis 7 | Arq broker + 限流 + 可选进度缓存 |
| 对象存储 | MinIO（S3 API） | 本地开发；生产切 OSS/S3 只改 endpoint |

**本地开发可降级**：对象存储可用 `file://` 本地目录适配器，CI 不必起 MinIO。

### 3.4 LLM（Script / Storyboard / Compliance）

**决策**：LLM **默认使用火山引擎（火山方舟 / 豆包）**，与 TTS 同属国内云栈。

| 候选 | 说明 | MVP |
|---|---|---|
| **火山方舟 Chat API（OpenAI 兼容）** | `ark.cn-beijing.volces.com`，接入点 `ep-xxx` | **默认生产** |
| 通用 OpenAI-compatible | 可切其他兼容网关 | `LLM_PROVIDER=openai_compatible` |
| 直连多家原生 SDK | 实现分叉多 | 不采用 |
| 本地开源模型 | 质量/运维不确定 | 可选实验，不作为默认 |

**为何默认火山方舟**

1. 与 TTS 同供应商，密钥与计费路径统一，运维更简单。  
2. 中文营销文案（脚本/分镜/合规）场景成熟。  
3. 提供 **OpenAI Chat Completions 兼容接口**，业务侧只需一套 `LLMClient`。

**实现约定**

- 代码：`boombuble.llm.get_llm_client()`，默认 `LLM_PROVIDER=volcengine`。  
- 协议：`POST {base_url}/chat/completions`，Bearer Token。  
- Agent 输出强制 JSON：`response_format=json_object` + Pydantic 校验。  
- 失败重试：解析失败最多 N 次，带 schema 纠错 prompt。  
- Prompt 与模型版本写入 `job_tasks.output_json`，保证可回放。

推荐环境变量：

```bash
LLM_PROVIDER=volcengine
VOLC_LLM_API_KEY=***                    # 方舟 API Key
VOLC_LLM_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
VOLC_LLM_MODEL=ep-xxxxxxxx             # 控制台「推理接入点」ID
```

切换其他兼容网关时：

```bash
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=***
LLM_MODEL=gpt-4.1-mini
```

### 3.5 TTS（Voice Agent）

**决策（用户确认）**：TTS **默认使用国内云**，不以 edge-tts 作为生产默认。

| 候选 | 中文质量 | 成本 | 接入成本 | MVP |
|---|---|---|---|---|
| **火山引擎语音合成（Volcengine TTS）** | 高，偏短视频/口播 | 按量 | 中 | **默认生产** |
| 阿里云智能语音 NLS TTS | 高 | 按量 | 中 | 二供应商 / 热备 |
| 讯飞开放平台 TTS | 高，中文强 | 按量 | 中 | 可选扩展 |
| edge-tts | 可用 | 免费 | 极低 | **本地/无密钥降级**，非默认 |
| Azure / OpenAI TTS | 中高 | 按量 | 中 | 不作为国内默认 |

**为何默认火山引擎**

1. 中文短视频、营销口播场景音色与情绪控制较成熟，与目标平台（抖音系）语境接近。  
2. 开放 HTTP/SDK，便于在 Voice Agent 中做异步调用与重试。  
3. 与「国内云默认」一致：延迟、合规与结算路径更适合国内生产。

**Provider 抽象（必须）**

```text
VoiceProvider.synthesize(
  text, voice_id, speed, emotion=None, format="mp3"
) -> AudioArtifact  # path/uri + duration_ms + provider_meta
```

- 配置项：`TTS_PROVIDER=volcengine|aliyun|edge`（默认 `volcengine`）。  
- 密钥：`VOLC_TTS_APP_ID` / `VOLC_TTS_ACCESS_TOKEN`（或官方推荐的 AK/SK 形态，以实现时 SDK 为准）。  
- 阿里云热备：`ALIYUN_TTS_*` 同构配置，实现同一接口。  
- 失败策略：主供应商可重试 N 次 → 可选切换热备 → 任务 `FAILED_RETRYABLE`。  
- **禁止**在无显式配置时静默落到 edge-tts 生产路径；仅 `TTS_PROVIDER=edge` 或 `TTS_ALLOW_EDGE_FALLBACK=true` 时启用。

**MVP 音色策略**

- 固化 1–2 个中文营销音色（如「活力女声 / 沉稳男声」映射到供应商 `voice_type`）。  
- 三变体仍以 **换 hook / 封面标题** 为主；音色切换为可选参数，不强制。  
- 语速、句间停顿写入 `job_tasks` 快照，保证可回放。  
- 输出统一转码为合成链路所需格式（建议 wav/mp3，采样率与 FFmpeg 模板对齐）。

### 3.6 资产与渲染

| 能力 | 选型 | 说明 |
|---|---|---|
| 图校验 / 缩放 | Pillow | 分辨率、格式、安全区 |
| Ken Burns | FFmpeg `zoompan` / `scale+crop` | 商品图 → 短视频片段 |
| 字幕 | 生成 SRT/ASS + `subtitles` filter | 与 storyboard 时间轴对齐 |
| 合成 | FFmpeg filter_complex | 片段拼接、BGM、价格条/CTA 条（PNG 叠层或 drawtext） |
| 导出 | H.264 + AAC，1080×1920，yuv420p | 抖音/短视频通用 |
| 封面 | 取首帧或指定帧 `ffmpeg -ss` | `cover.jpg` |

**为什么不用 MoviePy 做主路径**：依赖重、封装不透明、生产排障难；用 FFmpeg 命令模板 + Python 参数拼装更稳。MoviePy 仅可作实验，不进主链路。

**为什么 MVP 不做 Remotion/网页渲染**：Node 链路增加栈复杂度；模板以「图 + 字幕 + TTS」足够验证业务。

### 3.7 QA Agent（程序化）

MVP 不做主观创意打分模型，只做**可机器判定**项：

- 时长 ∈ [15, 30] 秒（目标 ± 容差可配）
- 分辨率 1080×1920
- 存在音轨且非全静音
- 文件可被 ffprobe 解析
- 字幕文件存在且 cue 与脚本覆盖率达标
- 无超长黑帧（简单场景检测可选）

工具：`ffprobe` + 轻量 Python 规则。评分写入 `quality_scores`。

### 3.8 变体（Experiment，MVP 裁剪）

设计目标 3 个变体。MVP 策略：

| 变体 | 差异 |
|---|---|
| v1 | hook A + 主脚本 |
| v2 | hook B + 主脚本（或节奏略快） |
| v3 | hook C + 不同封面标题 / 字幕样式 |

**不做**：自动投放回流、在线 CTR 学习。仅生成离线变体 + 质量分。

### 3.9 前端 / 运营台

- **MVP：不做正式 Dashboard**。验收用 REST + 本地产物目录 / 预签名 URL。
- 可选：极简 Streamlit 上传参考素材并展示 `job` 状态（非必须）。
- 二期：`apps/dashboard`（Next.js）对接 artifacts。

### 3.10 部署与本地环境

```text
docker compose up   # postgres, redis, minio
uvicorn apps.api    # API
arq workers         # Agent workers
ffmpeg / ffprobe    # 宿主机或 render worker 镜像内
```

| 组件 | 本地 | 生产方向 |
|---|---|---|
| API + Worker | 本机进程 | 同镜像多副本 |
| Postgres / Redis / MinIO | Compose | 托管 RDS / Redis / OSS |
| FFmpeg | brew / 镜像 | render worker 专用镜像 |

---

## 4. 仓库结构（对齐设计文档，MVP 裁剪）

```text
BoomBuble/
├── apps/
│   └── api/                 # FastAPI 入口
├── services/
│   ├── orchestrator/        # 状态机 + 动态计划推进
│   ├── planner_agent.py     # WorkflowPlan 规划 Agent
│   ├── script_agent/
│   ├── storyboard_agent/
│   ├── asset_agent/
│   ├── voice_agent/
│   ├── render_agent/
│   ├── qa_agent/
│   └── compliance_agent/    # 规则 + LLM 轻量审核
├── packages/
│   ├── schemas/             # Pydantic：ProductBrief / ScriptPackage / ...
│   ├── prompts/
│   ├── ffmpeg_templates/
│   └── storage/             # S3/MinIO/local adapter
├── infra/
│   └── docker/
│       └── docker-compose.yml
├── docs/
│   ├── product-video-agent-design.md
│   └── mvp-tech-stack.md    # 本文
└── tests/
```

MVP **暂不实现**：`avatar-agent`、正式 `dashboard`、k8s/terraform。

---

## 5. 商品视频能力域的最小 Agent / 能力集合

> 本表记录当前商品视频执行器的实现拆分，不是通用平台要求所有任务经过的固定 Agent 列表。

| Agent | 是否必须 | 实现要点 |
|---|---|---|
| Orchestrator | 是 | 状态机、调度、重试、version |
| 通用创作 Agent | 是 | 理解目标、选择能力、检查结果并持续迭代 |
| Planner | 条件启用 | 复杂任务 → 受约束 `WorkflowPlan`；简单任务不调用 |
| Product Validator | 是 | 字段完整、图片可读、数量 3–10 |
| Script Agent | 是 | LLM → `ScriptPackage` JSON |
| Compliance Agent | 是（轻量） | 敏感词规则 + LLM risk_level |
| Storyboard Agent | 是 | LLM → `StoryboardTimeline` |
| Asset Agent | 是 | 标准化图片 + Ken Burns 参数/片段 |
| Voice Agent | 是 | 火山引擎 TTS（默认）→ wav/mp3；Provider 可切阿里云 / edge |
| Editor/Render Agent | 是 | FFmpeg 合成 final.mp4 + srt + cover |
| QA Agent | 是 | ffprobe 规则评分 |
| Avatar Agent | 否 | 二期 |
| Publisher | 否（仅写存储） | 上传 MinIO 即视为 READY |
| Experiment Agent | 裁剪 | 3 hook 变体循环渲染，不独立服务化 |

---

## 6. 关键依赖清单（Python）

```text
# API / 核心
fastapi
uvicorn[standard]
pydantic>=2
pydantic-settings
sqlalchemy[asyncio]>=2
asyncpg
alembic
redis
arq
httpx
structlog
python-multipart

# 媒体
Pillow
# FFmpeg 系统依赖，非 pip
httpx                 # 调用火山/阿里云 TTS HTTP API
# 可选：官方 SDK（按实现选型其一）
# volcengine-python-sdk 或厂商推荐 TTS SDK
# edge-tts              # 仅 TTS_PROVIDER=edge 时需要

# 存储
boto3   # S3/MinIO

# 测试
pytest
pytest-asyncio
ruff
```

系统依赖：`ffmpeg`、`ffprobe`、Docker（可选）。

---

## 7. 非功能指标（MVP 可接受）

| 指标 | 目标 |
|---|---|
| 单任务端到端 | 3–8 分钟（视 LLM/TTS/图数量，无 GPU） |
| 并发 | 单机 2–4 job（render 限流 1–2） |
| 可用性 | 进程重启后 job 可从 DB 恢复推进 |
| 成本 | LLM 按量；TTS 国内云按量（字数/调用）；存储本地可忽略 |
| 可观测 | 每 job 有 trace_id；每 task 有耗时与错误 |

---

## 8. 风险与对策

| 风险 | 对策 |
|---|---|
| LLM JSON 不稳定 | 严格 schema + 重试 + 温度偏低 |
| 国内 TTS 配额/限流/鉴权失败 | Provider 抽象 + 重试 + 可选阿里云热备；密钥与 QPS 限流 |
| FFmpeg 参数难调 | 模板固化 1 套 filter，参数表驱动 |
| 中文字幕溢出 | 限制每句 ≤28 字（脚本约束）+ ASS 换行 |
| 渲染占满 CPU | Arq 对 `render` 队列单独 concurrency |
| 密钥泄露 | `.env` + 不入库；预签名 URL 读产物 |

---

## 9. 明确延后（防范围膨胀）

- Temporal / 复杂补偿事务
- 数字人口播、图生视频模型
- 自动投放与 CTR 闭环
- 多模板智能选择
- 完整运营 Dashboard
- k8s / Terraform
- GPU 推理服务

---

## 10. 建议落地顺序（选型之后的实现序）

1. **骨架**：Compose + schemas + DB 迁移 + API 空壳状态机  
2. **Script + Compliance**：假数据商品卡 → 校验 JSON  
3. **Storyboard + Voice**：时间轴 + 火山引擎 TTS（`TTS_PROVIDER=volcengine`）
4. **Asset + Render**：FFmpeg 打通首条 9:16 成片  
5. **QA + 三变体 + 产物 API**  
6. **人工改脚本 rerun**  
7. 补测试、示例商品、README

---

## 11. 决策记录（ADR 摘要）

| ID | 决策 | 状态 |
|---|---|---|
| ADR-001 | 语言与 API：Python 3.12 + FastAPI | Accepted |
| ADR-002 | 编排：轻量状态机 + Arq，不用 Temporal（MVP） | Accepted |
| ADR-003 | 存储：Postgres + Redis + S3 兼容（MinIO） | Accepted |
| ADR-004 | 合成：FFmpeg 模板主路径 | Accepted |
| ADR-005 | TTS：国内云默认（火山引擎），Provider 可插拔；edge-tts 仅降级 | Accepted |
| ADR-006 | LLM：火山方舟默认（OpenAI 兼容协议），Provider 可切 openai_compatible | Accepted |
| ADR-007 | Dashboard 不进 MVP 关键路径 | Accepted |

---

## 12. 与设计文档的映射

| 设计文档要求 | MVP 落地方式 |
|---|---|
| Agent 行动 + 可选计划 | Agent 可直接调用能力；复杂任务由 Planner 输出 WorkflowPlan，worker 按校验后的依赖执行 |
| 统一 ProductBrief 等 | `packages/schemas` Pydantic |
| 状态机 + 动态 DAG | orchestrator + job_tasks 表；固定 DAG 仅作为 legacy fallback |
| FastAPI 或 Fiber | FastAPI |
| Temporal/Celery/Arq | Arq + 自研编排 |
| FFmpeg 合成 | render_agent + ffmpeg_templates |
| 3 变体 | 多 hook 循环渲染 |
| 对象存储 | MinIO / local adapter |

---

**下一步**：若确认本文选型，按第 10 节第 1 步搭建仓库骨架（Compose、schemas、API、空状态机），再串 Script→Render 垂直切片。
