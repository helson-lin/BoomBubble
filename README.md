# BoomBuble

通用 AI 视频与图片制作平台 — 用户可在空白画布直接添加、配置、连接、运行和重跑图片、视频、文本与 TTS 节点；Agent 是按需启用的创作助手，可分析目标、调用能力并持续迭代。

Agent 与产品架构：`docs/agent-runtime.md`
用户自定义 Skill 需求与 MVP：`docs/user-creative-skills-requirements-and-mvp.md`
商品视频能力域：`docs/product-video-agent-design.md`
技术选型：`docs/mvp-tech-stack.md`
Agent 工具清单：`docs/agent-tools.md`

## 当前能力与限制

- [x] 统一 Schema（ProductBrief / Script / Storyboard / Job API）
- [x] Postgres 表结构 + Alembic 迁移
- [x] 单一 ReAct 创作 Agent + SSE 轨迹 + 画布能力调用
- [x] Orchestrator 状态机（复杂任务执行与 legacy DAG fallback）
- [x] FastAPI：`POST/GET video-jobs`、artifacts、rerun
- [x] Arq Worker：执行 Agent 选择的已注册图片、视频、文本与音频能力
- [x] 本地 / S3 存储适配器
- [x] Script / Compliance / Storyboard 真实 LLM（OpenAI-compatible / 火山方舟）
- [x] 腾讯云 TTS（精品音色）
- [x] 火山 Seedream 生图 + Seedance 图生视频
- [x] FFmpeg 混流成片与画布时间线
- [x] 基于真实运行元数据的确定性 QA 与可追溯变体清单

## 后续计划

- [ ] 根据模型能力接入原生相机参数，并为生视频补充推近、拉远和环绕等镜头运动。当前水平角度、垂直角度、镜头距离、快捷预设、持久化和提示词编译已经接入。

## 单机 Docker 部署（推荐上线方式）

仓库提供完整单机栈：`web/admin (Nginx)` + `api` + `worker` + `postgres` + `redis`。

```bash
# 1) 环境文件
cp infra/docker/compose.env.example infra/docker/compose.env
# 编辑 compose.env：AUTH_PASSWORD / AUTH_SECRET / PROVIDER_CONFIG_SECRET / POSTGRES_PASSWORD
# 如需启用 Cloudflare Turnstile 登录保护，再填写 TURNSTILE_SECRET_KEY；
# 并填写 VITE_TURNSTILE_SITE_KEY 让前端构建安全验证组件
# 生成示例：
#   openssl rand -base64 24
#   openssl rand -hex 32

# 2) 构建并启动（在仓库根目录）
docker compose -f infra/docker/docker-compose.prod.yml --env-file infra/docker/compose.env up -d --build

# 3) 查看状态
docker compose -f infra/docker/docker-compose.prod.yml --env-file infra/docker/compose.env ps
curl -s http://localhost:8080/healthz
```

浏览器打开 **http://localhost:8080**（端口由 `WEB_PORT` 控制）。管理端默认只监听
**http://127.0.0.1:5667**（端口由 `ADMIN_PORT` 控制），应通过宿主机 1Panel/Nginx
配置独立 HTTPS 域名后访问，不建议直接暴露公网端口。

- 首次用 `AUTH_USERNAME` / `AUTH_PASSWORD` 登录，会创建唯一管理员  
- 媒体与任务文件落在 Docker volume `boombuble_storage`  
- API 启动时自动 `alembic upgrade head`  
- Agent SSE 经 Nginx 反代到 `api:8000`，超时已放宽  
- 管理端 Nginx 同源代理 `/api/`，生产环境无需额外配置前端 API 地址

配置管理端域名后，需要将该域名加入 `compose.env` 的 `CORS_ORIGINS`，并在
Cloudflare Turnstile 中允许该域名；随后重建 `admin` 和 `api` 服务：

```bash
docker compose -f infra/docker/docker-compose.prod.yml --env-file infra/docker/compose.env up -d --build admin api
```

常用运维：

```bash
# 日志
docker compose -f infra/docker/docker-compose.prod.yml --env-file infra/docker/compose.env logs -f api worker web admin

# 只重建前端
docker compose -f infra/docker/docker-compose.prod.yml --env-file infra/docker/compose.env up -d --build web

# 停止
docker compose -f infra/docker/docker-compose.prod.yml --env-file infra/docker/compose.env down
```

公网 HTTPS：在宿主机再套一层 Caddy/Nginx 终止 TLS，反代到 `127.0.0.1:8080`，并把 `CORS_ORIGINS` 改成你的 `https://域名`。

### Cloudflare Turnstile 登录保护

在 Cloudflare Turnstile 创建登录页 Widget 后，将公钥和私钥分别写入：

```dotenv
VITE_TURNSTILE_SITE_KEY=your-public-site-key
TURNSTILE_SECRET_KEY=your-private-secret-key
```

`VITE_TURNSTILE_SITE_KEY` 只会进入浏览器构建产物；`TURNSTILE_SECRET_KEY` 仅由 API 使用。两者都配置后，登录页显示 Turnstile，API 会调用 Cloudflare Siteverify 校验 token；只配置一侧不会启用完整保护。Token 为一次性凭证，过期或重复提交需要重新验证。

---

## 快速开始（本地开发）

画布时间线统一使用 FFmpeg 完成片段拼接、配音、BGM 和字幕烧录。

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

### 对象存储：Cloudflare R2（可切换其他 S3 兼容厂商）

Agent 对话内上传的附件 / 参考图统一走 `get_storage()`。`STORAGE_BACKEND=r2` 时上传到
Cloudflare R2；S3 兼容协议使得切换厂商（AWS S3 / MinIO / 阿里云 OSS / 腾讯 COS）只需
修改配置，无需改代码：

```bash
STORAGE_BACKEND=r2
R2_ACCOUNT_ID=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
R2_ACCESS_KEY=xxx
R2_SECRET_KEY=xxx
R2_BUCKET=boombuble
```

> R2 的 Access Key 在 Cloudflare 控制台 → R2 → 管理 R2 API 令牌 创建；Bucket 需提前创建。
> 未绑定自定义域时，对象仍会以 `s3://` 写入，前端通过 `/api/v1/media?uri=...` 代理预览。

**R2 自定义域名（公网直出，推荐）**：R2 Bucket → 设置 → 自定义域 绑定域名后设置
`STORAGE_PUBLIC_BASE_URL`（如 `https://media.example.com`）。此后：

- 上传和生成结果直接把 `https://media.example.com/<key>` 写入 `artifacts.uri` / `assets.uri`
- 前端可直接加载该 HTTPS 地址，无需服务端再把 `s3://` 转成可访问 URL
- 生图/生视频的上游参考图优先走 CDN URL 直传模型（避免 base64 膨胀）
- 旧的 `s3://` 行仍可读；`/api/v1/media` 继续作为私有对象和本地文件的回退代理

未配置时自动回退：API 代理 URL / data URL，功能不受影响。

**阿里云 OSS（S3 兼容）**：使用 `STORAGE_BACKEND=s3`，并填写 OSS 的公网
Endpoint、Region 和 RAM 访问密钥。项目会自动为 `*.aliyuncs.com` Endpoint 使用
virtual-hosted-style，并关闭 OSS 不支持的 boto3 streaming checksum trailer：

```bash
STORAGE_BACKEND=s3
S3_ENDPOINT_URL=https://oss-cn-shanghai.aliyuncs.com
S3_ACCESS_KEY=your-ram-access-key-id
S3_SECRET_KEY=your-ram-access-key-secret
S3_BUCKET=boombuble
S3_REGION=cn-shanghai
S3_ADDRESSING_STYLE=auto
STORAGE_PUBLIC_BASE_URL=
```

`S3_ADDRESSING_STYLE=auto` 会对阿里云 OSS 使用 virtual-hosted-style，对本地
MinIO 等其他 S3 兼容服务保留 path-style；也可以显式设置为 `virtual` 或 `path`。
未设置 `STORAGE_PUBLIC_BASE_URL` 时，OSS 对象会直接按公网域名写入，例如
`https://boombubble.oss-cn-shanghai.aliyuncs.com/<key>`。Bucket 需要对该域名
可读（公共读或 CDN），前端才能直接加载；本地 MinIO / 私有 R2 仍会写入 `s3://`
并由 `/api/v1/media` 代理。

### 3. 数据库迁移

```bash
alembic upgrade head
```

首次登录时，如果 `users` 表为空且提交的账号密码仍匹配 `AUTH_USERNAME` 和 `AUTH_PASSWORD`，API 会创建唯一的初始管理员用户。
这两个配置只用于初始化，登录校验会读取数据库 `users` 表中的密码哈希；修改环境变量不会自动修改已有用户密码。
迁移 `003` 会创建 `projects` 表，并把已有的 `video_jobs` 回填为项目及其执行记录；新建工作区时会先创建项目，再创建首个 job。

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

- 新建项目后直接描述图片或视频创作目标
- Agent 可直接调用单项能力，也可在信息不足时追问
- 复杂任务可查看 Agent 调用轨迹、节点状态和中间产物
- 查看 artifacts / 触发 rerun
- 通过 Vite 代理访问 `/api` → `http://127.0.0.1:8000`

### 6. 创建任务示例（curl）

```bash
curl -s -c /tmp/boombuble-cookie.jar \
  -X POST http://localhost:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"change-this-before-deploy"}'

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

`product` 可以省略。上面的示例展示的是当前已接入的商品视频能力域；通用图片或视频任务只需提交 `agent_message`。后续对话统一通过 ReAct SSE 端点进入同一会话：

```bash
curl -N -s -b /tmp/boombuble-cookie.jar \
  -X POST http://localhost:8000/api/v1/video-jobs/{job_id}/agent-stream \
  -H 'Content-Type: application/json' \
  -d '{"message":"输出给产品和研发各一版"}'
```

OpenAPI：http://localhost:8000/docs

## 包结构

```text
boombuble/
  api/              # FastAPI
  orchestrator/     # 状态机 + 固定 Pipeline 兼容调度
  agents/           # ReAct 创作 Agent 与能力实现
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

FFmpeg 已用于本地混流成片。QA 根据真实合成元数据输出可行动报告；领域多变体阶段输出关联源成片的可追溯清单，不会把清单伪装成新生成的视频。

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
> 未开通时 Agent / 执行器会保留可恢复的失败状态，并按配置提供降级提示，不把整单变成不可恢复的黑盒失败。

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
