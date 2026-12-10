import type { MediaModelItem } from "@/lib/api"

const FALLBACK_ASPECT_RATIOS = ["9:16", "16:9", "1:1", "3:4", "4:3"]

export type ImageParameterValues = {
  imageSize?: string
  aspectRatio?: string
}

export function imageAspectRatios(model?: MediaModelItem): string[] {
  return model?.aspect_ratios === undefined
    ? [...FALLBACK_ASPECT_RATIOS]
    : [...model.aspect_ratios]
}

export function preferredImageParameters(
  model?: MediaModelItem,
  current: ImageParameterValues = {},
): ImageParameterValues {
  const resolutions = [...(model?.resolutions || [])]
  const imageSize = resolutions.includes(current.imageSize || "")
    ? current.imageSize
    : resolutions.includes(model?.default_resolution || "")
      ? model?.default_resolution
      : resolutions[0]
  const ratios = imageAspectRatios(model)
  const aspectRatio = ratios.includes(current.aspectRatio || "")
    ? current.aspectRatio
    : ratios.includes("9:16")
      ? "9:16"
      : ratios.find((ratio) => ratio !== "auto") || ratios[0]
  return { imageSize, aspectRatio }
}
