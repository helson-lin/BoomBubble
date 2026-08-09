import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { CanvasTimelineEditor } from "./CanvasTimelineEditor";

describe("CanvasTimelineEditor", () => {
  it("renders ordered multi-clip trim controls inside the canvas editor", () => {
    const html = renderToStaticMarkup(
      <CanvasTimelineEditor
        clips={[
          {
            id: "clip-a",
            title: "开场",
            url: "/api/v1/media/a.mp4",
            durationSec: 4,
          },
          {
            id: "clip-b",
            title: "产品特写",
            url: "/api/v1/media/b.mp4",
            durationSec: 6,
          },
        ]}
        operationConfig={{
          clip_order: ["clip-b", "clip-a"],
          clip_edits: {
            "clip-b": { trim_start_sec: 1, trim_end_sec: 4.5 },
          },
        }}
        onApply={vi.fn()}
        onApplyAndRun={vi.fn()}
      />,
    );

    expect(html).toContain('aria-label="画布视频剪辑台"');
    expect(html.indexOf("产品特写")).toBeLessThan(html.indexOf("开场"));
    expect(html).toContain('aria-label="调整片段入点"');
    expect(html).toContain('aria-label="调整片段出点"');
    expect(html).toContain('aria-label="时间线播放头"');
    expect(html).toContain("00:01");
    expect(html).not.toContain("1.9s");
    expect(html).toContain('aria-label="保存剪辑"');
    expect(html).toContain('aria-label="保存剪辑并合成"');
  });

  it("explains how to start when no video is connected", () => {
    const html = renderToStaticMarkup(
      <CanvasTimelineEditor
        clips={[]}
        onApply={vi.fn()}
        onApplyAndRun={vi.fn()}
      />,
    );

    expect(html).toContain("连接一个或多个视频节点后");
  });
});
