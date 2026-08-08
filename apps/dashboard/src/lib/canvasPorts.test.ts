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

  it("uses the remaining frame port and blocks incompatible audio", () => {
    const existing = [{ to: "video", toPort: "first_frame" }]
    expect(
      resolveCanvasPorts("gen_image", "gen_video", existing, "video"),
    ).toMatchObject({ toPort: { name: "last_frame" } })
    expect(canConnectCanvasPorts("tts", "gen_video", [], "video")).toBe(false)
  })
})