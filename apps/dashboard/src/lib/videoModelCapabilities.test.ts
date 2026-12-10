import { describe, expect, it } from "vitest"

import type { MediaModelItem } from "@/lib/api"
import {
  preferredVideoParameters,
  videoAspectRatios,
  videoDurationOptions,
  videoResolutionOptions,
} from "@/lib/videoModelCapabilities"

const minimax: MediaModelItem = {
  id: "MiniMax-Hailuo-2.3-Fast",
  label: "MiniMax Hailuo 2.3 Fast",
  duration_options: [6, 10],
  default_duration: 6,
  resolutions: ["768P", "1080P"],
  default_resolution: "768P",
  resolution_duration_options: { "768P": [6, 10], "1080P": [6] },
  aspect_ratios: [],
  modes: ["first_frame"],
}

describe("video model capabilities", () => {
  it("filters duration and resolution as one supported combination", () => {
    expect(videoDurationOptions(minimax, "1080P")).toEqual([6])
    expect(videoResolutionOptions(minimax, 10)).toEqual(["768P"])
  })

  it("repairs parameters when switching from another model", () => {
    expect(
      preferredVideoParameters(minimax, {
        videoResolution: "720p",
        durationSec: 15,
        aspectRatio: "9:16",
        videoMode: "reference",
      }),
    ).toEqual({
      videoResolution: "768P",
      durationSec: 6,
      aspectRatio: undefined,
      videoMode: "first_frame",
    })
  })

  it("does not expose an aspect-ratio control for reference-driven models", () => {
    expect(videoAspectRatios(minimax)).toEqual([])
  })
})
