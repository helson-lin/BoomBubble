import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { createFreeNode } from "@/lib/freeCanvas";

import { TimelineEditorPage } from "./TimelineEditorPage";

function renderPage(overrides?: {
  onUploadFiles?: (files: File[]) => void;
  onRemoveClip?: (clip: { id: string; title: string; url: string | null }) => void;
  uploadingFiles?: boolean;
}) {
  return renderToStaticMarkup(
    <TimelineEditorPage
      projectTitle="测试项目"
      node={createFreeNode("timeline", { x: 0, y: 0 })}
      clips={[]}
      onBack={vi.fn()}
      onApply={vi.fn()}
      onApplyAndRun={vi.fn()}
      {...overrides}
    />,
  );
}

describe("TimelineEditorPage", () => {
  it("renders the editor shell without a timeline node", () => {
    const html = renderToStaticMarkup(
      <TimelineEditorPage
        projectTitle="测试项目"
        node={null}
        clips={[]}
        onBack={vi.fn()}
        onApply={vi.fn()}
        onApplyAndRun={vi.fn()}
      />,
    );
    expect(html).toContain("还没有剪辑节点");
  });

  it("offers local upload when an upload handler is provided", () => {
    const html = renderPage({ onUploadFiles: vi.fn() });
    expect(html).toContain("上传本地素材");
    expect(html).toContain('type="file"');
    expect(html).toContain("MP4 / WebM / MOV");
  });

  it("shows the uploading state while files are in flight", () => {
    const html = renderPage({
      onUploadFiles: vi.fn(),
      uploadingFiles: true,
    });
    expect(html).toContain("正在上传…");
  });

  it("hides upload when no handler is provided", () => {
    const html = renderPage();
    expect(html).not.toContain("上传本地素材");
  });

  it("shows a remove action for assets when provided", () => {
    const html = renderToStaticMarkup(
      <TimelineEditorPage
        projectTitle="测试项目"
        node={createFreeNode("timeline", { x: 0, y: 0 })}
        clips={[{ id: "clip-a", title: "片段 A", url: "/a.mp4" }]}
        onBack={vi.fn()}
        onApply={vi.fn()}
        onApplyAndRun={vi.fn()}
        onRemoveClip={vi.fn()}
      />,
    );
    expect(html).toContain('aria-label="从时间轴移除片段 A"');
    expect(html).toContain('title="从时间轴移除素材"');
  });
});
