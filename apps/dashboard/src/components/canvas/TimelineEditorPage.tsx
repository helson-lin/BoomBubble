import {
  ArrowLeft,
  Clapperboard,
  Film,
  Library,
  Play,
  SlidersHorizontal,
  Video,
} from "lucide-react";

import {
  CanvasTimelineEditor,
  type TimelineEditorClip,
} from "@/components/canvas/CanvasTimelineEditor";
import { Button } from "@/components/ui/button";
import type { FreeNode, FreeNodeOperationConfig } from "@/lib/freeCanvas";

function AssetItem({
  clip,
  index,
  selected,
}: {
  clip: TimelineEditorClip;
  index: number;
  selected: boolean;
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
        {clip.url ? (
          <video
            src={clip.url}
            muted
            playsInline
            preload="metadata"
            aria-label={`${clip.title} 缩略图`}
            className="size-full object-cover"
          />
        ) : (
          <Film className="size-5 text-muted-foreground" aria-hidden />
        )}
        <span className="absolute bottom-1 left-1 rounded bg-black/70 px-1 text-[9px] tabular-nums text-white">
          {String(index + 1).padStart(2, "0")}
        </span>
        <span className="absolute right-1 top-1 flex size-5 items-center justify-center rounded-full bg-black/60 text-white opacity-0 transition group-hover:opacity-100">
          <Play className="size-2.5 fill-current" aria-hidden />
        </span>
      </div>
      <div className="min-w-0">
        <p className="truncate text-xs font-medium text-foreground/90">{clip.title}</p>
        <p className="mt-1 flex items-center gap-1 text-[10px] text-muted-foreground">
          <Video className="size-3" aria-hidden />
          {clip.durationSec ? `${Math.round(clip.durationSec)} 秒` : "视频素材"}
        </p>
      </div>
    </div>
  );
}

export function TimelineEditorPage({
  projectTitle,
  node,
  clips,
  onBack,
  onApply,
  onApplyAndRun,
}: {
  projectTitle: string;
  node: FreeNode | null;
  clips: TimelineEditorClip[];
  onBack: () => void;
  onApply: (config: FreeNodeOperationConfig) => void;
  onApplyAndRun: (config: FreeNodeOperationConfig) => void;
}) {
  return (
    <main className="absolute inset-0 z-20 flex min-h-0 flex-col bg-background text-foreground">
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-border/70 px-4 sm:px-6">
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
            <p className="truncate text-sm font-semibold">{projectTitle}</p>
            <p className="flex items-center gap-1 text-[11px] text-muted-foreground">
              <Clapperboard className="size-3" aria-hidden />
              剪辑工作区
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
          <Film className="size-3.5" aria-hidden />
          <span>{clips.length} 个素材</span>
        </div>
      </header>

      {node ? (
        <div
          className="grid min-h-0 flex-1 grid-cols-1 grid-rows-[minmax(0,1fr)_auto] lg:grid-cols-[220px_minmax(0,1fr)_260px] lg:grid-rows-[minmax(0,1fr)_minmax(320px,36vh)]"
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
          >
            <div className="mb-3 flex items-center justify-between px-2">
              <div className="flex items-center gap-2">
                <Library className="size-4 text-primary" aria-hidden />
                <h2 className="text-xs font-semibold">素材</h2>
              </div>
              <span className="text-[10px] tabular-nums text-muted-foreground">
                {clips.length}
              </span>
            </div>
            <div className="space-y-1">
              {clips.map((clip, index) => (
                <AssetItem key={clip.id} clip={clip} index={index} selected={index === 0} />
              ))}
            </div>
            {!clips.length && (
              <div className="px-2 py-8 text-center text-[11px] leading-relaxed text-muted-foreground">
                连接视频节点后，素材会显示在这里。
              </div>
            )}
          </aside>

          <section
            className="hidden min-h-0 min-w-0 flex-col border-r border-border/70 bg-background lg:flex"
            style={{ gridArea: "properties" }}
          >
            <div className="flex items-center gap-2 border-b border-border/70 px-4 py-3">
              <SlidersHorizontal className="size-4 text-muted-foreground" aria-hidden />
              <h2 className="text-xs font-semibold">属性</h2>
            </div>
            <div className="flex min-h-0 flex-1 flex-col items-center justify-center px-6 text-center">
              <SlidersHorizontal className="size-7 text-muted-foreground/50" aria-hidden />
              <p className="mt-3 text-sm font-medium">暂未选择片段</p>
              <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                点击时间轴中的片段查看和编辑属性
              </p>
            </div>
          </section>

          <CanvasTimelineEditor
            clips={clips}
            operationConfig={node.operationConfig}
            onApply={onApply}
            onApplyAndRun={onApplyAndRun}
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
