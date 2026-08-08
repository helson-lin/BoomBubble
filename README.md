# BoomBuble

通用任务 Agent — 用一句话描述目标，由 Agent 理解意图、必要时追问并规划节点；商品营销视频是当前已接入的能力域。

设计文档：`docs/product-video-agent-design.md`  
技术选型：`docs/mvp-tech-stack.md`

## 当前进度（骨架）

- [x] 统一 Schema（ProductBrief / Script / Storyboard / Job API）
- [x] Postgres 表结构 + Alembic 迁移
- [x] 通用 Planner Agent + 受约束 WorkflowPlan + 动态节点编排
- [x] Orchestrator 状态机（固定 DAG 作为 legacy fallback）
- [x] FastAPI：`POST/GET video-jobs`、artifacts、rerun
- [x] Arq Worker：Planner Agent 规划后驱动已注册能力 Agent
- [x] 本地 / S3 存储适配器
- [x] Script / Compliance / Storyboard 真实 LLM（OpenAI-compatible / 火山方舟）
- [x] 腾讯云 TTS（精品音色）
- [x] 火山 Seedream 生图 + Seedance 图生视频
- [ ] FFmpeg 混流成片 / QA

## 快速开始

### 1. 依赖服务

```bash
docker compose -f infra/docker/docker-compose.yml up -d postgres redis
```

启动 Postgres（宿主机 **15432**）、Redis（**16379**）。  
（避免与本机已有 5432/6379 冲突。）

### 2. Python 环境

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

默认使用本地文件存储（`STORAGE_BACKEND=local`），可不依赖 MinIO。

### 3. 数据库迁移

```bash
alembic upgrade head
```

### 4. 启动 API 与 Worker

```bash
# 终端 1
uvicorn boombuble.api.main:app --reload --host 0.0.0.0 --port 8000

# 终端 2
arq boombuble.worker.WorkerSettings
```

### 5. 启动前端测试台（React + shadcn/ui）

```bash
cd apps/dashboard
npm install
npm run dev
```

浏览器打开：**http://localhost:5180**

- 新建项目后直接描述任务目标
- 信息不足时继续回答 Agent 的关键追问
- 自动轮询 Agent 计划与节点状态
- 查看 artifacts / 触发 rerun
- 通过 Vite 代理访问 `/api` → `http://127.0.0.1:8000`

### 6. 创建任务示例（curl）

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
    "agent_message": "做一条 20 秒抖音视频，前三秒突出出差时带宽不够，语气轻量可信"
  }'
```

`product` 可以省略。上面的示例展示的是当前已接入的商品视频能力域；通用任务只需提交 `agent_message`，信息不足时可继续调用：

```text
POST /api/v1/video-jobs/{job_id}/agent-messages
{"message": "输出给产品和研发各一版"}
```

OpenAPI：http://localhost:8000/docs

## 包结构

```text
boombuble/
  api/              # FastAPI
  orchestrator/     # 状态机 + 动态计划推进
  agents/           # Planner 与能力 Agent
  schemas/          # Pydantic 契约
  db/               # SQLAlchemy 模型
  storage/          # local / S3
  worker.py         # Arq worker
infra/docker/       # Compose
alembic/            # 迁移
docs/               # 设计与选型
```

## LLM / TTS

| 能力 | Provider | 配置 |
|---|---|---|
| LLM | `volcengine` 或 `openai_compatible` | `LLM_*` / `VOLC_LLM_*` |
| TTS | **默认 `tencent`（精品音色）** | `TENCENT_SECRET_ID` / `TENCENT_SECRET_KEY` / `TENCENT_TTS_VOICE_TYPE` |

**已接入真实能力的步骤**

- LLM：`generate_script` → `compliance_review` → `generate_storyboard`
- TTS：`synthesize_voice`（腾讯云 TextToVoice，默认音色 101001 智瑜）
- 生图：`process_assets`（火山方舟 **Seedream**）
- 视频：`compose_video`（火山方舟 **Seedance** 图生视频）

QA / 多变体仍为 demo 占位。完整混流成片待 FFmpeg。

### 火山生图 / 视频

```bash
# 默认复用 VOLC_LLM_API_KEY；也可单独设置
VOLC_ARK_API_KEY=
VOLC_ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
IMAGE_PROVIDER=volcengine
VIDEO_PROVIDER=volcengine
VOLC_IMAGE_MODEL=doubao-seedream-5-0-lite-260128
VOLC_VIDEO_MODEL=doubao-seedance-2-0-mini-260615
VOLC_MAX_IMAGES=2
VOLC_MAX_VIDEO_CLIPS=1
```

> 视频模型需在 [火山方舟控制台](https://console.volcengine.com/ark) **开通 Seedance**。  
> 未开通时 Planner / 执行器会保留可恢复的失败状态，并按配置提供降级提示，不把整单变成不可恢复的黑盒失败。

### 腾讯云 TTS 配置示例

```bash
TTS_PROVIDER=tencent
TENCENT_SECRET_ID=AKIDxxxx
TENCENT_SECRET_KEY=xxxx
TENCENT_TTS_VOICE_TYPE=101001   # 精品音色 ID
TENCENT_TTS_CODEC=wav
TENCENT_TTS_SPEED=0             # -2~2
```

改 `.env` 后需**重启 worker**。

## 测试

```bash
pytest -q
```

画布自动保存、持久化任务、取消/恢复语义和发布故障检查见
[`docs/reliable-canvas-operations.md`](docs/reliable-canvas-operations.md)。
