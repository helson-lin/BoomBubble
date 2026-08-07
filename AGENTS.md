Every implementation task that changes files MUST end with a git commit before the final response.

- Inspect `git status` before editing and treat pre-existing or concurrent changes as user-owned.
- Review the final diff and run proportionate verification before committing.
- Stage only files or hunks that belong to the current task. Never bundle unrelated changes unless the user explicitly asks.
- Use a concise descriptive commit message on `main`, report the commit hash, and do not push, amend, or rewrite history unless asked.

## Product boundary: user-controlled canvas and optional Agent

- The user-controlled canvas is the primary creation surface. An empty project must be enough to add, configure, connect, run, and rerun image, video, text, and TTS nodes.
- Agent is an optional assistant. It may interpret a request, suggest or modify a graph, run nodes, and explain results when the user asks, but it must not gate project creation, node creation, node execution, or asset access.
- Manual node execution must use the same real server capability as Agent execution, without requiring an Agent message or an Agent-created job first.
- Visual style consistency is optional. A manual image/video node may run without a style lock. Agent generation may preserve a style lock only when the user explicitly chooses or states a style.
- When Agent generation has no explicit style, it may mention that style consistency is available as an optional setting, but it must continue or ask only for information that materially changes the requested result; it must not block generation solely because style is unspecified.
- Keep this boundary consistent across product copy, Agent system prompts, API validation, UI disabled states, and tests. “先发送目标” is not a valid prerequisite for a canvas node.
- Read-only tasks and tasks with no file changes do not create empty commits.
