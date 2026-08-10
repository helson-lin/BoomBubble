/**
 * Built-in Creative Skill examples for the Dashboard editor.
 * These are declarative knowledge packs — not executable plugins.
 */
import {
  emptyCreativeSkillManifest,
  type CreativeSkillManifestV1,
} from "@/lib/api"

export type SkillExampleId =
  | "blank"
  | "neo-chinese-tvc"
  | "product-vertical-ad"
  | "storyboard-director"
  | "safe-copy"

export type SkillExample = {
  id: SkillExampleId
  /** Short card title */
  title: string
  /** One-line pitch */
  blurb: string
  /** Tags shown on the card */
  tags: string[]
  /** Full draft manifest used when creating from this example */
  manifest: CreativeSkillManifestV1
}

/** How-to bullets shown in the Skill management page. */
export const SKILL_WRITING_GUIDE: {
  title: string
  body: string
}[] = [
  {
    title: "Skill 是什么",
    body: "声明式创作方法与约束：告诉 Agent 怎样做得更专业。它不执行代码、不定义固定流水线，也不能绕过平台权限与费用规则。",
  },
  {
    title: "先写清楚「方法」",
    body: "在「说明与约束」里写：目标受众、镜头/节奏、必须保留的事实、禁用表达。用短句和可检查的规则，避免空泛形容词堆砌。",
  },
  {
    title: "补场景与示例请求",
    body: "适用场景帮助你之后搜索；示例请求模拟用户会怎么说，便于校验摘要是否覆盖关键约束。",
  },
  {
    title: "收紧能力与节点",
    body: "只打开本方法真正需要的能力与节点类型。收得越窄，Agent 越不容易跑偏；需要生图/生视频时务必保留「执行节点」。",
  },
  {
    title: "风格要显式选择",
    body: "「不锁定」= 不强制视觉一致性；「建议风格」= 提示；「锁定风格」= 用户明确要风格锁时才会生成可审计 styleLock，且必须填写 Style Bible。",
  },
  {
    title: "成本只能更严",
    body: "最大媒体任务数与确认阈值只能比服务器更严格。默认 1 任务、0 元起确认最安全；发布前用「校验预览」确认 will_execute=false。",
  },
  {
    title: "封面图必填",
    body: "每个 Skill 必须上传一张封面图，用于列表识别与展示。未设置封面时无法通过校验或发布。",
  },
  {
    title: "发布后才可绑定",
    body: "草稿不能在会话里使用。发布后会得到固定版本号；新版本不会静默升级已绑定会话，需重新选择。",
  },
]

const BASE_CAPS = emptyCreativeSkillManifest().allowed_capabilities
const MEDIA_NODES: CreativeSkillManifestV1["allowed_node_kinds"] = [
  "gen_image",
  "gen_video",
  "text",
  "tts",
]

export const SKILL_EXAMPLES: SkillExample[] = [
  {
    id: "neo-chinese-tvc",
    title: "新中式美学 TVC",
    blurb: "品牌短片：留白、材质、克制运镜；锁定东方色盘。",
    tags: ["品牌", "竖屏", "风格锁"],
    manifest: {
      schema_version: 1,
      name: "新中式美学 TVC",
      description: "面向品牌短片的新中式美术与镜头方法。强调真实商品结构，不虚构功效。",
      triggers: ["新中式广告", "东方美学品牌片", "国风产品片"],
      example_requests: [
        "为这款香水制作 15 秒竖屏品牌片",
        "用新中式风格拍一支护手霜氛围广告，突出质感",
      ],
      instructions: [
        "角色：品牌短片导演，优先画面气质与商品真实感。",
        "流程建议：先确认商品主体与卖点事实 → 生 1～2 张关键静帧 → 再出短视频；不要一口气堆大量镜头。",
        "美术：低饱和朱砂、墨黑、宣纸肌理；柔和侧逆光；留白与负空间；避免廉价金色粒子与堆叠滤镜。",
        "镜头：前三秒建立产品与场景关系；运镜缓慢、落点明确；少用晃动与急推。",
        "文案与配音：克制、短句；不编造未提供的功效、成分或背书。",
        "若用户未给参考图，先基于描述构图，并在回复中说明假设。",
      ].join("\n"),
      allowed_capabilities: [...BASE_CAPS],
      allowed_node_kinds: [...MEDIA_NODES],
      defaults: {
        aspect_ratio: "9:16",
        video_resolution: "1080p",
        duration_sec: 5,
      },
      style: {
        mode: "locked",
        style_bible:
          "低饱和朱砂、墨黑、宣纸肌理；柔和侧逆光；东方留白构图；真实材质微距与环境呼应。",
        prompt_rules: [
          "保留真实商品结构与比例",
          "构图避免过度堆叠与杂乱道具",
          "光比柔和，层次清晰",
        ],
        negative_rules: [
          "禁止虚构品牌 Logo 或未授权标识",
          "避免廉价金色粒子与过度锐化",
          "不要西方奇幻殿堂式堆金",
        ],
      },
      shot_rules: [
        "前三秒建立产品与场景关系",
        "运镜缓慢且有明确落点",
        "优先中近景与材质细节，少用空镜堆时长",
      ],
      reference_asset_ids: [],
      cost_policy: { max_media_tasks: 3, confirmation_cny: 4 },
    },
  },
  {
    id: "product-vertical-ad",
    title: "电商竖屏卖点片",
    blurb: "3～5 镜说清卖点：主图 → 细节 → CTA，控制成本。",
    tags: ["电商", "转化", "省费用"],
    manifest: {
      schema_version: 1,
      name: "电商竖屏卖点片",
      description: "适合单品推广的短竖屏结构：主视觉、卖点细节、行动号召。默认收紧媒体次数。",
      triggers: ["电商广告", "商品竖屏", "卖点短视频"],
      example_requests: [
        "根据这张主图做 5 秒竖屏卖点视频，突出防水",
        "出一张白底主图和一段 9:16 开箱细节视频",
      ],
      instructions: [
        "角色：电商广告编导，目标是说清「是什么 + 一个核心卖点 + 怎么行动」。",
        "默认结构：① 主视觉/开箱 ② 功能或材质细节 ③ 收尾 CTA（文案或字幕）。",
        "事实边界：只用用户提供的卖点与素材；禁止夸大「全网第一」「医疗级」等无依据表述。",
        "画面：主体居中清晰、背景干净；优先 9:16；细节镜用近景。",
        "成本：本轮尽量 1～2 个媒体任务；先图后视频；确认费用后再扩量。",
        "若信息不足，先用追问补：品类、核心卖点、禁止词、目标平台。",
      ].join("\n"),
      allowed_capabilities: [...BASE_CAPS],
      allowed_node_kinds: ["gen_image", "gen_video", "text", "subtitle"],
      defaults: {
        aspect_ratio: "9:16",
        video_resolution: "720p",
        duration_sec: 5,
      },
      style: {
        mode: "suggested",
        style_bible: "干净商业棚拍感：柔和均匀光、浅景深、商品主体突出、背景极简。",
        prompt_rules: ["主体清晰可读", "卖点可用简短字幕强调一次"],
        negative_rules: ["禁止虚假认证与绝对化承诺", "避免杂乱货架背景"],
      },
      shot_rules: [
        "第 1 镜：完整产品出镜",
        "第 2 镜：一个可验证的细节卖点",
        "收尾：简短 CTA，不堆多卖点",
      ],
      reference_asset_ids: [],
      cost_policy: { max_media_tasks: 2, confirmation_cny: 2 },
    },
  },
  {
    id: "storyboard-director",
    title: "短剧分镜导演",
    blurb: "先文本分镜与镜头表，再按镜生成画面；连续性优先。",
    tags: ["短剧", "分镜", "连续性"],
    manifest: {
      schema_version: 1,
      name: "短剧分镜导演",
      description: "章节式分镜方法：先写镜头表与对白，再按镜出图/出视频，强调角色与场景连续。",
      triggers: ["短剧分镜", "漫剧镜头", "章节分镜"],
      example_requests: [
        "把这段对白拆成 6 个竖屏分镜，并生成第 1～2 镜关键帧",
        "续写下一场：角色从雨夜街道回到公寓，保持同一造型",
      ],
      instructions: [
        "角色：分镜导演。先结构化再生成，不要无分镜直接海量出片。",
        "输出顺序：① 场次目标 ② 镜头表（镜号/景别/动作/对白或 OS）③ 再创建节点生成。",
        "连续性：角色外貌、服装、场景主光、时间线必须前后一致；变更需明确标注。",
        "镜头语言：景别变化有目的；对话优先正反打或过肩；闪回要有视觉标记。",
        "对白格式：角色名：台词；旁白用 OS/VO 标明。",
        "生成策略：优先关键帧图验证造型，再短视频；单轮媒体任务保持克制。",
      ].join("\n"),
      allowed_capabilities: [...BASE_CAPS],
      allowed_node_kinds: ["text", "gen_image", "gen_video", "tts", "subtitle"],
      defaults: {
        aspect_ratio: "9:16",
        video_resolution: "720p",
        duration_sec: 5,
      },
      style: {
        mode: "suggested",
        style_bible: "电影感写实光影；统一角色造型与色温；竖屏构图留出字幕安全区。",
        prompt_rules: [
          "每镜写清景别与动作",
          "角色外貌关键词在相关镜中复用",
        ],
        negative_rules: ["禁止无故更换主角脸型或服装", "避免镜头之间时空跳跃无交代"],
      },
      shot_rules: [
        "先文本镜头表，后媒体生成",
        "相邻镜保留至少一个连续元素（角色/场景/道具）",
        "对话镜与动作镜比例按剧情需要，不平均堆砌",
      ],
      reference_asset_ids: [],
      cost_policy: { max_media_tasks: 3, confirmation_cny: 3 },
    },
  },
  {
    id: "safe-copy",
    title: "品牌安全文案",
    blurb: "只改文本与字幕：卖点、禁用词、合规口吻；几乎不耗媒体。",
    tags: ["文案", "合规", "低成本"],
    manifest: {
      schema_version: 1,
      name: "品牌安全文案",
      description: "面向广告与短视频脚本的文案规范：事实核查、禁用词、语气统一。默认不开放媒体生成。",
      triggers: ["广告文案", "脚本润色", "合规改写"],
      example_requests: [
        "把这段卖点改成 15 秒口播，去掉绝对化用语",
        "为竖屏视频写 3 条字幕版 CTA，语气专业克制",
      ],
      instructions: [
        "角色：品牌文案与合规校对。优先准确，其次节奏。",
        "流程：理解商品事实 → 列出可用卖点 → 写短脚本/字幕 → 自检禁用词。",
        "禁用：无依据的第一、最好、治愈、药到病除、100% 有效等绝对化与医疗暗示。",
        "结构：钩子（1 句）→ 卖点（1～2 点）→ 证据或场景 → CTA。",
        "除非用户明确要求，不要创建图片或视频节点；用文本节点交付。",
        "不确定的功效写成「用户表述」或请用户确认，不要脑补。",
      ].join("\n"),
      allowed_capabilities: [
        "canvas.graph.inspect",
        "canvas.node.create",
        "canvas.node.update",
        "canvas.edge.connect",
        "canvas.node.execute",
      ],
      allowed_node_kinds: ["text", "subtitle"],
      defaults: {},
      style: {
        mode: "none",
        style_bible: "",
        prompt_rules: [],
        negative_rules: ["禁止绝对化承诺", "禁止未证实的医疗/功效表述"],
      },
      shot_rules: ["口播控制在可读时长内", "字幕一行不超过 14 个汉字为宜"],
      reference_asset_ids: [],
      cost_policy: { max_media_tasks: 1, confirmation_cny: 0 },
    },
  },
]

export function getSkillExample(id: SkillExampleId): SkillExample | undefined {
  return SKILL_EXAMPLES.find((item) => item.id === id)
}

/** Shallow-safe clone for creating independent drafts. */
export function cloneSkillExampleManifest(
  example: SkillExample,
): CreativeSkillManifestV1 {
  return structuredClone(example.manifest)
}
