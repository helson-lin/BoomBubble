# BoomBuble

**通用 AI 视频与图片创作工作台** — 以用户可控的自由画布为核心创作界面，可在空项目中直接添加、配置、连接、运行与重跑图片、视频、文本、TTS 与时间线节点；内置按需启用的 ReAct 创作 Agent，可分析目标、调用画布能力并持续迭代。

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-8-646CFF?logo=vite&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Async-4169E1?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-Arq-DC382D?logo=redis&logoColor=white)

[界面预览](#界面预览) · [核心特性](#核心特性) · [系统架构](#系统架构) · [单机 Docker 部署](#单机-docker-部署推荐上线方式) · [本地开发](#本地开发快速开始) · [API 示例](#api-示例) · [模型与配置](#模型与配置) · [项目结构](#项目结构) · [相关文档](#相关文档)

---

## 界面预览

### 自由创作画布与 ReAct Agent

在空白或已有画布中自由编排图片、视频、文本与配音节点，支持有类型端口连接、实时预览与局部重跑；右侧可按需唤起 ReAct 创作 Agent 协同改画布、跑节点与整理产物。

![BoomBuble 创作画布](docs/screenshots/dashboard-canvas.png)

### 项目管理与资产库

| 项目工作区 | 资产库 |
| :---: | :---: |
| ![BoomBuble 项目工作区](docs/screenshots/dashboard-projects.png) | ![BoomBuble 资产库](docs/screenshots/dashboard-assets.png) |
| 统一管理所有创作项目，实时查看状态、平台、参考图与最近更新时间 | 集中浏览上传的商品实拍参考图、AI 分镜生图与视频产物，支持多选与全屏预览 |

### 登录工作台与管理控制台

| 登录页（支持 Cloudflare Turnstile） | 管理控制台（模型渠道 / 用户 / 权限） |
| :---: | :---: |
| ![BoomBuble 登录页](docs/screenshots/dashboard-login.png) | ![BoomBuble 管理控制台](docs/screenshots/admin-providers.png) |
| 基于安全 Cookie 会话登录，可选开启 Cloudflare Turnstile 人机校验 | 独立 Admin 控制台，统一管理 LLM / 生图 / 生视频 / TTS 渠道、用户角色与项目成员 |

---

## 核心特性

- **用户可控的自由画布（主入口）**：空项目即可直接添加、配置、连接、运行与重跑 `image_asset`、`gen_image`、`gen_video`、`text`、`tts`、`timeline` 等节点，支持版本历史、自动保存、任务租约与取消恢复，无需先与 Agent 对话。
- **按需启用的 ReAct 创作 Agent**：支持多轮 SSE 流式交互（`agent-stream`）、可视化调用轨迹、画布能力操作以及用户自定义 Creative Skills 绑定。
- **时间线编辑器与 FFmpeg 成片管线**：内置画布时间线，支持多段裁剪、配音轨、BGM 混流、字幕烧录与叠加轨预览导出。
- **账号权限与多角色治理**：完整的用户身份体系、项目成员与角色权限（`owner` / `admin` / `editor` / `operator` / `viewer`）、只读模式及资产访问鉴权。
- **多供应商接入与加密管理**：支持火山方舟（豆包 LLM / Seedream / Seedance）、MiniMax、DeepSeek、腾讯云 TTS、APIMart、RunningHub 及任意 OpenAI-compatible 渠道，凭据在管理端加密存储并支持在线连通性测试。
- **商品实拍一致性优先**：支持多角度真机图上传与 `IMAGE_FIDELITY_MODE=hybrid` 策略（特写原图锁定、场景多参考生图），视觉风格锁为可选配置，不阻塞手动出图。

---

## 系统架构

```mermaid
flowchart LR
    U["用户（自由画布 / 可选 Agent）"] --> W["Web Dashboard\nReact 19 + Vite + shadcn/ui"]
    A["管理员"] --> AD["Admin Console\n用户 · 角色 · 渠道配置"]
    W --> API["FastAPI API\n鉴权 · 画布图 · SSE Agent · 资产"]
    AD --> API
    API --> DB["PostgreSQL + Alembic\n项目 · 图版本 · 凭据加密"]
    API --> Q["Redis + Arq Worker\n持久化任务 · 租约与心跳"]
    Q --> M["能力执行层\nLLM · Seedream · Seedance · MiniMax · 腾讯 TTS · FFmpeg"]
    M --> ST["对象存储\nLocal / S3"]
```

### 当前能力进度

| 模块 | 状态 | 说明 |
| --- | :---: | --- |
| 统一 Schema 与数据库迁移 | ✅ | `ProductBrief` / `Script` / `Storyboard` / `CanvasGraph`、PostgreSQL + Alembic |
| 自由画布与可靠执行引擎 | ✅ | 有类型端口、图版本快照与恢复、任务租约心跳、失败分类与凭据脱敏 |
| ReAct 创作 Agent 与 Skills | ✅ | SSE 轨迹流、Coordinator-Executor-Observer 控制面、自定义 Skill 绑定 |
| 时间线与 FFmpeg 成片管线 | ✅ | 多段裁剪、配音、BGM、字幕烧录、叠加轨导出与确定性 QA 报告 |
| 账号鉴权与管理控制台 | ✅ | 登录会话、Cloudflare Turnstile、RBAC 项目权限、独立 `apps/admin` 控制台 |
| 多渠道模型与语音接入 | ✅ | 火山方舟（LLM / Seedream / Seedance）、MiniMax、DeepSeek、腾讯云 TTS 等 |
| 原生相机运镜扩展 | 🚧 | 水平/垂直角度、镜头距离与提示词编译已接入；原生推拉环绕运镜按模型能力持续演进 |

---

## 单机 Docker 部署（推荐上线方式）

仓库提供完整单机生产栈：`web` + `admin`（Nginx）+ `api` + `worker` + `postgres` + `redis`。

```bash
# 1. 准备生产环境变量
cp infra/docker/compose.env.example infra/docker/compose.env
# 编辑 compose.env，填写：
#   AUTH_PASSWORD / AUTH_SECRET / PROVIDER_CONFIG_SECRET / POSTGRES_PASSWORD
# 如需启用 Cloudflare Turnstile 登录保护，再填写：
#   TURNSTILE_SECRET_KEY 与 VITE_TURNSTILE_SITE_KEY
# 随机密钥生成示例：
#   openssl rand -base64 24
#   openssl rand -hex 32

# 2. 在仓库根目录构建并启动
docker compose -f infra/docker/docker-compose.prod.yml --env-file infra/docker/compose.env up -d --build

# 3. 检查服务状态
docker compose -f infra/docker/docker-compose.prod.yml --env-file infra/docker/compose.env ps
curl -s http://localhost:8080/healthz
```

- **创作工作台**：[http://localhost:8080](http://localhost:8080)（端口由 `WEB_PORT` 控制）
- **管理控制台**：默认仅监听 `http://127.0.0.1:5667`（端口由 `ADMIN_PORT` 控制），建议通过宿主机 Caddy / Nginx 配置独立 HTTPS 域名反代，不直接暴露公网端口。
- 首次使用 `AUTH_USERNAME` / `AUTH_PASSWORD` 登录会自动创建唯一初始管理员；API 启动时自动执行 `alembic upgrade head`；媒体文件持久化在 Docker Volume `boombuble_storage`。

<details>
<summary>常用运维与 Cloudflare Turnstile 配置说明</summary>

```bash
# 查看实时日志
docker compose -f infra/docker/docker-compose.prod.yml --env-file infra/docker/compose.env logs -f api worker web admin

# 仅重建前端或管理端
docker compose -f infra/docker/docker-compose.prod.yml --env-file infra/docker/compose.env up -d --build web
docker compose -f infra/docker/docker-compose.prod.yml --env-file infra/docker/compose.env up -d --build admin api

# 停止并清理容器
docker compose -f infra/docker/docker-compose.prod.yml --env-file infra/docker/compose.env down
```

**Cloudflare Turnstile 登录保护**：在 Cloudflare 创建 Widget 后同时填入 `VITE_TURNSTILE_SITE_KEY`（构建进前端）与 `TURNSTILE_SECRET_KEY`（API 端 Siteverify 校验），并将正式域名加入 `CORS_ORIGINS` 后重建 `web` / `admin` / `api`。

</details>

---

## 本地开发快速开始

### 环境要求

- **Python** `>= 3.12`
- **Node.js** `>= 20`
- **Docker & Docker Compose**（用于 PostgreSQL 与 Redis）

### 1. 启动依赖服务

```bash
docker compose -f infra/docker/docker-compose.yml up -d postgres redis
```

> 默认映射宿主机 **PostgreSQL `15432`**、**Redis `16379`**，避免与本机已有 `5432` / `6379` 端口冲突。

### 2. 初始化 Python 环境与数据库

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
alembic upgrade head
```

按需编辑 `.env`（默认 `STORAGE_BACKEND=local`，无需启动 MinIO；管理员也可直接在管理控制台配置模型渠道）。

### 3. 启动后端 API 与 Arq Worker

```bash
# 终端 1：启动 FastAPI (http://localhost:8000)
uvicorn boombuble.api.main:app --reload --host 0.0.0.0 --port 8000

# 终端 2：启动 Arq 异步 Worker
arq boombuble.worker.WorkerSettings
```

### 4. 启动前端 Dashboard（与可选 Admin 控制台）

```bash
# 创作工作台 (http://localhost:5180)
cd apps/dashboard
npm install
npm run dev

# 管理控制台（另开终端，可选）
cd apps/admin
npm install
npm run dev
```

Vite 自动将 `/api` 与 `/healthz` 代理到 `http://127.0.0.1:8000`。打开 **[http://localhost:5180](http://localhost:5180)**，登录后即可创建空白画布项目开始创作。

---

## API 示例

在线交互文档（Swagger UI）：`http://localhost:8000/docs`

### 核心接口一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/healthz` | 服务健康检查与版本信息 |
| `POST` | `/api/v1/auth/login` | Cookie 会话登录（支持 Turnstile 校验） |
| `POST` / `GET` | `/api/v1/video-jobs` | 创建项目/任务、获取项目列表 |
| `GET` / `PUT` | `/api/v1/video-jobs/{job_id}/free-graph` | 读取与保存画布节点图及版本修订 |
| `POST` / `GET` | `/api/v1/video-jobs/{job_id}/canvas-tasks` | 提交、查询、取消或重试持久化节点任务 |
| `POST` | `/api/v1/video-jobs/{job_id}/agent-stream` | ReAct 创作 Agent 流式对话（SSE） |
| `GET` | `/api/v1/video-jobs/{job_id}/artifacts` | 获取任务中间与最终产物 |
| `POST` | `/api/v1/video-jobs/{job_id}/rerun` | 从指定阶段重跑或修改 Prompt 重生成 |
| `GET` | `/api/v1/assets` | 获取当前用户有权限访问的资产列表 |
| `GET` / `PUT` | `/api/v1/admin/provider-configs` | 管理端加密读写与测试模型供应商渠道 |

### 登录、创建任务与流式 Agent 调用

```bash
# 1. 登录并保存 Cookie
curl -s -c /tmp/boombuble-cookie.jar \
  -X POST http://localhost:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"change-this-before-deploy"}'

# 2. 创建任务（product 字段可省略）
curl -s -b /tmp/boombuble-cookie.jar \
  -X POST http://localhost:8000/api/v1/video-jobs \
  -H 'Content-Type: application/json' \
  -d '{
    "product": {
      "product_id": "sku_001",
      "product_name": "SonicBrush Pro",
      "price": 199,
      "selling_points": ["声波清洁", "90天续航", "IPX7防水"],
      "pain_points": ["刷不干净", "充电麻烦"],
      "assets": {
        "images": ["file:///tmp/p1.jpg", "file:///tmp/p2.jpg"]
      }
    },
    "platform": "douyin",
    "duration_sec": 20,
    "variant_count": 3,
    "agent_message": "做一条 20 秒抖音视频，前三秒突出出差续航痛点，语气轻量可信"
  }'

# 3. 通过 ReAct SSE 端点继续迭代同一会话
curl -N -s -b /tmp/boombuble-cookie.jar \
  -X POST http://localhost:8000/api/v1/video-jobs/{job_id}/agent-stream \
  -H 'Content-Type: application/json' \
  -d '{"message":"输出给产品和研发各一版"}'
```

---

## 模型与配置

完整配置项请参考 [`.env.example`](.env.example) 与 [`infra/docker/compose.env.example`](infra/docker/compose.env.example)。推荐在生产环境通过 **管理控制台 → 模型渠道** 加密维护并测试渠道；若通过 `.env` 配置，**修改后需重启 Arq Worker**。

| 能力 | 支持 Provider | 关键环境变量 |
| --- | --- | --- |
| LLM | `volcengine` / `deepseek` / `openai_compatible` | `LLM_PROVIDER`、`VOLC_LLM_API_KEY`、`VOLC_LLM_MODEL` |
| 生图 | `volcengine`（Seedream）/ `apimart` / `runninghub` | `VOLC_ARK_API_KEY`、`VOLC_IMAGE_MODEL`、`IMAGE_FIDELITY_MODE` |
| 图生视频 | `volcengine`（Seedance）/ `minimax` | `VOLC_VIDEO_MODEL`、`VOLC_VIDEO_DURATION_SEC`、`VOLC_MAX_VIDEO_CLIPS` |
| 口播 TTS | `tencent`（默认可选关闭 `TTS_ENABLED=false`） | `TTS_ENABLED`、`TENCENT_SECRET_ID`、`TENCENT_SECRET_KEY`、`TENCENT_TTS_VOICE_TYPE` |
| 对象存储 | `local` / `s3` | `STORAGE_BACKEND`、`STORAGE_LOCAL_ROOT` / `S3_*` |

> 火山方舟视频模型需在 [火山方舟控制台](https://console.volcengine.com/ark) 开通 Seedance；未开通时执行器会保留可恢复的失败状态与清晰诊断提示。

---

## 项目结构

```text
BoomBubble/
├── boombuble/                # Python 后端核心包
│   ├── api/                  # FastAPI 路由（auth / jobs / canvas / assets / skills / admin）
│   ├── agents/               # ReAct 创作 Agent、控制面与已注册能力实现
│   ├── orchestrator/         # 持久化画布执行、任务租约、状态机与失败诊断
│   ├── llm/                  # LLM 适配层（火山方舟 / DeepSeek / OpenAI-compatible）
│   ├── media/                # Seedream / Seedance / MiniMax / FFmpeg 时间线合成
│   ├── tts/                  # 腾讯云等 TTS 适配器
│   ├── schemas/              # Pydantic 数据契约
│   ├── db/                   # SQLAlchemy 异步模型与加密凭据存储
│   ├── storage/              # local / S3 对象存储适配
│   └── worker.py             # Arq 异步任务入口
├── apps/
│   ├── dashboard/            # React 19 + Vite + shadcn/ui 创作画布与时间线工作台
│   └── admin/                # React + shadcn/ui 独立管理控制台
├── alembic/                  # PostgreSQL 数据库迁移脚本
├── infra/docker/             # 开发与单机生产 Docker Compose 配置
├── docs/                     # 架构设计、运维文档与界面截图
├── evals/                    # Agent 行为回归评测
└── tests/                    # Pytest 单元测试与集成测试
```

---

## 开发与测试

```bash
# 后端测试与代码检查
pytest -q
ruff check .

# Dashboard 测试、检查与构建
cd apps/dashboard
npm run lint
npm run build

# Admin 控制台构建
cd apps/admin
npm run build
```

---

## 相关文档

- 产品定义与边界：[`PRODUCT.md`](PRODUCT.md)
- 视觉与交互规范：[`DESIGN.md`](DESIGN.md)
- Agent 运行时与产品架构：[`docs/agent-runtime.md`](docs/agent-runtime.md)
- Agent 工具清单：[`docs/agent-tools.md`](docs/agent-tools.md)
- 可靠画布运行与运维手册：[`docs/reliable-canvas-operations.md`](docs/reliable-canvas-operations.md)
- 用户自定义 Creative Skills 设计：[`docs/user-creative-skills-requirements-and-mvp.md`](docs/user-creative-skills-requirements-and-mvp.md)
- 商品营销视频能力域设计：[`docs/product-video-agent-design.md`](docs/product-video-agent-design.md)
- MVP 技术选型：[`docs/mvp-tech-stack.md`](docs/mvp-tech-stack.md)
