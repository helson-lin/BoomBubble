import { useState } from "react";
import type { DragEvent } from "react";
import {
  ArrowLeft,
  Clapperboard,
  Film,
  Library,
  Loader2,
  Play,
  Trash2,
  Upload,
  Music2,
  Video,
} from "lucide-react";

import {
  CanvasTimelineEditor,
  type TimelineEditorClip,
  type TimelineExportState,
} from "@/components/canvas/CanvasTimelineEditor";
import { Button } from "@/components/ui/button";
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
    <main className="absolute inset-0 z-20 flex min-h-0 flex-col bg-[oklch(0.115_0.008_280)] text-[oklch(0.94_0.005_95)]">
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-white/[0.08] bg-[oklch(0.13_0.009_280)] px-4 sm:px-6">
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
            <p className="truncate text-sm font-semibold text-white/90">{projectTitle}</p>
            <p className="flex items-center gap-1 text-[11px] text-white/45">
              <Clapperboard className="size-3" aria-hidden />
              剪辑工作区
            </p>
          </div>
        </div>
        <div className="flex items-center gap-3 text-[11px] text-white/45">
          <Film className="size-3.5" aria-hidden />
          <span>{clips.length} 个素材</span>
          <span className="hidden h-4 w-px bg-white/10 sm:block" />
          <span className="hidden sm:inline">自动保存</span>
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
            className="hidden min-h-0 overflow-y-auto border-r border-white/[0.08] bg-[oklch(0.135_0.009_280)] p-3 lg:block"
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
                <h2 className="text-xs font-semibold text-white/90">本地素材</h2>
              </div>
              <span className="text-[10px] tabular-nums text-white/40">
                {clips.length}
              </span>
            </div>
            {onUploadFiles ? (
              <label
                className={`mb-3 flex cursor-pointer flex-col items-center gap-1 rounded-lg border border-dashed px-2 py-4 text-center transition ${
                  dragOverAssets
                    ? "border-primary bg-primary/10"
                    : "border-white/10 hover:border-primary/60 hover:bg-white/[0.04]"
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
                <span className="text-[11px] font-medium text-white/85">
                  {uploadingFiles ? "正在上传…" : "上传本地素材"}
                </span>
                <span className="text-[10px] leading-relaxed text-white/40">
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
              <div className="px-2 py-8 text-center text-[11px] leading-relaxed text-white/40">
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
    </main>
  );
}
