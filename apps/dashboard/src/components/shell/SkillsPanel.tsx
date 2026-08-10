import { useCallback, useEffect, useMemo, useState } from "react"
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Copy,
  Loader2,
  Plus,
  Power,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  X,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import {
  createCreativeSkill,
  deleteCreativeSkill,
  disableCreativeSkill,
  duplicateCreativeSkill,
  emptyCreativeSkillManifest,
  getCreativeSkill,
  listCreativeSkills,
  publishCreativeSkill,
  updateCreativeSkillDraft,
  validateCreativeSkill,
  type AssetItem,
  type CreativeSkillCapabilityId,
  type CreativeSkillDetail,
  type CreativeSkillManifestV1,
  type CreativeSkillNodeKind,
  type CreativeSkillSummary,
  type CreativeSkillValidationResponse,
} from "@/lib/api"
import {
  SKILL_EXAMPLES,
  SKILL_WRITING_GUIDE,
  cloneSkillExampleManifest,
  type SkillExample,
} from "@/lib/skillExamples"
import { cn } from "@/lib/utils"

const CAPABILITY_OPTIONS: { id: CreativeSkillCapabilityId; label: string }[] = [
  { id: "canvas.graph.inspect", label: "查询画布" },
  { id: "canvas.node.create", label: "添加节点" },
  { id: "canvas.node.update", label: "更新节点" },
  { id: "canvas.edge.connect", label: "连线" },
  { id: "canvas.node.delete", label: "删除节点" },
  { id: "canvas.edge.disconnect", label: "断开连线" },
  { id: "canvas.node.execute", label: "执行节点" },
  { id: "canvas.media.inspect", label: "检查媒体" },
  { id: "canvas.graph.initialize", label: "初始化画布" },
  { id: "canvas.revision.restore", label: "恢复版本" },
]

const NODE_KIND_OPTIONS: { id: CreativeSkillNodeKind; label: string }[] = [
  { id: "gen_image", label: "生图" },
  { id: "gen_video", label: "生视频" },
  { id: "text", label: "文本" },
  { id: "tts", label: "配音" },
  { id: "subtitle", label: "字幕" },
  { id: "bgm", label: "BGM" },
  { id: "timeline", label: "时间线" },
  { id: "remove_background", label: "抠图" },
  { id: "outpaint", label: "扩图" },
  { id: "upscale", label: "超分" },
  { id: "inpaint", label: "局部重绘" },
]

function statusLabel(status: CreativeSkillSummary["status"]) {
  if (status === "active") return "已发布"
  if (status === "disabled") return "已禁用"
  return "草稿"
}

function statusVariant(
  status: CreativeSkillSummary["status"],
): "default" | "secondary" | "warning" {
  if (status === "active") return "default"
  if (status === "disabled") return "warning"
  return "secondary"
}

function linesToList(value: string): string[] {
  return value
    .split("\n")
    .map((item) => item.trim())
    .filter(Boolean)
}

function listToLines(value: string[] | undefined): string {
  return (value || []).join("\n")
}

function toggleListItem<T extends string>(list: T[], item: T): T[] {
  return list.includes(item) ? list.filter((value) => value !== item) : [...list, item]
}

export function SkillsPanel({
  assets = [],
}: {
  /** Current user's authorized assets for reference selection. */
  assets?: AssetItem[]
}) {
  const [skills, setSkills] = useState<CreativeSkillSummary[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [query, setQuery] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [editor, setEditor] = useState<CreativeSkillDetail | null>(null)
  const [draft, setDraft] = useState<CreativeSkillManifestV1 | null>(null)
  const [validation, setValidation] =
    useState<CreativeSkillValidationResponse | null>(null)
  const [editorBusy, setEditorBusy] = useState(false)
  const [editorError, setEditorError] = useState<string | null>(null)
  const [editorNotice, setEditorNotice] = useState<string | null>(null)

  const imageAssets = useMemo(
    () => assets.filter((item) => item.kind === "image" && item.id),
    [assets],
  )

  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await listCreativeSkills({
        q: query.trim() || undefined,
        limit: 100,
      })
      setSkills(result.skills)
      setTotal(result.total)
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载 Skill 失败")
    } finally {
      setLoading(false)
    }
  }, [query])

  useEffect(() => {
    void refresh()
  }, [refresh])

  async function openEditor(skillId: string) {
    setEditorBusy(true)
    setEditorError(null)
    setEditorNotice(null)
    setValidation(null)
    try {
      const detail = await getCreativeSkill(skillId)
      setEditor(detail)
      setDraft(structuredClone(detail.draft_manifest))
    } catch (err) {
      setError(err instanceof Error ? err.message : "读取 Skill 失败")
    } finally {
      setEditorBusy(false)
    }
  }

  async function handleCreate(manifest?: CreativeSkillManifestV1, notice?: string) {
    setBusyId("create")
    setError(null)
    try {
      const detail = await createCreativeSkill({
        manifest:
          manifest || emptyCreativeSkillManifest(`Skill ${skills.length + 1}`),
      })
      await refresh()
      setEditor(detail)
      setDraft(structuredClone(detail.draft_manifest))
      setValidation(null)
      setEditorNotice(
        notice || "已创建草稿。可参考示例改写，保存后校验并发布。",
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : "创建失败")
    } finally {
      setBusyId(null)
    }
  }

  async function handleCreateFromExample(example: SkillExample) {
    await handleCreate(
      cloneSkillExampleManifest(example),
      `已从示例「${example.title}」创建草稿。请按你的品牌/素材改写后校验并发布。`,
    )
  }

  function applyExampleToDraft(example: SkillExample) {
    if (!editor) return
    if (
      draft &&
      (draft.instructions !== emptyCreativeSkillManifest().instructions ||
        (draft.name && !draft.name.startsWith("Skill ")))
    ) {
      const ok = window.confirm(
        `用示例「${example.title}」覆盖当前草稿内容？未保存的修改会丢失。`,
      )
      if (!ok) return
    }
    const next = cloneSkillExampleManifest(example)
    // Keep any already-selected reference assets the user may have picked.
    next.reference_asset_ids = draft?.reference_asset_ids || []
    setDraft(next)
    setValidation(null)
    setEditorNotice(
      `已套用示例「${example.title}」。修改后请保存草稿并校验。`,
    )
  }

  async function handleSaveDraft() {
    if (!editor || !draft) return
    setEditorBusy(true)
    setEditorError(null)
    setEditorNotice(null)
    try {
      const detail = await updateCreativeSkillDraft(editor.id, {
        expected_draft_revision: editor.draft_revision,
        manifest: {
          ...draft,
          schema_version: 1,
          name: draft.name.trim() || "未命名 Skill",
          instructions: draft.instructions.trim() || "（请填写创作方法）",
          allowed_capabilities: draft.allowed_capabilities || [],
          allowed_node_kinds: draft.allowed_node_kinds || [],
          reference_asset_ids: draft.reference_asset_ids || [],
          cost_policy: draft.cost_policy || {
            max_media_tasks: 1,
            confirmation_cny: 0,
          },
        },
        cover_asset_id: editor.cover_asset_id,
      })
      setEditor(detail)
      setDraft(structuredClone(detail.draft_manifest))
      setEditorNotice("草稿已保存。")
      await refresh()
    } catch (err) {
      setEditorError(err instanceof Error ? err.message : "保存失败")
    } finally {
      setEditorBusy(false)
    }
  }

  async function handleValidate() {
    if (!editor) return
    // Persist latest edits before server-side validation.
    await handleSaveDraft()
    setEditorBusy(true)
    setEditorError(null)
    try {
      const result = await validateCreativeSkill(editor.id)
      setValidation(result)
      setEditorNotice(
        result.valid ? "校验通过，可发布。" : "校验未通过，请处理错误项。",
      )
    } catch (err) {
      setEditorError(err instanceof Error ? err.message : "校验失败")
    } finally {
      setEditorBusy(false)
    }
  }

  async function handlePublish() {
    if (!editor) return
    await handleSaveDraft()
    setEditorBusy(true)
    setEditorError(null)
    try {
      const latest = await getCreativeSkill(editor.id)
      const version = await publishCreativeSkill(
        editor.id,
        latest.draft_revision,
      )
      const detail = await getCreativeSkill(editor.id)
      setEditor(detail)
      setDraft(structuredClone(detail.draft_manifest))
      setEditorNotice(`已发布 v${version.version}。`)
      await refresh()
    } catch (err) {
      setEditorError(err instanceof Error ? err.message : "发布失败")
    } finally {
      setEditorBusy(false)
    }
  }

  async function handleDuplicate(skillId: string) {
    setBusyId(skillId)
    try {
      const detail = await duplicateCreativeSkill(skillId)
      await refresh()
      setEditor(detail)
      setDraft(structuredClone(detail.draft_manifest))
      setEditorNotice("已复制为新草稿。")
    } catch (err) {
      setError(err instanceof Error ? err.message : "复制失败")
    } finally {
      setBusyId(null)
    }
  }

  async function handleDisable(skillId: string) {
    setBusyId(skillId)
    try {
      await disableCreativeSkill(skillId)
      await refresh()
      if (editor?.id === skillId) {
        const detail = await getCreativeSkill(skillId)
        setEditor(detail)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "禁用失败")
    } finally {
      setBusyId(null)
    }
  }

  async function handleDelete(skillId: string) {
    if (!window.confirm("确定软删除该 Skill？历史版本会保留，但无法再绑定。")) {
      return
    }
    setBusyId(skillId)
    try {
      await deleteCreativeSkill(skillId)
      if (editor?.id === skillId) {
        setEditor(null)
        setDraft(null)
        setValidation(null)
      }
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除失败")
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-center justify-between gap-3 border-b border-white/8 px-4 py-3">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <Sparkles className="size-4 text-primary" />
            我的 Skill
          </h2>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            私有创作方法 · 声明式约束 · 共 {total} 个
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => void refresh()}
            disabled={loading}
          >
            <RefreshCw className={cn("size-3.5", loading && "animate-spin")} />
            刷新
          </Button>
          <Button
            type="button"
            size="sm"
            onClick={() => void handleCreate()}
            disabled={busyId === "create"}
          >
            {busyId === "create" ? (
              <Loader2 className="size-3.5 animate-spin" />
            ) : (
              <Plus className="size-3.5" />
            )}
            新建
          </Button>
        </div>
      </div>

      <div className="flex min-h-0 flex-1">
        <div className="flex w-[min(360px,40%)] shrink-0 flex-col border-r border-white/8">
          <div className="border-b border-white/8 p-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="搜索名称或描述"
                className="h-8 pl-8 text-xs"
              />
            </div>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto p-2">
            {loading && skills.length === 0 ? (
              <div className="flex h-28 items-center justify-center text-xs text-muted-foreground">
                <Loader2 className="mr-2 size-3.5 animate-spin" />
                加载中…
              </div>
            ) : skills.length === 0 ? (
              <div className="flex min-h-40 flex-col items-center justify-center gap-2 px-4 text-center">
                <Sparkles className="size-6 text-muted-foreground/50" />
                <p className="text-sm font-medium">还没有 Skill</p>
                <p className="text-[11px] text-muted-foreground">
                  从右侧示例一键创建，或从空白草稿开始写你的创作方法。
                </p>
                <Button size="sm" onClick={() => void handleCreate()}>
                  <Plus className="size-3.5" />
                  空白草稿
                </Button>
              </div>
            ) : (
              <ul className="space-y-1.5">
                {skills.map((skill) => {
                  const active = editor?.id === skill.id
                  return (
                    <li key={skill.id}>
                      <button
                        type="button"
                        onClick={() => void openEditor(skill.id)}
                        className={cn(
                          "w-full rounded-lg border px-3 py-2.5 text-left transition",
                          active
                            ? "border-primary/45 bg-primary/10"
                            : "border-white/8 bg-white/[0.02] hover:border-white/15 hover:bg-white/[0.04]",
                        )}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <span className="truncate text-[13px] font-medium">
                            {skill.name}
                          </span>
                          <Badge
                            variant={statusVariant(skill.status)}
                            className="shrink-0 px-1.5 py-0 text-[9px]"
                          >
                            {statusLabel(skill.status)}
                          </Badge>
                        </div>
                        <p className="mt-1 line-clamp-2 text-[11px] text-muted-foreground">
                          {skill.description || "无描述"}
                        </p>
                        <p className="mt-1.5 text-[10px] text-muted-foreground/80">
                          v{skill.current_version} · 草稿 r{skill.draft_revision}
                          {skill.reference_asset_count > 0
                            ? ` · 素材 ${skill.reference_asset_count}`
                            : ""}
                        </p>
                      </button>
                      <div className="mt-1 flex flex-wrap gap-1 px-1">
                        <button
                          type="button"
                          className="rounded px-1.5 py-0.5 text-[10px] text-muted-foreground hover:bg-white/8 hover:text-foreground"
                          disabled={busyId === skill.id}
                          onClick={() => void handleDuplicate(skill.id)}
                        >
                          <Copy className="mr-0.5 inline size-3" />
                          复制
                        </button>
                        {skill.status === "active" && (
                          <button
                            type="button"
                            className="rounded px-1.5 py-0.5 text-[10px] text-muted-foreground hover:bg-white/8 hover:text-foreground"
                            disabled={busyId === skill.id}
                            onClick={() => void handleDisable(skill.id)}
                          >
                            <Power className="mr-0.5 inline size-3" />
                            禁用
                          </button>
                        )}
                        <button
                          type="button"
                          className="rounded px-1.5 py-0.5 text-[10px] text-destructive/80 hover:bg-destructive/10"
                          disabled={busyId === skill.id}
                          onClick={() => void handleDelete(skill.id)}
                        >
                          <Trash2 className="mr-0.5 inline size-3" />
                          删除
                        </button>
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>
          {error && (
            <p className="border-t border-white/8 px-3 py-2 text-[11px] text-destructive">
              {error}
            </p>
          )}
        </div>

        <div className="min-w-0 flex-1 overflow-y-auto">
          {!draft || !editor ? (
            <SkillOnboarding
              creating={busyId === "create"}
              onCreateBlank={() => void handleCreate()}
              onCreateFromExample={(example) =>
                void handleCreateFromExample(example)
              }
            />
          ) : (
            <div className="space-y-4 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold">{draft.name || "未命名"}</h3>
                  <p className="text-[11px] text-muted-foreground">
                    草稿修订 r{editor.draft_revision}
                    {editor.current_version > 0
                      ? ` · 当前发布 v${editor.current_version}`
                      : " · 尚未发布"}
                  </p>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={editorBusy}
                    onClick={() => void handleSaveDraft()}
                  >
                    保存草稿
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={editorBusy}
                    onClick={() => void handleValidate()}
                  >
                    校验预览
                  </Button>
                  <Button
                    size="sm"
                    disabled={editorBusy}
                    onClick={() => void handlePublish()}
                  >
                    发布版本
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      setEditor(null)
                      setDraft(null)
                      setValidation(null)
                    }}
                  >
                    <X className="size-3.5" />
                    关闭
                  </Button>
                </div>
              </div>

              <SkillExampleStrip
                disabled={editorBusy || busyId === "create"}
                onApply={applyExampleToDraft}
              />

              {(editorError || editorNotice) && (
                <p
                  className={cn(
                    "rounded-md border px-3 py-2 text-[12px]",
                    editorError
                      ? "border-destructive/30 bg-destructive/10 text-destructive"
                      : "border-primary/25 bg-primary/10 text-foreground/90",
                  )}
                >
                  {editorError || editorNotice}
                </p>
              )}

              <section className="space-y-2 rounded-lg border border-white/8 p-3">
                <h4 className="text-[12px] font-medium">基础信息</h4>
                <label className="block text-[11px] text-muted-foreground">
                  名称
                  <span className="ml-1 text-muted-foreground/70">
                    · 短、可辨认，如「新中式美学 TVC」
                  </span>
                  <Input
                    className="mt-1 h-8 text-xs"
                    value={draft.name}
                    onChange={(event) =>
                      setDraft({ ...draft, name: event.target.value })
                    }
                  />
                </label>
                <label className="block text-[11px] text-muted-foreground">
                  描述
                  <span className="ml-1 text-muted-foreground/70">
                    · 一句话说明适用谁、解决什么
                  </span>
                  <Textarea
                    className="mt-1 min-h-16 text-xs"
                    value={draft.description || ""}
                    onChange={(event) =>
                      setDraft({ ...draft, description: event.target.value })
                    }
                  />
                </label>
                <label className="block text-[11px] text-muted-foreground">
                  适用场景（每行一条）
                  <span className="ml-1 text-muted-foreground/70">
                    · 搜索关键词，如「电商广告」
                  </span>
                  <Textarea
                    className="mt-1 min-h-16 text-xs"
                    value={listToLines(draft.triggers)}
                    onChange={(event) =>
                      setDraft({
                        ...draft,
                        triggers: linesToList(event.target.value),
                      })
                    }
                  />
                </label>
                <label className="block text-[11px] text-muted-foreground">
                  示例请求（每行一条）
                  <span className="ml-1 text-muted-foreground/70">
                    · 用户会怎么说，便于你自检约束是否完整
                  </span>
                  <Textarea
                    className="mt-1 min-h-16 text-xs"
                    value={listToLines(draft.example_requests)}
                    onChange={(event) =>
                      setDraft({
                        ...draft,
                        example_requests: linesToList(event.target.value),
                      })
                    }
                  />
                </label>
              </section>

              <section className="space-y-2 rounded-lg border border-white/8 p-3">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h4 className="text-[12px] font-medium">创作方法</h4>
                  <p className="text-[10px] text-muted-foreground">
                    建议结构：角色 → 流程 → 事实边界 → 镜头/文案规则 → 成本策略
                  </p>
                </div>
                <label className="block text-[11px] text-muted-foreground">
                  说明与约束
                  <span className="ml-1 text-muted-foreground/70">
                    · 核心字段，运行时会压缩进 Agent（约 3000 字上限）
                  </span>
                  <Textarea
                    className="mt-1 min-h-28 text-xs"
                    value={draft.instructions}
                    onChange={(event) =>
                      setDraft({ ...draft, instructions: event.target.value })
                    }
                    placeholder={
                      "例：\n角色：品牌短片导演…\n流程：先静帧再短视频…\n禁止：虚构功效、未授权 Logo…"
                    }
                  />
                </label>
                <label className="block text-[11px] text-muted-foreground">
                  镜头规则（每行一条）
                  <span className="ml-1 text-muted-foreground/70">
                    · 可检查的短规则，避免空泛形容词
                  </span>
                  <Textarea
                    className="mt-1 min-h-16 text-xs"
                    value={listToLines(draft.shot_rules)}
                    onChange={(event) =>
                      setDraft({
                        ...draft,
                        shot_rules: linesToList(event.target.value),
                      })
                    }
                    placeholder={"前三秒建立产品与场景关系\n运镜缓慢且有明确落点"}
                  />
                </label>
              </section>

              <section className="space-y-2 rounded-lg border border-white/8 p-3">
                <h4 className="text-[12px] font-medium">能力与节点</h4>
                <div className="flex flex-wrap gap-1.5">
                  {CAPABILITY_OPTIONS.map((item) => {
                    const on = (draft.allowed_capabilities || []).includes(item.id)
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() =>
                          setDraft({
                            ...draft,
                            allowed_capabilities: toggleListItem(
                              draft.allowed_capabilities || [],
                              item.id,
                            ),
                          })
                        }
                        className={cn(
                          "rounded-md border px-2 py-1 text-[10px] transition",
                          on
                            ? "border-primary/40 bg-primary/15 text-foreground"
                            : "border-white/10 text-muted-foreground hover:border-white/20",
                        )}
                      >
                        {item.label}
                      </button>
                    )
                  })}
                </div>
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {NODE_KIND_OPTIONS.map((item) => {
                    const on = (draft.allowed_node_kinds || []).includes(item.id)
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() =>
                          setDraft({
                            ...draft,
                            allowed_node_kinds: toggleListItem(
                              draft.allowed_node_kinds || [],
                              item.id,
                            ),
                          })
                        }
                        className={cn(
                          "rounded-md border px-2 py-1 text-[10px] transition",
                          on
                            ? "border-primary/40 bg-primary/15 text-foreground"
                            : "border-white/10 text-muted-foreground hover:border-white/20",
                        )}
                      >
                        {item.label}
                      </button>
                    )
                  })}
                </div>
              </section>

              <section className="space-y-2 rounded-lg border border-white/8 p-3">
                <h4 className="text-[12px] font-medium">风格</h4>
                <div className="flex flex-wrap gap-1.5">
                  {(["none", "suggested", "locked"] as const).map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() =>
                        setDraft({
                          ...draft,
                          style: {
                            mode,
                            style_bible: draft.style?.style_bible || "",
                            prompt_rules: draft.style?.prompt_rules || [],
                            negative_rules: draft.style?.negative_rules || [],
                          },
                        })
                      }
                      className={cn(
                        "rounded-md border px-2 py-1 text-[10px]",
                        (draft.style?.mode || "none") === mode
                          ? "border-primary/40 bg-primary/15"
                          : "border-white/10 text-muted-foreground",
                      )}
                    >
                      {mode === "none"
                        ? "不锁定"
                        : mode === "suggested"
                          ? "建议风格"
                          : "锁定风格"}
                    </button>
                  ))}
                </div>
                <label className="block text-[11px] text-muted-foreground">
                  Style Bible
                  <Textarea
                    className="mt-1 min-h-16 text-xs"
                    value={draft.style?.style_bible || ""}
                    onChange={(event) =>
                      setDraft({
                        ...draft,
                        style: {
                          mode: draft.style?.mode || "none",
                          style_bible: event.target.value,
                          prompt_rules: draft.style?.prompt_rules || [],
                          negative_rules: draft.style?.negative_rules || [],
                        },
                      })
                    }
                  />
                </label>
                <label className="block text-[11px] text-muted-foreground">
                  提示词规则（每行一条）
                  <Textarea
                    className="mt-1 min-h-14 text-xs"
                    value={listToLines(draft.style?.prompt_rules)}
                    onChange={(event) =>
                      setDraft({
                        ...draft,
                        style: {
                          mode: draft.style?.mode || "none",
                          style_bible: draft.style?.style_bible || "",
                          prompt_rules: linesToList(event.target.value),
                          negative_rules: draft.style?.negative_rules || [],
                        },
                      })
                    }
                  />
                </label>
                <label className="block text-[11px] text-muted-foreground">
                  禁用规则（每行一条）
                  <Textarea
                    className="mt-1 min-h-14 text-xs"
                    value={listToLines(draft.style?.negative_rules)}
                    onChange={(event) =>
                      setDraft({
                        ...draft,
                        style: {
                          mode: draft.style?.mode || "none",
                          style_bible: draft.style?.style_bible || "",
                          prompt_rules: draft.style?.prompt_rules || [],
                          negative_rules: linesToList(event.target.value),
                        },
                      })
                    }
                  />
                </label>
              </section>

              <section className="space-y-2 rounded-lg border border-white/8 p-3">
                <h4 className="text-[12px] font-medium">参考素材</h4>
                <p className="text-[11px] text-muted-foreground">
                  只能选择当前有权的资产；运行时会重新鉴权。
                </p>
                {imageAssets.length === 0 ? (
                  <p className="text-[11px] text-muted-foreground">
                    暂无可用图片资产，请先在资产库上传。
                  </p>
                ) : (
                  <div className="flex max-h-40 flex-wrap gap-1.5 overflow-y-auto">
                    {imageAssets.map((asset) => {
                      const id = String(asset.id)
                      const on = (draft.reference_asset_ids || []).includes(id)
                      return (
                        <button
                          key={id}
                          type="button"
                          title={asset.name}
                          onClick={() =>
                            setDraft({
                              ...draft,
                              reference_asset_ids: toggleListItem(
                                draft.reference_asset_ids || [],
                                id,
                              ),
                            })
                          }
                          className={cn(
                            "max-w-[140px] truncate rounded-md border px-2 py-1 text-[10px]",
                            on
                              ? "border-primary/40 bg-primary/15"
                              : "border-white/10 text-muted-foreground",
                          )}
                        >
                          {asset.name || id.slice(0, 8)}
                        </button>
                      )
                    })}
                  </div>
                )}
              </section>

              <section className="space-y-2 rounded-lg border border-white/8 p-3">
                <h4 className="text-[12px] font-medium">成本策略（只能更严）</h4>
                <div className="grid grid-cols-2 gap-2">
                  <label className="text-[11px] text-muted-foreground">
                    最大媒体任务数
                    <Input
                      type="number"
                      min={1}
                      max={20}
                      className="mt-1 h-8 text-xs"
                      value={draft.cost_policy?.max_media_tasks ?? 1}
                      onChange={(event) =>
                        setDraft({
                          ...draft,
                          cost_policy: {
                            max_media_tasks: Number(event.target.value) || 1,
                            confirmation_cny:
                              draft.cost_policy?.confirmation_cny ?? 0,
                          },
                        })
                      }
                    />
                  </label>
                  <label className="text-[11px] text-muted-foreground">
                    确认阈值（元）
                    <Input
                      type="number"
                      min={0}
                      step={0.1}
                      className="mt-1 h-8 text-xs"
                      value={draft.cost_policy?.confirmation_cny ?? 0}
                      onChange={(event) =>
                        setDraft({
                          ...draft,
                          cost_policy: {
                            max_media_tasks:
                              draft.cost_policy?.max_media_tasks ?? 1,
                            confirmation_cny: Number(event.target.value) || 0,
                          },
                        })
                      }
                    />
                  </label>
                </div>
              </section>

              <section className="space-y-2 rounded-lg border border-white/8 p-3">
                <h4 className="text-[12px] font-medium">校验面板</h4>
                <p className="text-[11px] text-muted-foreground">
                  零费用纯校验：不调用 LLM、不创建媒体任务。
                </p>
                {!validation ? (
                  <p className="text-[11px] text-muted-foreground">
                    点击「校验预览」查看错误、警告与上下文摘要。
                  </p>
                ) : (
                  <div className="space-y-2">
                    <div className="flex flex-wrap items-center gap-2 text-[11px]">
                      {validation.valid ? (
                        <span className="inline-flex items-center gap-1 text-[color:var(--success)]">
                          <CheckCircle2 className="size-3.5" />
                          通过
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-destructive">
                          <AlertTriangle className="size-3.5" />
                          未通过
                        </span>
                      )}
                      <span className="text-muted-foreground">
                        上下文 {validation.context_character_count} 字 · 约{" "}
                        {validation.estimated_context_tokens} tokens · 素材{" "}
                        {validation.reference_asset_count}
                      </span>
                      <span className="text-muted-foreground">
                        will_execute={String(validation.will_execute)} ·
                        media_tasks={validation.media_tasks_created}
                      </span>
                    </div>
                    {validation.issues.length > 0 && (
                      <ul className="space-y-1">
                        {validation.issues.map((issue, index) => (
                          <li
                            key={`${issue.code}-${index}`}
                            className={cn(
                              "rounded-md border px-2 py-1.5 text-[11px]",
                              issue.level === "error"
                                ? "border-destructive/30 bg-destructive/10 text-destructive"
                                : "border-white/10 bg-white/[0.03] text-muted-foreground",
                            )}
                          >
                            <span className="font-medium">
                              [{issue.level}] {issue.code}
                            </span>
                            <span className="text-muted-foreground">
                              {" "}
                              · {issue.path}
                            </span>
                            <p className="mt-0.5">{issue.message}</p>
                          </li>
                        ))}
                      </ul>
                    )}
                    <pre className="max-h-40 overflow-auto rounded-md border border-white/8 bg-black/30 p-2 text-[10px] leading-relaxed text-muted-foreground">
                      {validation.context_summary}
                    </pre>
                  </div>
                )}
              </section>

              {editor.versions.length > 0 && (
                <section className="space-y-1 rounded-lg border border-white/8 p-3">
                  <h4 className="text-[12px] font-medium">已发布版本</h4>
                  <ul className="space-y-1 text-[11px] text-muted-foreground">
                    {editor.versions.map((version) => (
                      <li key={version.version}>
                        v{version.version} · {version.content_hash.slice(0, 10)}…
                        · {new Date(version.created_at).toLocaleString()}
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

function SkillOnboarding({
  creating,
  onCreateBlank,
  onCreateFromExample,
}: {
  creating: boolean
  onCreateBlank: () => void
  onCreateFromExample: (example: SkillExample) => void
}) {
  return (
    <div className="space-y-5 p-4 sm:p-6">
      <div className="max-w-2xl">
        <div className="flex items-center gap-2 text-foreground">
          <BookOpen className="size-4 text-primary" />
          <h3 className="text-sm font-semibold">如何编写 Skill</h3>
        </div>
        <p className="mt-1.5 text-[12px] leading-relaxed text-muted-foreground">
          Skill
          是你的私有创作方法包：方法说明、允许的节点、风格与成本上限。它不会执行代码，也不会替代手动画布——只有在
          Agent 会话中绑定并发送请求后才会影响 Agent 行为。
        </p>
      </div>

      <ol className="grid gap-2 sm:grid-cols-2">
        {SKILL_WRITING_GUIDE.map((item, index) => (
          <li
            key={item.title}
            className="rounded-lg border border-white/8 bg-white/[0.02] px-3 py-2.5"
          >
            <p className="text-[11px] font-medium text-foreground/90">
              <span className="mr-1.5 tabular-nums text-primary/80">
                {String(index + 1).padStart(2, "0")}
              </span>
              {item.title}
            </p>
            <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">
              {item.body}
            </p>
          </li>
        ))}
      </ol>

      <div>
        <div className="mb-2 flex flex-wrap items-end justify-between gap-2">
          <div>
            <h4 className="text-[12px] font-semibold">从示例开始</h4>
            <p className="text-[11px] text-muted-foreground">
              一键创建可编辑草稿，改成你的品牌与素材后再发布。
            </p>
          </div>
          <Button
            size="sm"
            variant="outline"
            disabled={creating}
            onClick={onCreateBlank}
          >
            {creating ? (
              <Loader2 className="size-3.5 animate-spin" />
            ) : (
              <Plus className="size-3.5" />
            )}
            空白草稿
          </Button>
        </div>
        <div className="grid gap-2 sm:grid-cols-2">
          {SKILL_EXAMPLES.map((example) => (
            <ExampleCard
              key={example.id}
              example={example}
              busy={creating}
              actionLabel="用此示例创建"
              onAction={() => onCreateFromExample(example)}
            />
          ))}
        </div>
      </div>

      <div className="rounded-lg border border-dashed border-white/12 px-3 py-2.5 text-[11px] leading-relaxed text-muted-foreground">
        <span className="font-medium text-foreground/80">推荐流程：</span>
        选示例 → 改名称/说明/参考素材 → 校验预览（确认 will_execute=false）→
        发布 → 在画布 Agent 输入栏选择绑定 → 发送创作请求。
      </div>
    </div>
  )
}

function SkillExampleStrip({
  disabled,
  onApply,
}: {
  disabled?: boolean
  onApply: (example: SkillExample) => void
}) {
  return (
    <section className="space-y-2 rounded-lg border border-primary/20 bg-primary/[0.06] p-3">
      <div className="flex items-center gap-1.5">
        <BookOpen className="size-3.5 text-primary" />
        <h4 className="text-[12px] font-medium">套用内置示例</h4>
        <span className="text-[10px] text-muted-foreground">
          覆盖当前表单（参考素材会保留）
        </span>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {SKILL_EXAMPLES.map((example) => (
          <button
            key={example.id}
            type="button"
            disabled={disabled}
            title={example.blurb}
            onClick={() => onApply(example)}
            className="rounded-md border border-white/12 bg-black/20 px-2 py-1 text-[10px] text-foreground/90 transition hover:border-primary/40 hover:bg-primary/15 disabled:opacity-40"
          >
            {example.title}
          </button>
        ))}
      </div>
    </section>
  )
}

function ExampleCard({
  example,
  busy,
  actionLabel,
  onAction,
}: {
  example: SkillExample
  busy?: boolean
  actionLabel: string
  onAction: () => void
}) {
  return (
    <div className="flex flex-col rounded-lg border border-white/10 bg-white/[0.03] p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-[13px] font-medium">{example.title}</p>
          <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">
            {example.blurb}
          </p>
        </div>
        <div className="flex flex-wrap gap-1">
          {example.tags.map((tag) => (
            <Badge
              key={tag}
              variant="secondary"
              className="px-1.5 py-0 text-[9px]"
            >
              {tag}
            </Badge>
          ))}
        </div>
      </div>
      <ul className="mt-2 space-y-0.5 text-[10px] text-muted-foreground">
        <li>
          节点：{(example.manifest.allowed_node_kinds || []).join(" · ") || "—"}
        </li>
        <li>
          风格：
          {example.manifest.style?.mode === "locked"
            ? "锁定"
            : example.manifest.style?.mode === "suggested"
              ? "建议"
              : "不锁定"}
          {" · "}
          最多 {example.manifest.cost_policy?.max_media_tasks ?? 1} 媒体任务
        </li>
      </ul>
      <Button
        size="sm"
        className="mt-3 w-full"
        disabled={busy}
        onClick={onAction}
      >
        {busy ? <Loader2 className="size-3.5 animate-spin" /> : null}
        {actionLabel}
      </Button>
    </div>
  )
}
