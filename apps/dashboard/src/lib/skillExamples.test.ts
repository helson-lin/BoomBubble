import { describe, expect, it } from "vitest"

import {
  SKILL_EXAMPLES,
  SKILL_WRITING_GUIDE,
  cloneSkillExampleManifest,
} from "@/lib/skillExamples"

describe("skillExamples", () => {
  it("exposes a non-empty writing guide and examples", () => {
    expect(SKILL_WRITING_GUIDE.length).toBeGreaterThanOrEqual(5)
    expect(SKILL_EXAMPLES.length).toBeGreaterThanOrEqual(3)
  })

  it("keeps example manifests schema-compatible and self-consistent", () => {
    for (const example of SKILL_EXAMPLES) {
      const m = example.manifest
      expect(m.schema_version).toBe(1)
      expect(m.name.trim().length).toBeGreaterThan(0)
      expect(m.instructions.trim().length).toBeGreaterThan(20)
      expect(m.allowed_capabilities.length).toBeGreaterThan(0)
      expect(m.allowed_node_kinds.length).toBeGreaterThan(0)
      if (m.allowed_node_kinds.length > 0) {
        expect(m.allowed_capabilities).toContain("canvas.node.execute")
      }
      if (m.style?.mode === "locked") {
        expect((m.style.style_bible || "").trim().length).toBeGreaterThan(0)
      }
      expect(m.cost_policy?.max_media_tasks).toBeGreaterThanOrEqual(1)
      expect(m.cost_policy?.confirmation_cny).toBeGreaterThanOrEqual(0)
      const clone = cloneSkillExampleManifest(example)
      expect(clone).toEqual(m)
      clone.name = "mutated"
      expect(example.manifest.name).not.toBe("mutated")
    }
  })
})
