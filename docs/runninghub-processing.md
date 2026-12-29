# RunningHub 素材处理接入

BoomBubble 将 RunningHub 作为可选的“素材处理”渠道。手动画布和 Agent 创建的抠图、扩图、超分、局部重绘节点共用同一执行队列、权限校验、运行快照和资产登记；其中抠图使用内置本地能力。

## 配置

1. 在 RunningHub 为需要远程执行的扩图、超分、局部重绘选择或发布 API，并打开对应的 API 详情页。
2. 在 BoomBubble 管理员设置的“模型与渠道 → 素材处理 → RunningHub”中填写 Base URL、API Key。
3. 为每个操作复制详情页顶部的调用 Endpoint，例如 `/run/workflow/2004148282525949953`。不需要配置节点 ID 或字段映射。
4. 启用并设为默认渠道，保存后执行连接测试。连接测试会验证 API Key，并读取所有已填写 Endpoint 的 API-format 工作流，确认输入节点可以自动识别。

已发布 API 的工作流已经编码在 `/run/workflow/<id>` 路径中，提交 JSON 不需要 `workflowId`。BoomBubble 会通过 RunningHub 的“获取工作流 JSON”接口自动识别输入图、遮罩、提示词及常见操作参数，然后生成 `nodeInfoList`。提交响应返回的是 `taskId`，后续使用它查询任务状态和结果。为兼容早期配置，后端仍可读取已有的显式节点映射和 `workflow_id`，但新配置只需要 `endpoint`。

Endpoint 按功能独立且可选：

- `remove_background`：不需要 Endpoint，始终使用本地背景移除。
- `outpaint`：自动查找输入图、提示词及常见扩图参数。
- `upscale`：自动查找输入图和常见倍率字段。
- `inpaint`：自动查找原图、遮罩、提示词及常见修复参数。

某个 RunningHub Endpoint 留空时，仅该功能回退到本地处理，不影响其他已配置功能。

工作流本身仍负责模型、采样器、输出节点等内部设置。没有填写的可选参数沿用 RunningHub 工作流默认值。

## 运行链路

节点运行时，服务端会：

1. 将上游图片和遮罩上传到 RunningHub V2 文件接口。
2. 读取 API-format 工作流并自动生成 `nodeInfoList`，将上传返回的 `fileName` 写入对应节点。
3. 请求配置的 `/run/workflow/<id>` Endpoint，取得 `taskId` 后通过 V2 查询接口轮询。
4. 下载最终图片到 BoomBubble 存储，登记资产并写回画布节点。
5. 记录 RunningHub 任务 ID、渠道配置版本和输入指纹，超时后可查询原任务，避免重复提交。

未启用 RunningHub 时，四类节点继续使用现有本地处理能力，不影响空项目手动运行。

RunningHub 官方参考：

- [文件上传 V2](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749007)
- [工作流节点参数 nodeInfoList](https://www.runninghub.cn/runninghub-api-doc-cn/doc-8287336)
- [获取工作流 JSON](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749014)
- [已发布 API 示例](https://www.runninghub.cn/call-api/api-detail/2004375142916210689?apiType=3)
- [任务结果查询 V2](https://www.runninghub.cn/runninghub-api-doc-cn/api-425767306)
- [取消 ComfyUI 任务](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749015)
