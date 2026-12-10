---
target: Agent ComposerBar
total_score: 27
p0_count: 0
p1_count: 3
timestamp: 2026-08-22T11-54-45Z
slug: ps-dashboard-src-components-canvas-composerbar-tsx
---
## Design Health Score

| # | Heuristic | Score | Key Issue |
|---|-----------|-------|-----------|
| 1 | Visibility of System Status | 3/4 | 执行状态在对话流中可见，顶部已减少重复状态；长任务仍缺少更紧凑的固定摘要。 |
| 2 | Match System / Real World | 3/4 | 用户消息靠右、Agent 回复靠左，符合聊天心智模型；工具调用仍偏调试面板化。 |
| 3 | User Control and Freedom | 3/4 | 支持停止、展开、会话切换、权限选择和释放卡住的 Agent。 |
| 4 | Consistency and Standards | 2/4 | Skill、模型、权限三个菜单的定位和表面语言不完全一致。 |
| 5 | Error Prevention | 3/4 | 执行权限有确认、禁用和状态反馈；弹层被容器裁剪的风险仍存在。 |
| 6 | Recognition Rather Than Recall | 3/4 | 关键按钮有 tooltip 和 aria-label，但底部多个图标仍要求用户记忆含义。 |
| 7 | Flexibility and Efficiency | 3/4 | 支持附件、Skill、模型、执行模式与快捷操作；高频路径仍被低频设置挤占。 |
| 8 | Aesthetic and Minimalist Design | 2/4 | 视觉系统克制，但底部控制区、状态卡、权限卡和消息卡同时出现时层级偏多。 |
| 9 | Error Recovery | 3/4 | 支持停止、失败状态和释放后台 Agent；恢复动作仍藏在权限菜单中。 |
| 10 | Help and Documentation | 2/4 | 空状态有引导文案，复杂权限和工具状态缺少就地解释。 |
| **Total** | | **27/40** | **基础稳固，当前主要需要降低控制密度并强化弹层可靠性。** |

## Anti-Patterns Verdict

### LLM assessment

整体没有明显的“AI 生成页面”感，产品定位、暗色操作台和聊天结构是统一的。主要风险是多个圆角面板、工具卡和权限卡叠加后，出现“每个状态都有一张卡”的模板化倾向；底部同时放置附件、Skill、模型、权限和发送，也让面板更像配置面板而不是对话框。

### Deterministic scan

Bundled detector 扫描 `ComposerBar.tsx` 与 `agent-stream.tsx`，返回 0 条发现，没有可报告的自动化命中或误报。

## Overall Impression

这是一个功能完整、状态表达意识较好的 Agent 操作面板，聊天主路径已经成立。最大机会不是继续增加装饰，而是把底部控制区从“完整配置栏”收敛成“对话主操作 + 按需设置”，并让所有弹层脱离局部裁剪上下文。

## What's Working

- 聊天语义清晰：用户靠右、Agent 靠左，复制按钮也按消息归属对齐。
- 权限、停止、失败和执行状态都有真实交互，不是静态装饰。
- 空状态能解释 Agent 能做什么，并提供快捷入口，降低首次使用成本。

## Priority Issues

### [P1] 底部控制区在 352px 面板内决策密度过高

**Why it matters:** 附件、Skill、模型、权限、发送五组操作同时出现，用户需要在窄横向空间里辨认多个图标和一个模型选择器，主输入动作被稀释。

**Fix:** 保留附件、Skill 和发送作为一级操作；模型与权限合并为一个“设置”入口或移入输入区上方的按需菜单。发送按钮保持唯一主色操作。

**Suggested command:** `$impeccable distill`

### [P1] 弹层依赖 `overflow-hidden` 容器，存在裁剪和遮挡回归

**Why it matters:** Skill 菜单和权限菜单使用 `absolute`，而 Agent 外壳使用 `overflow-hidden`。在 352px 面板、全屏高度和窄视口下，菜单可能再次被裁剪或覆盖输入区，截图已经暴露了这一类问题。

**Fix:** 使用统一的 portal/fixed popover 层，建立 dropdown、sticky、modal 的语义 z-index；菜单位置由锚点和视口边界计算，不依赖父级宽度。

**Suggested command:** `$impeccable harden`

### [P1] 全屏和停靠两种模式仍共享过多高度规则

**Why it matters:** 全屏模式需要让对话区吃掉剩余空间，messagebox 保持自然高度；任意一处 `flex-1` 或固定 max-height 改动都会重新造成输入区过高或内容区过短。

**Fix:** 明确三层布局契约：外壳负责高度，日志区负责剩余空间，composer 只负责内容高度；为 empty、conversation、approval 三种状态分别验证。

**Suggested command:** `$impeccable layout`

### [P2] 消息与状态表面层级仍偏多

**Why it matters:** 消息卡片、工具 Chip、追问卡、权限卡和执行状态行在同一窄面板中同时出现时，用户难以快速判断什么是主要回复、什么是过程信息。

**Fix:** Agent 正文使用唯一主表面；工具调用和执行状态降为无背景的 compact trace；权限确认保留一张高优先级卡片，其余状态不再额外包卡。

**Suggested command:** `$impeccable quieter`

### [P2] 文字角色的间距差异还不够稳定

**Why it matters:** 正文、状态、按钮、菜单描述在 10–14px 之间密集排列，中文长文本下容易变成同一灰度层级。

**Fix:** 固定三档角色：正文 13px/1.55、控件标签 11px/1.3、辅助说明 10px/1.45；用字重和颜色区分，不继续用更多字号。

**Suggested command:** `$impeccable typeset`

## Persona Red Flags

### Alex, Power User

在窄面板中需要频繁切换模型和权限时，必须先识别两个图标，再从多个菜单中确认设置；低频配置占用了主操作栏，连续发送任务的路径不够短。

### Jordan, First-Timer

底部 Skill、权限和模型图标没有持久文字提示，首次使用时可能不知道哪个图标会改变 Agent 行为。权限说明虽有菜单文案，但在弹层被裁剪时会直接损害信任。

### Lin, Long-Prompt Creator

输入长中文任务、附件和多轮 Agent 回复时，消息区和 composer 会争夺固定面板高度；全屏、权限确认和长文本需要同时出现时最容易触发滚动与遮挡问题。

## Minor Observations

- 顶部 header 已移除重复状态文本，方向正确；会话标题仍可能与右侧操作争夺空间，应继续保留截断。
- 快捷操作持续显示更接近参考图，但在已有长对话中应考虑按需收起，避免占用首屏高度。
- Icon-only 控件已有 aria-label/title，建议补充键盘焦点下的可见层级回归检查。
- 352px 固定宽度适合停靠面板，但不适合承载过多并列控件，功能分层比继续压缩字号更重要。

## Questions to Consider

- 如果底部一级操作只保留“附件、Skill、发送”，模型和权限是否可以统一放入一个设置入口？
- 权限确认是否应该成为对话流中的明确决策卡，而不是和普通工具设置共享一套菜单？
- 全屏模式的首要目标是“阅读长对话”还是“编辑长提示词”？两者会决定剩余高度应该给日志区还是输入区。
