import { describe, expect, it } from "vitest"

import { taskArtifacts } from "@/lib/pipeline"

describe("taskArtifacts", () => {
  it("shows truthful variant manifests instead of unrelated video artifacts", () => {
    const manifest = {
      artifact_type: "variant_manifest",
      uri: "file:///variants/manifest.json",
    }
    const video = { artifact_type: "video", uri: "file:///render/final.mp4" }

    expect(taskArtifacts("generate_variants", [video, manifest])).toEqual([manifest])
  })
})
