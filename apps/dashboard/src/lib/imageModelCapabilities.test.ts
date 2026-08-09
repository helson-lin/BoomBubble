import { describe, expect, it } from "vitest"

import type { MediaModelItem } from "@/lib/api"
import {
  imageAspectRatios,
  preferredImageParameters,
} from "@/lib/imageModelCapabilities"

const gptImage2: MediaModelItem = {
  id: "gpt-image-2",
  label: "GPT-Image-2",
  resolutions: ["1k", "2k", "4k"],
  default_resolution: "1k",
  aspect_ratios: ["auto", "1:1", "16:9", "9:16"],
}

describe("APIMart image capabilities", () => {
  it("keeps supported values", () => {
    expect(
      preferredImageParameters(gptImage2, {
        imageSize: "4k",
        aspectRatio: "16:9",
      }),
    ).toEqual({ imageSize: "4k", aspectRatio: "16:9" })
  })

  it("repairs values that another model does not support", () => {
    expect(
      preferredImageParameters(gptImage2, {
        imageSize: "8k",
        aspectRatio: "1:8",
      }),
    ).toEqual({ imageSize: "1k", aspectRatio: "9:16" })
  })

  it("uses the existing canvas ratios for models without a catalog row", () => {
    expect(imageAspectRatios(undefined)).toEqual([
      "9:16",
      "16:9",
      "1:1",
      "3:4",
      "4:3",
    ])
  })
})
