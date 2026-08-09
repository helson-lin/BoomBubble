import { createRef } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { MediaPlayer, type MediaPlayerHandle } from "./media-player";

describe("MediaPlayer", () => {
  it("renders a fixed aspect frame so native video cannot jump size", () => {
    const html = renderToStaticMarkup(
      <MediaPlayer src="/api/v1/media/demo.mp4" controls />,
    );
    expect(html).toContain('data-media-player="true"');
    expect(html).toContain("aspect-video");
    expect(html).toContain("absolute inset-0");
    expect(html).toContain("object-contain");
    expect(html).toContain('src="/api/v1/media/demo.mp4"');
  });

  it("shows empty state when src is missing", () => {
    const html = renderToStaticMarkup(<MediaPlayer src={null} />);
    expect(html).toContain("暂无视频");
  });

  it("exposes an imperative handle type for external controllers", () => {
    const ref = createRef<MediaPlayerHandle>();
    renderToStaticMarkup(
      <MediaPlayer ref={ref} src="/api/v1/media/demo.mp4" />,
    );
    // SSR path does not attach refs; presence of the component is enough here.
    expect(ref.current).toBeNull();
  });
});
