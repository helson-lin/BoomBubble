import { useState } from "react";
import type { DragEvent } from "react";
import {
  ArrowLeft,
  Check,
  Clapperboard,
  Download,
  Film,
  Library,
  Loader2,
  Play,
  Trash2,
  Upload,
  Music2,
  Settings2,
  Video,
  X,
} from "lucide-react";

import {
  CanvasTimelineEditor,
  type TimelineEditorClip,
  type TimelineExportState,
} from "@/components/canvas/CanvasTimelineEditor";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import type { FreeNode, FreeNodeOperationConfig } from "@/lib/freeCanvas";

const UPLOAD_ACCEPT = "video/mp4,video/webm,video/quicktime,audio/mpeg,audio/wav,audio/x-wav,audio/mp4,audio/ogg,.mp4,.webm,.mov,.m4v,.mp3,.wav,.m4a,.ogg,.aac";

function isVideoFile(file: File) {
  return (
    file.type.startsWith("video/") ||
    /\.(mp4|webm|mov|m4v)$/i.test(file.name)
  );
}

function isAudioFile(file: File) {
  return file.type.startsWith("audio/") || /\.(mp3|wav|m4a|ogg|aac|flac)$/i.test(file.name);
}

function AssetItem({
  clip,
  index,
  selected,
  onRemove,
}: {
  clip: TimelineEditorClip;
  index: number;
  selected: boolean;
  onRemove?: () => void;
}) {
  return (
    <div
      draggable
      title="拖到时间轴添加片段"
      aria-label={`${clip.title}，拖到时间轴添加片段`}
      onDragStart={(event) => {
        event.dataTransfer.effectAllowed = "copy";
        event.dataTransfer.setData("application/x-boombubble-clip", clip.id);
        event.dataTransfer.setData("text/plain", clip.id);
      }}
      className={`group flex items-center gap-2.5 rounded-lg px-2 py-2 transition ${
        selected ? "bg-accent ring-1 ring-primary/35" : "hover:bg-accent/70"
      } cursor-grab active:cursor-grabbing`}
    >
      <div className="relative flex size-14 shrink-0 items-center justify-center overflow-hidden rounded-md bg-muted ring-1 ring-border">
        {clip.url && clip.mediaKind !== "audio" ? (
          <video
            src={clip.url}
            muted
            playsInline
            preload="metadata"
            aria-label={`${clip.title} 缩略图`}
            className="size-full object-cover"
          />
        ) : (
          clip.mediaKind === "audio" ? (
            <Music2 className="size-5 text-primary" aria-hidden />
          ) : (
            <Film className="size-5 text-muted-foreground" aria-hidden />
          )
        )}
        <span className="absolute bottom-1 left-1 rounded bg-black/70 px-1 text-[9px] tabular-nums text-white">
          {String(index + 1).padStart(2, "0")}
        </span>
        <span className="absolute right-1 top-1 flex size-5 items-center justify-center rounded-full bg-black/60 text-white opacity-0 transition group-hover:opacity-100">
          <Play className="size-2.5 fill-current" aria-hidden />
        </span>
        {onRemove ? (
          <button
            type="button"
            draggable={false}
            aria-label={`从时间轴移除${clip.title}`}
            title="从时间轴移除素材"
            className="absolute right-1 top-1 z-10 flex size-5 items-center justify-center rounded-full bg-black/75 text-white opacity-0 transition hover:bg-destructive group-hover:opacity-100 focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
            onPointerDown={(event) => {
              event.stopPropagation();
            }}
            onClick={(event) => {
              event.preventDefault();
              event.stopPropagation();
              onRemove();
            }}
          >
            <Trash2 className="size-2.5" aria-hidden />
          </button>
        ) : null}
      </div>
      <div className="min-w-0">
        <p className="truncate text-xs font-medium text-foreground/90">{clip.title}</p>
        <p className="mt-1 flex items-center gap-1 text-[10px] text-muted-foreground">
          {clip.mediaKind === "audio" ? <Music2 className="size-3" aria-hidden /> : <Video className="size-3" aria-hidden />}
          {clip.durationSec ? `${Math.round(clip.durationSec)} 秒` : clip.mediaKind === "audio" ? "音频素材" : "视频素材"}
        </p>
      </div>
    </div>
  );
}

type ExportDraft = {
  exportToCanvas: boolean;
  includeAudio: boolean;
  burnSubtitles: boolean;
};

function ExportDialog({
  projectTitle,
  initialConfig,
  busy,
  onClose,
  onConfirm,
}: {
  projectTitle: string;
  initialConfig: FreeNodeOperationConfig;
  busy: boolean;
  onClose: () => void;
  onConfirm: (draft: ExportDraft) => void;
}) {
  const [draft, setDraft] = useState<ExportDraft>(() => ({
    exportToCanvas: initialConfig.target === "project_download",
    includeAudio: !initialConfig.video_muted,
    burnSubtitles: initialConfig.burn_subtitles ?? true,
  }));
  const toggle = (key: keyof ExportDraft) =>
    setDraft((current) => ({ ...current, [key]: !current[key] }));

  return (
    <div
      className="fixed inset-0 z-[120] flex items-center justify-center bg-black/55 p-4 backdrop-blur-sm"
      onPointerDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-label="导出设置"
        className="animate-spawn-pop flex max-h-[min(760px,calc(100vh-2rem))] w-full max-w-3xl flex-col overflow-hidden rounded-xl border border-border bg-card text-foreground shadow-2xl shadow-black/45"
      >
        <header className="flex shrink-0 items-center justify-between border-b border-border px-6 py-5">
          <div>
            <h2 className="text-lg font-semibold text-foreground">导出 · {projectTitle}</h2>
            <p className="mt-1 text-[11px] text-foreground/65">确认输出方式后开始合成当前时间线</p>
          </div>
          <button type="button" aria-label="关闭导出设置" onClick={onClose} className="flex size-8 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-accent-foreground">
            <X className="size-4" />
          </button>
        </header>
        <div className="min-h-0 overflow-y-auto px-6 py-5">
          <div className="grid gap-5 md:grid-cols-[minmax(0,1fr)_minmax(220px,0.72fr)]">
            <div className="space-y-5">
              <section>
                <div className="mb-2 flex items-center justify-between">
                  <div><h3 className="text-xs font-semibold">视频导出</h3><p className="mt-1 text-[10px] text-foreground/65">输出当前时间线的 MP4 成片</p></div>
                  <span className="flex size-7 items-center justify-center rounded-md bg-primary/15 text-primary"><Check className="size-4" /></span>
                </div>
                <div className="divide-y divide-border rounded-lg border border-border bg-muted/30">
                  <div className="flex items-center justify-between gap-4 px-3 py-3">
                    <div><p className="text-[11px] font-medium">分辨率</p><p className="mt-0.5 text-[10px] text-foreground/65">跟随项目与素材设置</p></div>
                    <Select value="project" onChange={() => undefined} options={[{ value: "project", label: "按原素材输出" }]} disabled variant="form" className="w-36 text-foreground disabled:opacity-100" ariaLabel="导出分辨率" />
                  </div>
                  <div className="flex items-center justify-between gap-4 px-3 py-3">
                    <div><p className="text-[11px] font-medium">格式</p><p className="mt-0.5 text-[10px] text-foreground/65">兼容剪辑与发布平台</p></div>
                    <Select value="mp4" onChange={() => undefined} options={[{ value: "mp4", label: "MP4 · H.264" }]} disabled variant="form" className="w-36 text-foreground disabled:opacity-100" ariaLabel="导出格式" />
                  </div>
                </div>
              </section>
              <section>
                <h3 className="mb-2 text-xs font-semibold">音频与字幕</h3>
                <div className="divide-y divide-border rounded-lg border border-border bg-muted/30">
                  <label className="flex cursor-pointer items-center justify-between gap-4 px-3 py-3"><span><span className="block text-[11px] font-medium">导出音频</span><span className="mt-0.5 block text-[10px] text-muted-foreground">保留视频原声与时间线音频轨</span></span><input type="checkbox" checked={draft.includeAudio} onChange={() => toggle("includeAudio")} className="size-4 accent-primary" /></label>
                  <label className="flex cursor-pointer items-center justify-between gap-4 px-3 py-3"><span><span className="block text-[11px] font-medium">烧录字幕</span><span className="mt-0.5 block text-[10px] text-muted-foreground">将字幕固定渲染到视频画面</span></span><input type="checkbox" checked={draft.burnSubtitles} onChange={() => toggle("burnSubtitles")} className="size-4 accent-primary" /></label>
                </div>
              </section>
            </div>
            <aside className="rounded-lg border border-border bg-muted/30 p-4">
              <div className="flex items-center gap-2 text-primary"><Settings2 className="size-4" /><h3 className="text-xs font-semibold text-foreground">导出摘要</h3></div>
              <dl className="mt-4 space-y-3 text-[11px]"><div className="flex justify-between"><dt className="text-muted-foreground">输出</dt><dd>MP4 / H.264</dd></div><div className="flex justify-between"><dt className="text-muted-foreground">音频</dt><dd>{draft.includeAudio ? "包含" : "静音"}</dd></div><div className="flex justify-between"><dt className="text-muted-foreground">字幕</dt><dd>{draft.burnSubtitles ? "烧录" : "不烧录"}</dd></div></dl>
              <label className="mt-6 flex cursor-pointer items-start gap-2 rounded-md border border-border bg-background/50 p-3"><input type="checkbox" checked={draft.exportToCanvas} onChange={() => toggle("exportToCanvas")} className="mt-0.5 size-4 accent-primary" /><span><span className="block text-[11px] font-medium">保存到项目资产</span><span className="mt-1 block text-[10px] leading-relaxed text-muted-foreground">关闭后仍会执行合成，但只返回本次结果。</span></span></label>
            </aside>
          </div>
        </div>
        <footer className="flex shrink-0 items-center justify-between gap-3 border-t border-border px-6 py-4"><p className="text-[10px] text-muted-foreground">导出会按当前时间线片段、音频轨和字幕设置合成</p><div className="flex items-center gap-2"><Button type="button" variant="ghost" onClick={onClose}>取消</Button><Button type="button" disabled={busy} onClick={() => onConfirm(draft)}>{busy ? <Loader2 className="size-3.5 animate-spin" /> : <Download className="size-3.5" />}{busy ? "导出中…" : "开始导出"}</Button></div></footer>
      </section>
    </div>
  );
}

export function TimelineEditorPage({
  projectTitle,
  node,
  clips,
  audioClips = [],
  exportState = null,
  uploadingFiles = false,
  onBack,
  onApply,
  onApplyAndRun,
  onUploadFiles,
  onRemoveClip,
}: {
  projectTitle: string;
  node: FreeNode | null;
  clips: TimelineEditorClip[];
  audioClips?: TimelineEditorClip[];
  /** Latest server render status for the timeline node (export flow). */
  exportState?: TimelineExportState | null;
  /** True while local files are being uploaded / added as clips. */
  uploadingFiles?: boolean;
  onBack: () => void;
  onApply: (config: FreeNodeOperationConfig) => void;
  onApplyAndRun: (config: FreeNodeOperationConfig) => void;
  /** Upload local video files and wire them into the timeline as clips. */
  onUploadFiles?: (files: File[]) => void | Promise<void>;
  /** Remove a source from this timeline while keeping its canvas node. */
  onRemoveClip?: (clip: TimelineEditorClip) => void;
}) {
  const [dragOverAssets, setDragOverAssets] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);

  function handleAssetDropFiles(event: DragEvent<HTMLElement>) {
    if (!onUploadFiles) return;
    const files = Array.from(event.dataTransfer.files || []).filter((file) => isVideoFile(file) || isAudioFile(file));
    if (!files.length) return;
    event.preventDefault();
    event.stopPropagation();
    setDragOverAssets(false);
    void onUploadFiles(files);
  }

  return (
    <main className="absolute inset-0 z-20 flex min-h-0 flex-col bg-background text-foreground">
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-border/70 bg-card/70 px-4 sm:px-6">
        <div className="flex min-w-0 items-center gap-2.5">
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label="返回画布"
            title="返回画布"
            onClick={onBack}
          >
            <ArrowLeft className="size-4" />
          </Button>
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold text-foreground">{projectTitle}</p>
            <p className="flex items-center gap-1 text-[11px] text-muted-foreground">
              <Clapperboard className="size-3" aria-hidden />
              剪辑工作区
            </p>
          </div>
        </div>
        <div className="flex items-center gap-3 text-[11px] text-muted-foreground">
          <Film className="size-3.5" aria-hidden />
          <span>{clips.length} 个素材</span>
          <span className="hidden h-4 w-px bg-border sm:block" />
          <span className="hidden sm:inline">自动保存</span>
          <Button
            type="button"
            size="sm"
            disabled={!node || exportState?.status === "pending" || exportState?.status === "running"}
            onClick={() => setExportOpen(true)}
            className="ml-1 h-8 gap-1.5 px-3"
          >
            {exportState?.status === "pending" || exportState?.status === "running" ? <Loader2 className="size-3.5 animate-spin" /> : <Download className="size-3.5" />}
            导出
          </Button>
        </div>
      </header>

      {node ? (
        <div
          className="grid min-h-0 flex-1 grid-cols-1 grid-rows-[minmax(0,1fr)_auto] lg:grid-cols-[236px_minmax(0,1fr)_280px] lg:grid-rows-[minmax(0,1fr)_minmax(320px,36vh)]"
          style={{
            gridTemplateAreas: `
              "assets preview properties"
              "timeline timeline timeline"
            `,
          }}
        >
          <aside
            className="hidden min-h-0 overflow-y-auto border-r border-border/70 bg-card/30 p-3 lg:block"
            style={{ gridArea: "assets" }}
            onDragOver={(event) => {
              if (!onUploadFiles || uploadingFiles) return;
              if (!Array.from(event.dataTransfer.types).includes("Files")) return;
              event.preventDefault();
              event.stopPropagation();
              setDragOverAssets(true);
            }}
            onDragLeave={(event) => {
              if (event.currentTarget.contains(event.relatedTarget as Node | null)) return;
              setDragOverAssets(false);
            }}
            onDrop={handleAssetDropFiles}
          >
            <div className="mb-3 flex items-center justify-between px-2">
              <div className="flex items-center gap-2">
                <Library className="size-4 text-primary" aria-hidden />
                <h2 className="text-xs font-semibold text-foreground">本地素材</h2>
              </div>
              <span className="text-[10px] tabular-nums text-muted-foreground">
                {clips.length}
              </span>
            </div>
            {onUploadFiles ? (
              <label
                className={`mb-3 flex cursor-pointer flex-col items-center gap-1 rounded-lg border border-dashed px-2 py-4 text-center transition ${
                  dragOverAssets
                    ? "border-primary bg-primary/10"
                    : "border-border hover:border-primary/60 hover:bg-accent/40"
                }`}
                title="选择本地视频文件，上传后自动加入素材列表"
              >
                <input
                  type="file"
                  className="hidden"
                  multiple
                  accept={UPLOAD_ACCEPT}
                  disabled={uploadingFiles}
                  onChange={(event) => {
                    const files = Array.from(event.target.files || []);
                    event.target.value = "";
                    if (files.length && onUploadFiles) void onUploadFiles(files);
                  }}
                />
                {uploadingFiles ? (
                  <Loader2 className="size-4 animate-spin text-primary" aria-hidden />
                ) : (
                  <Upload className="size-4 text-primary" aria-hidden />
                )}
                <span className="text-[11px] font-medium text-foreground/90">
                  {uploadingFiles ? "正在上传…" : "上传本地素材"}
                </span>
                <span className="text-[10px] leading-relaxed text-muted-foreground">
                  {uploadingFiles
                    ? "上传完成后自动加入剪辑"
                    : "点击选择或拖入视频或 MP3 / WAV / M4A"}
                </span>
              </label>
            ) : null}
            <div className="space-y-1">
              {clips.map((clip, index) => (
                <AssetItem
                  key={clip.id}
                  clip={clip}
                  index={index}
                  selected={index === 0}
                  onRemove={
                    onRemoveClip ? () => onRemoveClip(clip) : undefined
                  }
                />
              ))}
              {audioClips.map((clip, index) => (
                <AssetItem
                  key={clip.id}
                  clip={clip}
                  index={clips.length + index}
                  selected={false}
                  onRemove={onRemoveClip ? () => onRemoveClip(clip) : undefined}
                />
              ))}
            </div>
            {!clips.length && !audioClips.length && (
              <div className="px-2 py-8 text-center text-[11px] leading-relaxed text-muted-foreground">
                连接视频或音频节点后，素材会显示在这里。
              </div>
            )}
          </aside>

          {/* Properties panel is rendered by CanvasTimelineEditor (grid-area: properties) */}

          <CanvasTimelineEditor
            clips={clips}
            audioClips={audioClips}
            operationConfig={node.operationConfig}
            onApply={onApply}
            onApplyAndRun={onApplyAndRun}
            exportState={exportState}
            openCut
            hideExportAction
          />
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 flex-col items-center justify-center px-6 text-center">
          <Clapperboard className="size-8 text-muted-foreground/60" aria-hidden />
          <p className="mt-3 text-sm font-medium">还没有剪辑节点</p>
          <p className="mt-1 max-w-sm text-xs leading-relaxed text-muted-foreground">
            返回画布后，从视频节点的快捷工具打开剪辑。
          </p>
        </div>
      )}
      {exportOpen && node ? (
        <ExportDialog
          projectTitle={projectTitle}
          initialConfig={node.operationConfig || {}}
          busy={exportState?.status === "pending" || exportState?.status === "running"}
          onClose={() => setExportOpen(false)}
          onConfirm={(draft) => {
            const config = { ...(node.operationConfig || {}) };
            config.video_muted = !draft.includeAudio;
            config.burn_subtitles = draft.burnSubtitles;
            if (draft.exportToCanvas) config.target = "project_download";
            else delete config.target;
            onApplyAndRun(config);
          }}
        />
      ) : null}
    </main>
  );
}
