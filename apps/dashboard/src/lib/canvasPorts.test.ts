import { describe, expect, it } from "vitest"

import {
  canConnectCanvasPorts,
  resolveCanvasPorts,
} from "@/lib/canvasPorts"

describe("canvas ports", () => {
  it("maps legacy text and image edges to semantic ports", () => {
    expect(
      resolveCanvasPorts("text", "gen_video", [], "video"),
    ).toMatchObject({
      fromPort: { name: "text", type: "text" },
      toPort: { name: "prompt", type: "prompt" },
    })
    expect(
      resolveCanvasPorts("gen_image", "gen_video", [], "video"),
    ).toMatchObject({
      fromPort: { name: "image", type: "image" },
      toPort: { name: "first_frame", type: "first_frame" },
    })
  })

  it("treats uploaded media as output-only source nodes", () => {
    expect(
      resolveCanvasPorts("image_asset", "upscale", [], "hd"),
    ).toMatchObject({
      fromPort: { name: "image", type: "image" },
      toPort: { name: "image", type: "image" },
    })
    expect(
      resolveCanvasPorts("video_asset", "timeline", [], "final"),
    ).toMatchObject({
      fromPort: { name: "video", type: "video" },
      toPort: { name: "video", type: "video" },
    })
    expect(canConnectCanvasPorts("gen_image", "image_asset", [], "source")).toBe(
      false,
    )
  })

  it("uses the remaining frame port and blocks incompatible audio", () => {
    const existing = [{ to: "video", toPort: "first_frame" }]
    expect(
      resolveCanvasPorts("gen_image", "gen_video", existing, "video"),
    ).toMatchObject({ toPort: { name: "last_frame" } })
    expect(canConnectCanvasPorts("tts", "gen_video", [], "video")).toBe(false)
  })

  it("wires professional editing and image processing nodes", () => {
    expect(resolveCanvasPorts("gen_video", "timeline", [], "final")).toMatchObject({
      toPort: { name: "video", type: "video" },
    })
    expect(resolveCanvasPorts("tts", "bgm", [], "music")).toMatchObject({
      toPort: { name: "audio", type: "audio" },
    })
    expect(resolveCanvasPorts("bgm", "timeline", [], "final")).toMatchObject({
      toPort: { name: "bgm", type: "bgm" },
    })
    expect(resolveCanvasPorts("subtitle", "timeline", [], "final")).toMatchObject({
      toPort: { name: "subtitle", type: "subtitle" },
    })
    expect(resolveCanvasPorts("gen_image", "upscale", [], "hd")).toMatchObject({
      toPort: { name: "image", type: "image" },
    })
    const firstMaskInput = [{ to: "repair", toPort: "image" }]
    expect(resolveCanvasPorts("gen_image", "inpaint", firstMaskInput, "repair")).toMatchObject({
      toPort: { name: "mask", type: "mask" },
    })
  })

  it("wires the typed professional-video chain and preserves multiple candidates", () => {
    expect(
      resolveCanvasPorts("text", "script_breakdown", [], "breakdown"),
    ).toMatchObject({ toPort: { name: "text", type: "text" } })
    expect(
      resolveCanvasPorts(
        "script_breakdown",
        "storyboard",
        [],
        "storyboard",
      ),
    ).toMatchObject({ toPort: { name: "breakdown", type: "breakdown" } })
    expect(resolveCanvasPorts("gen_video", "media_qa", [], "qa")).toMatchObject({
      toPort: { name: "video", type: "video" },
    })
    const oneCandidate = [{ to: "experiment", toPort: "video" }]
    expect(
      resolveCanvasPorts(
        "gen_video",
        "variant_experiment",
        oneCandidate,
        "experiment",
      ),
    ).toMatchObject({ toPort: { name: "video", multiple: true } })
    expect(
      resolveCanvasPorts("media_qa", "publish_video", [], "publish"),
    ).toMatchObject({ toPort: { name: "qa", type: "qa" } })
    expect(
      resolveCanvasPorts(
        "variant_experiment",
        "publish_video",
        [],
        "publish",
      ),
    ).toMatchObject({ toPort: { name: "experiment", type: "experiment" } })
  })
})
