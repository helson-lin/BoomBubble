import { ArrowLeft, Clapperboard, Film } from "lucide-react";

import { CanvasTimelineEditor, type TimelineEditorClip } from "@/components/canvas/CanvasTimelineEditor";
import { Button } from "@/components/ui/button";
import type { FreeNode, FreeNodeOperationConfig } from "@/lib/freeCanvas";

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
    <main className="absolute inset-0 z-20 flex flex-col bg-background/95 text-foreground">
      <header className="flex h-16 shrink-0 items-center justify-between border-b border-border/70 px-5 sm:px-8">
        <div className="flex min-w-0 items-center gap-3">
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
            <p className="flex items-center gap-1 text-xs text-muted-foreground">
              <Clapperboard className="size-3.5" /> 独立剪辑
            </p>
          </div>
        </div>
        <div className="hidden items-center gap-2 text-xs text-muted-foreground sm:flex">
          <Film className="size-4" />
          {clips.length ? `${clips.length} 个视频片段` : "等待视频片段"}
        </div>
      </header>

      <section className="min-h-0 flex-1 overflow-auto px-4 py-6 sm:px-8 sm:py-8">
        <div className="mx-auto flex min-h-full w-full max-w-6xl flex-col">
          <div className="mb-6">
            <p className="text-xs font-medium uppercase tracking-[0.18em] text-primary">
              Video editor
            </p>
            <h1 className="mt-2 text-2xl font-semibold tracking-tight">剪辑成片</h1>
            <p className="mt-1 text-sm text-muted-foreground">
              在独立剪辑台中排序、裁剪和预览视频片段。
            </p>
          </div>

          {node ? (
            <div className="min-h-[32rem] flex-1 rounded-2xl border border-border/80 bg-card p-3 shadow-sm sm:p-5">
              <CanvasTimelineEditor
                clips={clips}
                operationConfig={node.operationConfig}
                onApply={onApply}
                onApplyAndRun={onApplyAndRun}
              />
            </div>
          ) : (
            <div className="flex min-h-[24rem] flex-1 flex-col items-center justify-center rounded-2xl border border-dashed border-border bg-card/60 text-center">
              <Clapperboard className="size-8 text-muted-foreground/60" />
              <p className="mt-3 text-sm font-medium">还没有剪辑节点</p>
              <p className="mt-1 text-xs text-muted-foreground">
                返回画布后，从视频节点的快捷工具打开剪辑。
              </p>
            </div>
          )}
        </div>
      </section>
    </main>
  );
}
