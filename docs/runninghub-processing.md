# RunningHub 素材处理接入

BoomBuble 将 RunningHub 作为独立的“素材处理”渠道。手动画布和 Agent 创建的抠图、扩图、超分、局部重绘节点共用同一执行队列、权限校验、运行快照和资产登记。

## 配置

1. 在 RunningHub 为四类操作分别选择或发布 API，并打开对应的 API 详情页。
2. 在 BoomBuble 管理员设置的“模型与渠道 → 素材处理 → RunningHub”中填写 Base URL、API Key。
3. 为每个操作复制详情页顶部的调用 Endpoint，例如 `/run/workflow/2004148282525949953`，并填写节点字段映射。映射格式是 `nodeId.fieldName`，例如 `10.image`、`12.text`。
4. 启用并设为默认渠道，保存后执行连接测试。连接测试会验证 API Key、账户接口以及四类工作流映射的完整性。

已发布 API 的工作流已经编码在 `/run/workflow/<id>` 路径中，提交 JSON 不需要 `workflowId`。提交响应返回的是 `taskId`，后续使用它查询任务状态和结果。为兼容早期私有工作流配置，后端仍可读取已有的 `workflow_id` 配置，但新配置应使用 `endpoint`。

四类工作流都必须配置：

- `remove_background`：输入图；可选阈值字段。
- `outpaint`：输入图；可选提示词、扩展像素和填充方式字段。
- `upscale`：输入图；可选倍率字段。
- `inpaint`：原图、遮罩和提示词；可选修复半径字段。

工作流本身仍负责模型、采样器、输出节点等内部设置。没有填写的可选参数沿用 RunningHub 工作流默认值。

## 运行链路

节点运行时，服务端会：

1. 将上游图片和遮罩上传到 RunningHub V2 文件接口。
2. 将返回的 `fileName` 写入配置的 `nodeInfoList`。
3. 请求配置的 `/run/workflow/<id>` Endpoint，取得 `taskId` 后通过 V2 查询接口轮询。
4. 下载最终图片到 BoomBuble 存储，登记资产并写回画布节点。
5. 记录 RunningHub 任务 ID、渠道配置版本和输入指纹，超时后可查询原任务，避免重复提交。

未启用 RunningHub 时，四类节点继续使用现有本地处理能力，不影响空项目手动运行。

RunningHub 官方参考：

- [文件上传 V2](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749007)
- [工作流节点参数 nodeInfoList](https://www.runninghub.cn/runninghub-api-doc-cn/doc-8287336)
- [已发布 API 示例](https://www.runninghub.cn/call-api/api-detail/2004375142916210689?apiType=3)
- [任务结果查询 V2](https://www.runninghub.cn/runninghub-api-doc-cn/api-425767306)
- [取消 ComfyUI 任务](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749015)
