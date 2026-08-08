# HyperFrames 专业剪辑部署

BoomBuble 将在线剪辑状态保存在时间线节点中，最终渲染交给独立的
Node.js 22 + Chrome + FFmpeg 服务。API 进程不会直接启动浏览器，现有
FFmpeg 成片仍作为故障回退。

## 本地启动

生成服务令牌并写入 `.env`：

```bash
openssl rand -hex 32
```

```dotenv
HYPERFRAMES_ENABLED=true
HYPERFRAMES_RENDERER_URL=http://127.0.0.1:18788
HYPERFRAMES_RENDER_TOKEN=<上一步生成的值>
HYPERFRAMES_FALLBACK_TO_FFMPEG=true
```

Compose 读取的是 shell 环境变量，启动前导出同一个值：

```bash
export HYPERFRAMES_RENDER_TOKEN='<同一个值>'
make hyperframes
make start-worker
```

健康检查：

```bash
curl http://127.0.0.1:18788/health
```

## 生产部署

- 渲染器只放在 Worker 可访问的私有网络，不配置公网入口。
- `HYPERFRAMES_RENDER_TOKEN` 使用独立的至少 24 位随机值，通过 Secret
  管理系统注入；不要复用登录、渠道或对象存储密钥。
- Python Worker 与渲染器容器化部署时，地址可改为
  `http://hyperframes-renderer:8788`。
- 每次渲染会启动 Chrome 和 FFmpeg。先保持每实例 1 个 Worker，再通过
  多副本横向扩展；不要直接把 `HYPERFRAMES_WORKERS` 调到很高。
- `/tmp` 存放一次性素材和成片，容器完成请求后自动删除。容量需要覆盖
  单个工程的源视频、帧缓存和最终视频。
- 线上关闭 18788 的宿主机端口；Compose 中的 loopback 映射仅用于本地
  Worker。Kubernetes/Cloud Run 使用内部 Service。

## 回退策略

`HYPERFRAMES_FALLBACK_TO_FFMPEG=true` 时，服务不可用会回退原有 FFmpeg
时间线，避免任务永久失败。回退成片不会应用 HyperFrames 的裁剪和转场
参数，因此正式交付环境建议监控 `/health` 并对渲染失败告警。

关闭回退后，HyperFrames 错误会进入现有 Canvas Task 的失败、重试和活动
中心流程，不会在 API 请求进程中同步渲染。
