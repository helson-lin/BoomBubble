# 可靠画布运行与发布验证

本文记录手动画布的运行边界、开发启动方式、故障恢复语义和发布检查。手动画布是主要创作入口；空项目无需 Agent、Conversation 或 Agent 消息，即可创建并运行图片、视频、文本和 TTS 节点。

## 运行架构

1. Dashboard 将画布编辑保存为项目级、单调递增的 revision，并在本地保留未保存草稿。
2. API 校验图、权限和 `base_revision`，再把执行快照、任务记录与 outbox 事件写入同一数据库事务。
3. Worker 从 Redis 接收任务 ID，通过数据库原子认领任务；实际 Provider 调用只发生在 Worker。
4. Worker 使用 lease 和 heartbeat 维持所有权。完成时再次校验 lease，并在一个事务中写入任务结果、资产和节点结果。
5. Dashboard 从服务端任务列表恢复活动状态。浏览器刷新、短暂离线或页面重开不会把内存队列当作事实来源。

任务取消分为两种语义：

- `physical`：Provider 明确支持并确认取消。
- `logical`：平台立即阻止结果写回，但上游 Provider 仍可能继续处理。界面不得把它描述为物理取消。

## 本地启动

先准备 `.env`，启动 Postgres 与 Redis，并升级数据库：

```bash
docker compose up -d postgres redis
alembic upgrade head
```

分别启动 API、Worker 和 Dashboard：

```bash
uvicorn boombuble.api.main:app --reload --host 0.0.0.0 --port 8000
arq boombuble.worker.WorkerSettings
npm --prefix apps/dashboard run dev
```

默认 Dashboard 监听 `5180`，代理到 `http://127.0.0.1:8000`。并行开发时可以隔离端口：

```bash
VITE_DEV_PORT=5190 VITE_API_PROXY_TARGET=http://127.0.0.1:8010 \
  npm --prefix apps/dashboard run dev
```

常用可靠性参数：

- `DATABASE_URL`：持久化画布、任务、尝试、资产和 outbox。
- `REDIS_URL`：只承载可重放投递；Redis 暂时不可用不会丢失数据库中的 outbox 意图。
- `CANVAS_PROJECT_CONCURRENCY`：项目级同时运行任务数，默认 `2`。
- 画布历史默认保留 `30` 个 revision；恢复版本会创建新 revision。
- Canvas task lease 为 `120` 秒，Worker 每 `30` 秒扫描一次失联任务。

## 发布门禁

提交前执行：

```bash
uv run --extra dev pytest -q
npm --prefix apps/dashboard run test -- --run
npm --prefix apps/dashboard run test:e2e
npm --prefix apps/dashboard run build
npm --prefix apps/dashboard run lint
uv run --extra dev ruff check --select I,F \
  boombuble/api/routes_jobs.py boombuble/orchestrator/canvas_tasks.py \
  tests/test_canvas_task_api.py tests/test_canvas_task_service.py
git diff --check
```

首次运行浏览器测试前安装 Chromium：

```bash
npm --prefix apps/dashboard run test:e2e:install
```

E2E 使用内存假 API，不读取本地数据库、Redis、模型凭据或 Agent 状态。它验证浏览器中的空项目手动文本节点闭环；后端事务、租约、取消和 PostgreSQL 并发仍由 Python 测试覆盖。GitHub Actions 会安装 Chromium 并自动执行同一命令，失败时保留 trace、截图与 HTML 报告。

有可用 PostgreSQL 时额外运行真实并发与安全测试：

```bash
RUN_REAL_SECURITY=1 uv run --extra dev pytest -q \
  tests/test_real_canvas_versions.py \
  tests/test_real_canvas_tasks.py \
  tests/test_real_persistence.py
```

数据库迁移发布前至少验证：

```bash
alembic upgrade head
alembic downgrade 007
alembic upgrade head
```

`008_canvas_tasks` 的 downgrade 只移除任务控制新增结构，不应删除项目、画布、作业或资产。

## 人工故障检查

使用一个空项目和一个文本节点即可完成不消耗媒体额度的核心检查：

1. 不发送 Agent 消息，新增文本节点、编辑内容并运行；任务中心应出现同一任务并最终完成。
2. 刷新页面；节点内容、画布 revision、任务 ID、最终状态和历史记录应恢复。
3. 停止 Worker 后再次提交；API 应返回已提交，任务保持“等待运行”，而不是请求超时或丢失。
4. 在 Worker 停止期间取消任务；界面应通过平台 message 说明逻辑取消含义。
5. 重启 Worker；旧的执行投递应被跳过，已取消任务不得生成资产或覆盖节点。
6. 暂停或断开 API 后编辑画布；本地草稿应保留并显示离线/保存失败。恢复 API 后应自动对账；若服务端 revision 已前进，则保留本地和服务端两份内容并进入冲突状态。
7. 用另一个浏览器窗口保存旧 revision；原窗口不得静默覆盖，应提供“加载服务器版本”和“保留本地草稿”。

## 故障排查

- 任务一直 `pending`：检查 Worker、Redis 和 outbox。数据库任务是事实来源，不要直接删除 Redis 消息来“修复”状态。
- 任务一直 `running`：检查最后一次 heartbeat、attempt 和 lease；周期恢复会重新投递或在达到上限后标记 `worker_lost`。
- 用户已取消但 Provider 仍在处理：这是逻辑取消的允许行为；确认晚到结果没有写入资产或节点。
- 接口返回失败但任务已出现：检查响应是否在 outbox 分发前完成序列化，避免事务提交后访问过期 ORM 对象。
- 媒体预览 404：历史资产 URI 可能已不可解析。列表仍应可打开，单个不可用资产应降级显示，而不是让整个资产接口返回 500。

日志、错误响应和审计记录不得包含 API Key、Secret ID、Secret Key 或完整 Authorization 头。管理员排障使用 task ID、request ID、Provider、模型和配置版本定位问题。
