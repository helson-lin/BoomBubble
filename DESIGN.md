---
name: BoomBubble
description: Obsidian Studio — near-black operate surface with champagne accent and functional frosted glass
colors:
  background: "oklch(0.14 0.008 280)"
  canvas: "oklch(0.11 0.01 280)"
  foreground: "oklch(0.96 0.005 95)"
  muted-foreground: "oklch(0.68 0.015 280)"
  card: "oklch(0.2 0.012 280)"
  card-glass: "oklch(0.22 0.012 280 / 0.55)"
  primary: "oklch(0.86 0.04 95)"
  primary-foreground: "oklch(0.16 0.01 280)"
  secondary: "oklch(0.24 0.012 280)"
  border: "oklch(1 0 0 / 0.1)"
  ring: "oklch(0.86 0.04 95 / 0.55)"
  destructive: "oklch(0.62 0.18 25)"
  success: "oklch(0.72 0.12 155)"
  warning: "oklch(0.78 0.12 85)"
  node-foreground: "oklch(0.93 0.005 95)"
  node-muted-foreground: "oklch(0.76 0.015 280)"
typography:
  title:
    fontFamily: "DM Sans, ui-sans-serif, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "-0.01em"
  body:
    fontFamily: "DM Sans, ui-sans-serif, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "DM Sans, ui-sans-serif, system-ui, sans-serif"
    fontSize: "11px"
    fontWeight: 500
    lineHeight: 1.3
  mono:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "10px"
    fontWeight: 400
rounded:
  sm: "6px — 紧凑控件、菜单项、徽章"
  md: "8px — 输入、按钮、节点与内部控件"
  lg: "12px — 内容卡片、弹窗与浮层容器"
  xl: "16px — 大型面板外壳与 Composer"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "20px"
  xl: "28px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.primary-foreground}"
    rounded: "{rounded.sm}"
    padding: "8px 16px"
    height: "36px"
  button-primary-hover:
    backgroundColor: "oklch(0.9 0.035 95)"
  button-outline:
    backgroundColor: "transparent"
    textColor: "{colors.foreground}"
    rounded: "{rounded.sm}"
    padding: "8px 16px"
  card-glass:
    backgroundColor: "{colors.card-glass}"
    textColor: "{colors.foreground}"
    rounded: "{rounded.lg}"
---

# Design System: BoomBubble

## Overview

**Creative North Star: "Obsidian Studio"**

BoomBubble 的操作台是一间**关了灯的创作工作室**：近黑场吸收干扰，让用户的图片、视频、参考素材与创作节点成为主角。操作控件（侧栏、顶栏、对话条、详情面板）浮在场上，用**磨砂玻璃**表达「半透明工具层」——看得见底下的画布与产物，却不与媒体抢对比。

高级感来自**克制**：深色面积占主导，香槟金只作主操作与焦点；玻璃只服务浮层，不做满屏滤镜。这是 Operate 面（项目 / 资产 / 智能画布），密度清晰、状态一眼可读，而不是营销落地页。

**Key Characteristics:**

- 近黑底 + 浅香槟字面与一点金属高光
- 功能型玻璃（侧栏 / Composer / Inspector），实心底留给画布
- 细半透明白边 + 内高光，避免「脏糊」
- 状态色仅表 success / running / failed
- 拒绝霓虹赛博与亮色 SaaS 紫蓝默认

## Colors

深色 Restrained 策略：中性深场 + 单一铂金/香槟强调。

### Primary

- **Champagne Metal** (`oklch(0.86 0.04 95)` ≈ `#e8d9b8`): 主按钮、激活侧栏、焦点环、关键进度。面积 ≤ 屏幕约 10%。

### Secondary

- **Graphite Lift** (`oklch(0.24 0.012 280)`): 次按钮、muted 面、输入底衬。

### Neutral

- **Studio Black** (`oklch(0.14 0.008 280)`): 应用底
- **Void Canvas** (`oklch(0.11 0.01 280)`): 画布点阵底（更深）
- **Porcelain** (`oklch(0.96 0.005 95)`): 主文字
- **Mist** (`oklch(0.68 0.015 280)`): 次要文字 / 说明
- **Hairline** (`oklch(1 0 0 / 0.1)`): 边框

### Semantic

- **Success** (`oklch(0.72 0.12 155)`): 节点完成
- **Warning** (`oklch(0.78 0.12 85)`): 执行中
- **Destructive** (`oklch(0.62 0.18 25)`): 失败 / 危险

**The One Voice Rule.** 强调色只有香槟一条线；禁止第二霓虹色当品牌色。

**The Glass on Darkness Rule.** 玻璃叠在画布或封面图上；禁止在纯黑实心块上再叠无意义的全糊玻璃。

## Typography

**Display / Body Font:** DM Sans (ui-sans-serif, system-ui)  
**Mono Font:** ui-monospace — 仅 job id、路径、技术元数据  

**Character:** 冷静操作台，偏技术产品而非时尚刊；字重台阶清晰，无装饰衬线。

### Hierarchy

- **Title** (600, 15–17px, -0.01em): 顶栏产品名、面板标题  
- **Body** (400, 13–14px, 1.5): 对话输入、说明  
- **Label** (500, 11–12px): 表单标签、节点副标题  
- **Caption** (400, 10–11px, muted): 时间、平台、字数  
- **Mono** (400, 10px): job id 截断  

**The No Costume Mono Rule.** Mono 不用于「看起来更 AI」的装饰标签。

## Layout

- **左轨导航：** 垂直居中固定侧栏（项目 / 资产），宽度约 4.5rem 内容 + 外间距  
- **内容区：** `pl` 预留侧栏；顶栏高度约 52px  
- **项目网格：** 2–5 列自适应，封面 **3:4**  
- **画布：** 可平移的 Agent / 自由节点；节点两侧使用 libtv 风格 `+` 连接锚点；配置 Inspector 锚定在节点下方；底 Composer `max-w-5xl` 居中
- **密度：** 工具面偏紧（8–12px 组内）；区块 20–28px  

**The Media Leads Rule.** 封面与成片占视觉质量；chrome 永远退半步。

## Elevation & Depth

深度 = **玻璃层 + 细边 + 软偏移阴影**，不是彩色光晕。

### Shadow Vocabulary

- **elevated** (`0 1px 0 oklch(1 0 0 / 0.06) inset, 0 12px 40px oklch(0 0 0 / 0.4)`): 侧栏、顶栏、卡片 hover  
- **deep** (`0 20px 56px oklch(0 0 0 / 0.5)` + inset): Composer / 模态  
- **canvas node:** **无外阴影**（`--shadow-node: none`）。近黑画布上 drop shadow 会糊死节点边缘；节点靠实心底 + 更清晰 hairline 边 + 选中/状态描边分层。

### Glass tiers

| Tier | Blur | 用途 |
|------|------|------|
| Soft | 14px | chip 等小浮层（非画布节点本体） |
| Standard | 20px | 侧栏、顶栏 |
| Deep | 32px | Composer、Inspector |

**The Functional Glass Rule.** 玻璃只用于浮层系统；列表每一行禁止 `backdrop-filter`。  
**The Flat Node Rule.** 画布节点禁止外投阴影；状态环用边框 / 内 `::after`，不叠大面积 black shadow。

## Shapes

- **形状尺度:** 6px（紧凑控件与菜单项）/ 8px（输入、按钮、节点内部控件）/ 12px（卡片、弹窗、浮层）/ 16px（大型面板外壳）
- **全局卡片上限:** 卡片、弹窗、浮层和面板容器不得超过 16px；禁止新组件默认使用 `rounded-2xl` 或 17px 以上自定义圆角。
- **卡片 / 节点:** 12px；节点内部媒体与小控件使用 8px 或 6px
- **面板壳:** 12px；大型工作区和 Composer 外壳最多 16px
- **Composer 外壳:** 16px；内部输入、快捷栏和设置弹窗按 8px / 6px 分层
- **小控件 / Badge:** 6px 或 pill（仅 badge）；圆形只用于明确的图标按钮、状态点和发送控件
- **边:** 1px 半透明白，不用 >1px 彩色侧条装饰  

**The Radius Ceiling Rule.** 卡片与面板圆角的系统上限为 16px；层级越小圆角越小，不能用更大的圆角弥补弱层级。

**The Soft Studio Corner Rule.** 12–16px 只用于卡片和面板外壳；菜单项、按钮和输入控件保持 6–8px，避免界面变成连续气泡。

## Components

### Buttons

- **Shape:** 12px 圆角，高 32–36px  
- **Primary:** 香槟底 + 近黑字；hover 略提亮  
- **Outline:** 透明 + hairline 边；hover 轻抬 graphite  
- **Ghost:** 无边；hover muted  
- **Focus:** 2px champagne ring，offset 2px  

### Cards / Containers

- **项目卡:** 实心/弱玻璃 + 封面图；选中 primary 环  
- **节点卡:** 实心 studio plate（`.glass-node`），**无外阴影**；hairline 边 + 选中 primary 边 + 运行态内环  
- **面板:** Standard / Deep 玻璃  

### Canvas Nodes / Text Contrast

- **Node surfaces:** 画布节点使用专用 `--node-foreground` 与 `--node-muted-foreground`，不通过随意降低全局文字透明度制造层级。
- **Primary text:** 节点正文最低 11px；节点标题可使用 11px semibold。
- **Secondary text:** 节点辅助文字最低 10px，并使用 node-muted token 的完整不透明度；禁止内容文字使用 `muted-foreground/55` 或更低透明度。
- **Media overlays:** 图片/视频上的文字使用 `--chrome-on-media` / `--chrome-on-media-muted`，并配合 scrim 或底部渐变；不能把普通灰色文字直接叠在不可控的媒体像素上。
- **Contrast target:** 固态节点内容文字至少达到 4.5:1；媒体文字通过专用 chrome 色与 scrim 保持跨画面可读。

### Inputs / Fields

- 深底 + hairline 边；placeholder 用 Mist  
- Focus: primary ring，禁止仅改色无环  

### Navigation

- 侧栏竖向 icon + 11px 标签  
- Active: primary 填充 + 深色图标  
- Inactive: Mist，hover graphite  

### Agent node / Composer / Inspector

- 见 Overview：操作台三件套均为玻璃浮层；Composer 主 CTA 为 Primary
- 新项目 Composer 使用 `Agent 对话` 标题与 Bot 图标，承载用户目标、Agent 分析、能力调用、结果反馈与持续修改，不把 Agent 收窄为节点规划器。
- 对话输入承载通用图片与视频创作目标；题材、平台、时长、商品信息等都只是相关任务的可选上下文。图片上传与消息发送共用同一条 Composer。
- Composer 按 libtv 交互分为快捷标签栏、主输入区和底部控制栏；展开按钮可切换为工作区级配置窗口。
- Composer 默认是紧凑停靠条：快捷标签仅在空会话出现，对话历史限制为摘要高度，输入默认一行并随用户输入自动增高；参考、状态、设置与窗口控制合并到底部单一控制栏。长对话和完整历史通过展开态承载，避免遮挡画布与生成结果。
- Agent 设置弹窗遵循 12px 外壳 / 8px 内部控件 / 6px 权限 item 的圆角层级；权限图标保持 16px，避免设置卡片纵向过高。
- Agent 补充信息采用单问题交互：问题正文保持可读，下面提供少量推荐答案；选项只填入输入区，必须由用户发送确认，不在一次界面中堆叠多个问题。
- Agent 对话使用聊天语义：用户消息靠右，Agent 回复靠左并流式增长；观察、决策摘要、工具调用与结果以内嵌可展开轨迹显示，默认折叠参数和输出，避免调试信息压过主要对话。
- 节点配置使用紧凑编辑器结构：参考素材进入顶部工具条，提示词居中，模型 / 模式 / 规格摘要 / 运行集中在底部控制栏；比例、分辨率、时长等低频参数按需展开，避免纵向堆叠。

### Badge

- 10–11px；语义色低饱和底 + 高对比字  

## Do's and Don'ts

### Do:

- **Do** 用 Studio Black / Void Canvas 托住媒体与节点  
- **Do** 香槟 Primary 只给主行动与选中态  
- **Do** 侧栏、顶栏、Composer、Inspector 使用 `.glass` 系列  
- **Do** 状态色仅表达 Agent、能力调用与节点的真实状态
- **Do** 在 `prefers-reduced-transparency` 下回退实心 card  
- **Do** 将卡片与面板圆角限制在 16px 以内，并按 12px / 8px / 6px 建立容器层级

### Don't:

- **Don't** 使用亮底 + 紫蓝默认 primary  
- **Don't** 霓虹边 / 0 偏移彩色 glow 当高级感  
- **Don't** 满屏毛玻璃或每个 list row 都 blur  
- **Don't** 装饰性 gradient 字、kicker 小标签  
- **Don't** 用 emoji 替代统一线性图标  
- **Don't** 为普通卡片、弹窗或列表项使用 `rounded-2xl`、20px 或更大的圆角

---

**Implementation:** tokens live in `apps/dashboard/src/index.css` (`.glass`, `.glass-soft`, `.glass-deep`, `.canvas-dot-grid`).  
**Product truth:** `PRODUCT.md`.  
**Surface:** Dashboard Operate (项目 / 资产 / 画布).
