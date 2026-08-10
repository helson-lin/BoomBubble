import { createRef } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  MediaLightbox,
  MediaLoadFallback,
  MediaPlayer,
  imageLoadPhaseFromElement,
  mediaDownloadFilename,
  mediaDownloadRequestUrl,
  videoLoadPhaseFromElement,
  type MediaPlayerHandle,
} from "./media-player";

describe("imageLoadPhaseFromElement", () => {
  it("returns null while the image is still loading", () => {
    expect(
      imageLoadPhaseFromElement({ complete: false, naturalWidth: 0 }),
    ).toBeNull();
  });

  it("marks cached images with pixels as ready", () => {
    expect(
      imageLoadPhaseFromElement({ complete: true, naturalWidth: 512 }),
    ).toBe("ready");
  });

  it("marks broken complete images as error", () => {
    expect(
      imageLoadPhaseFromElement({ complete: true, naturalWidth: 0 }),
    ).toBe("error");
  });
});

describe("videoLoadPhaseFromElement", () => {
  it("returns null until a frame is available", () => {
    expect(
      videoLoadPhaseFromElement({ readyState: 1, error: null }),
    ).toBeNull();
  });

  it("marks HAVE_CURRENT_DATA+ as ready", () => {
    expect(
      videoLoadPhaseFromElement({ readyState: 2, error: null }),
    ).toBe("ready");
  });

  it("surfaces media errors", () => {
    expect(
      videoLoadPhaseFromElement({
        readyState: 0,
        error: { code: 4, message: "broken" } as MediaError,
      }),
    ).toBe("error");
  });
});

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
    expect(html).toContain("media-load-overlay");
    expect(html).toContain('aria-label="视频加载中"');
    expect(html).not.toContain(">视频加载中<");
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

  it("renders a visible fallback instead of a transparent media surface", () => {
    const imageHtml = renderToStaticMarkup(
      <MediaLoadFallback label="图片预览不可用" />,
    );
    const videoHtml = renderToStaticMarkup(
      <MediaLoadFallback kind="video" label="视频预览不可用" />,
    );

    expect(imageHtml).toContain("图片预览不可用");
    expect(videoHtml).toContain("视频预览不可用");
    expect(imageHtml).toContain("absolute inset-0");
    expect(videoHtml).toContain("absolute inset-0");
  });
});

describe("MediaLightbox download", () => {
  it("derives image and video filenames from title", () => {
    expect(
      mediaDownloadFilename("image", { title: "角色设定", url: "/x" }),
    ).toBe("角色设定.png");
    expect(
      mediaDownloadFilename("video", { title: "成片预览.mp4", url: "/x" }),
    ).toBe("成片预览.mp4");
  });

  it("renders a download control for image and video previews", () => {
    const imageHtml = renderToStaticMarkup(
      <MediaLightbox
        url="/api/v1/media/demo.png"
        kind="image"
        title="产品图"
        onClose={() => {}}
      />,
    );
    expect(imageHtml).toContain("下载图片");
    expect(imageHtml).toContain("下载");

    const videoHtml = renderToStaticMarkup(
      <MediaLightbox
        url="/api/v1/media/demo.mp4"
        kind="video"
        title="成片"
        onClose={() => {}}
      />,
    );
    expect(videoHtml).toContain("下载视频");
    expect(videoHtml).toContain("下载");
  });

  it("can hide the download control", () => {
    const html = renderToStaticMarkup(
      <MediaLightbox
        url="/api/v1/media/demo.png"
        kind="image"
        showDownload={false}
        onClose={() => {}}
      />,
    );
    expect(html).not.toContain("下载图片");
  });

  it("marks same-origin API urls for attachment download mode", () => {
    const next = mediaDownloadRequestUrl(
      "/api/v1/media?uri=s3%3A%2F%2Fbucket%2Fclip.mp4",
      "成片.mp4",
    );
    expect(next).toContain("download=1");
    expect(next).toContain("filename=");
    expect(next.startsWith("/api/v1/media")).toBe(true);
  });
});
