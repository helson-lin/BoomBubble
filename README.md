# BoomBuble

**通用任务 Agent 与受约束节点编排工作台** — 用一句话描述目标，由 Planner Agent 理解意图、按需追问并生成可执行节点图，在智能画布上实时追踪每一步产物与状态；当前已完整接入 **商品营销短视频（9:16）** 能力域。

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-8-646CFF?logo=vite&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Async-4169E1?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-Arq-DC382D?logo=redis&logoColor=white)

[界面预览](#界面预览) · [核心特性](#核心特性) · [系统架构](#系统架构) · [快速开始](#快速开始) · [API 示例](#api-示例) · [模型与配置](#模型与配置) · [项目结构](#项目结构) · [相关文档](#相关文档)

---

## 界面预览

### 智能画布（Agent 规划 → 节点执行 → 产物预览）

在底部对话栏描述目标，Agent 自动规划节点依赖并在画布上实时更新各阶段状态、分镜图与成片产物，支持点击节点检查详情或局部重跑。

![BoomBuble 智能画布](docs/screenshots/dashboard-canvas.png)

### 项目管理与资产库

| 项目总览 | 资产库 |
| :---: | :---: |
| ![BoomBuble 项目总览](docs/screenshots/dashboard-projects.png) | ![BoomBuble 资产库](docs/screenshots/dashboard-assets.png) |
| 统一管理所有视频任务与通用规划任务，实时查看状态、平台、时长与封面 | 集中浏览上传的商品实拍参考图、分镜生图与成片产物，支持筛选与预览 |

---

## 核心特性

- **自然语言入口与受约束规划**：从一句话目标出发，Planner Agent 自动识别意图、在信息不足时追问 1–3 个关键问题，并输出受 Schema 校验的 `WorkflowPlan` 节点图。
- **可观测画布与局部重跑**：每个节点的状态、日志与中间产物（脚本、合规结果、分镜、生图、音频、成片）全程可见，支持从指定阶段 `rerun` 或单独重绘媒体节点。
- **商品实拍一致性优先**：支持多角度真机图上传与 `IMAGE_FIDELITY_MODE=hybrid` 策略（特写镜头原图锁定，场景镜头多参考生图），避免 AI 生成偏移商品外观。
- **国内云链路默认可用**：内置火山方舟（豆包 LLM / Seedream 生图 / Seedance 图生视频）与可选腾讯云精品 TTS，支持 Seedance 原生有声成片与外部 TTS 混流自动互斥。
- **异步编排与灵活存储**：基于 FastAPI + PostgreSQL (Alembic) + Redis (Arq) 构建异步状态机，默认本地文件存储（无需 MinIO 即可启动），亦支持 S3 兼容存储。

---

## 系统架构

```mermaid
flowchart LR
    U["用户一句话目标 / 实拍素材"] --> P["Planner Agent\n意图理解 · 追问 · WorkflowPlan"]
    P --> O["Orchestrator & Arq Worker\n动态 DAG 调度 / 状态机"]
    O --> S1["LLM 能力\n脚本 · 合规 · 分镜"]
    S1 --> S2["视觉生成\nSeedream 生图 / 原图锁定"]
    S1 --> S3["可选口播\n腾讯云 TTS / 原生有声"]
    S2 --> S4["视频合成\nSeedance i2v + FFmpeg"]
    S3 --> S4
    S4 --> D["智能画布 & 资产库\n产物预览 · 局部重跑"]
```

### 当前能力进度

| 模块 | 状态 | 说明 |
| --- | :---: | --- |
| 统一 Schema 与数据库迁移 | ✅ | `ProductBrief` / `Script` / `Storyboard` / `WorkflowPlan`、PostgreSQL + Alembic |
| 通用 Planner Agent 与动态编排 | ✅ | 意图理解、关键追问、受约束 `WorkflowPlan`、固定 DAG 兼容回退 |
| FastAPI 与 Arq Worker | ✅ | `POST/GET video-jobs`、`agent-messages`、`artifacts`、`rerun`、自由节点运行 |
| LLM 脚本 / 合规 / 分镜 | ✅ | 支持火山方舟与任意 OpenAI-compatible 接口，口播字数与目标时长对齐 |
| 视觉生成与视频合成 | ✅ | 火山方舟 Seedream 生图（含原图锁定）+ Seedance 图生视频 |
| 外部口播 TTS（可选） | ✅ | 默认关闭（使用 Seedance 原生音频）；开启后接入腾讯云精品音色 |
| Web Dashboard 智能画布 | ✅ | React 19 + Tailwind CSS + shadcn/ui，支持画布缩放拖拽、对话规划与资产预览 |
| 完整 FFmpeg 混流成片 / QA / 多变体 | 🚧 | 基础拼接已接入；完整 QA 质检与多变体仍在持续完善中 |

---

## 快速开始

### 环境要求

- **Python** `>= 3.12`
- **Node.js** `>= 20`（用于前端 Dashboard）
- **Docker & Docker Compose**（用于 PostgreSQL 与 Redis）

### 1. 启动依赖服务

```bash
docker compose -f infra/docker/docker-compose.yml up -d postgres redis
```

> 默认映射宿主机 **PostgreSQL `15432`**、**Redis `16379`**，避免与本机已有的 `5432` / `6379` 端口冲突。

### 2. 配置 Python 环境

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

按需编辑 `.env`，填入火山方舟等 API Key（默认使用 `STORAGE_BACKEND=local`，无需启动 MinIO）。

### 3. 执行数据库迁移

```bash
alembic upgrade head
```

### 4. 启动后端 API 与 Worker

```bash
# 终端 1：启动 FastAPI 服务 (http://localhost:8000)
uvicorn boombuble.api.main:app --reload --host 0.0.0.0 --port 8000

# 终端 2：启动 Arq 异步 Worker
arq boombuble.worker.WorkerSettings
```

### 5. 启动前端 Dashboard

```bash
cd apps/dashboard
npm install
npm run dev
```

浏览器打开 **[http://localhost:5180](http://localhost:5180)**（Vite 自动将 `/api` 与 `/healthz` 代理至 `http://127.0.0.1:8000`）：

1. 点击 **新建项目**，在底部对话框输入任务目标（可按需上传商品实拍参考图）。
2. 若信息不足，继续回答 Agent 的关键追问。
3. 在智能画布实时查看规划节点、执行进度与产物预览，支持一键 **重跑**。

---

## API 示例

在线交互文档（Swagger UI）：`http://localhost:8000/docs`

### 核心接口一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/healthz` | 服务健康检查与版本信息 |
| `POST` | `/api/v1/video-jobs` | 创建任务（支持纯 `agent_message` 或携带 `product`） |
| `GET` | `/api/v1/video-jobs` | 获取项目列表 |
| `GET` | `/api/v1/video-jobs/{job_id}` | 查询任务状态、计划与各节点执行详情 |
| `POST` | `/api/v1/video-jobs/{job_id}/agent-messages` | 多轮对话补充信息，触发新一版规划 |
| `GET` | `/api/v1/video-jobs/{job_id}/artifacts` | 获取任务产物列表 |
| `POST` | `/api/v1/video-jobs/{job_id}/rerun` | 从指定阶段重跑或修改 Prompt 重生成 |
| `POST` | `/api/v1/uploads/images` | 上传商品参考图 |
| `GET` | `/api/v1/assets` | 获取资产库列表 |

### 创建任务示例

```bash
curl -s -X POST http://localhost:8000/api/v1/video-jobs \
  -H 'Content-Type: application/json' \
  -d '{
    "product": {
      "product_id": "sku_001",
      "product_name": "SonicBrush Pro",
      "price": 199,
      "selling_points": ["声波清洁", "90天续航", "IPX7防水"],
      "pain_points": ["刷不干净", "充电麻烦"],
      "assets": {
        "images": [
          "file:///tmp/p1.jpg",
          "file:///tmp/p2.jpg",
          "file:///tmp/p3.jpg"
        ]
      }
    },
    "platform": "douyin",
    "duration_sec": 20,
    "variant_count": 3,
    "agent_message": "做一条 20 秒抖音视频，前三秒突出出差时忘记带充电器的痛点，语气轻量可信"
  }'
```

### 多轮追问补充示例

`product` 字段可省略；通用任务只需提交 `agent_message`，当 Agent 返回追问时可继续调用：

```bash
curl -s -X POST http://localhost:8000/api/v1/video-jobs/{job_id}/agent-messages \
  -H 'Content-Type: application/json' \
  -d '{"message": "输出给产品和研发各一版"}'
```

---

## 模型与配置

完整配置项请参考 [`.env.example`](.env.example)。**修改 `.env` 后需重启 Arq Worker 生效。**

| 能力 | 默认 Provider | 关键环境变量 | 对应节点 |
| --- | --- | --- | --- |
| LLM | `volcengine`（兼容 `openai_compatible`） | `LLM_PROVIDER`、`VOLC_LLM_API_KEY`、`VOLC_LLM_MODEL` | `planner`、`generate_script`、`compliance_review`、`generate_storyboard` |
| 生图 | `volcengine`（Seedream） | `VOLC_ARK_API_KEY`、`VOLC_IMAGE_MODEL`、`IMAGE_FIDELITY_MODE` | `process_assets` |
| 图生视频 | `volcengine`（Seedance） | `VOLC_VIDEO_MODEL`、`VOLC_VIDEO_DURATION_SEC`、`VOLC_MAX_VIDEO_CLIPS` | `compose_video` |
| 口播 TTS | `tencent`（默认关闭 `TTS_ENABLED=false`） | `TTS_ENABLED`、`TENCENT_SECRET_ID`、`TENCENT_SECRET_KEY`、`TENCENT_TTS_VOICE_TYPE` | `synthesize_voice` |
| 对象存储 | `local`（支持 `s3`） | `STORAGE_BACKEND`、`STORAGE_LOCAL_ROOT` / `S3_*` | 全局产物读写 |

### 火山方舟生图 / 视频示例

```bash
# 默认复用 VOLC_LLM_API_KEY，也可单独配置
VOLC_ARK_API_KEY=
VOLC_ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
IMAGE_PROVIDER=volcengine
VIDEO_PROVIDER=volcengine
VOLC_IMAGE_MODEL=doubao-seedream-5-0-lite-260128
VOLC_VIDEO_MODEL=doubao-seedance-2-0-mini-260615
IMAGE_FIDELITY_MODE=hybrid        # hybrid（推荐）| strict | creative
VOLC_MAX_IMAGES=3
VOLC_MAX_VIDEO_CLIPS=3
```

> 视频模型需在 [火山方舟控制台](https://console.volcengine.com/ark) 开通 Seedance。未开通时执行器会保留可恢复的失败状态与降级提示。

### 腾讯云 TTS 示例（可选）

```bash
TTS_ENABLED=true
TTS_PROVIDER=tencent
TENCENT_SECRET_ID=AKIDxxxx
TENCENT_SECRET_KEY=xxxx
TENCENT_TTS_VOICE_TYPE=101001     # 精品音色 ID（如 101001 智瑜）
TENCENT_TTS_CODEC=wav
TENCENT_TTS_SPEED=0               # -2 ~ 2
```

---

## 项目结构

```text
BoomBubble/
├── boombuble/                # Python 后端核心包
│   ├── api/                  # FastAPI 路由（jobs / uploads / media / templates）
│   ├── orchestrator/         # 动态计划推进与状态机（含固定 DAG 兼容）
│   ├── agents/               # Planner Agent 与各能力执行 Agent
│   ├── llm/                  # LLM 适配层（火山方舟 / OpenAI-compatible）
│   ├── media/                # Seedream 生图、Seedance 图生视频与 FFmpeg 合成
│   ├── tts/                  # 腾讯云等 TTS 适配器
│   ├── schemas/              # Pydantic 数据契约
│   ├── db/                   # SQLAlchemy 异步模型
│   ├── storage/              # 本地 / S3 存储适配
│   └── worker.py             # Arq 异步任务入口
├── apps/
│   └── dashboard/            # React 19 + Vite + shadcn/ui 智能画布工作台
├── alembic/                  # PostgreSQL 数据库迁移脚本
├── infra/docker/             # Docker Compose（Postgres / Redis）
├── docs/                     # 架构设计、技术选型与界面截图
└── tests/                    # Pytest 单元测试
```

---

## 开发与测试

```bash
# 运行后端测试
pytest -q

# 后端代码检查
ruff check .

# 前端构建与代码检查
cd apps/dashboard
npm run lint
npm run build
```

---

## 相关文档

- 产品定义与边界：[`PRODUCT.md`](PRODUCT.md)
- 视觉与交互规范：[`DESIGN.md`](DESIGN.md)
- 通用 Agent 与智能画布设计：[`docs/agent-planner.md`](docs/agent-planner.md)
- 商品营销视频系统设计：[`docs/product-video-agent-design.md`](docs/product-video-agent-design.md)
- MVP 技术选型：[`docs/mvp-tech-stack.md`](docs/mvp-tech-stack.md)
