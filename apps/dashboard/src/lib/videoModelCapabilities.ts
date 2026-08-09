import type { MediaModelItem } from "@/lib/api"

const FALLBACK_ASPECT_RATIOS = ["9:16", "16:9", "1:1", "3:4", "4:3"]
const FALLBACK_DURATIONS = [5, 8, 10, 12, 15]

export type VideoParameterValues = {
  videoResolution?: string
  durationSec?: number
  aspectRatio?: string
  videoMode?: string
}

export function videoAspectRatios(model?: MediaModelItem): string[] {
  return model?.aspect_ratios === undefined
    ? [...FALLBACK_ASPECT_RATIOS]
    : [...model.aspect_ratios]
}

export function videoDurationOptions(
  model?: MediaModelItem,
  resolution?: string,
): number[] {
  const mapped = resolution
    ? model?.resolution_duration_options?.[resolution]
    : undefined
  if (mapped?.length) return [...mapped]
  if (model?.duration_options?.length) return [...model.duration_options]
  if (
    typeof model?.duration_min === "number" &&
    typeof model.duration_max === "number"
  ) {
    return Array.from(
      { length: model.duration_max - model.duration_min + 1 },
      (_, index) => model.duration_min! + index,
    )
  }
  return [...FALLBACK_DURATIONS]
}

export function videoResolutionOptions(
  model?: MediaModelItem,
  duration?: number,
): string[] {
  const resolutions = [...(model?.resolutions || [])]
  if (duration === undefined || !model?.resolution_duration_options) {
    return resolutions
  }
  const compatible = resolutions.filter((resolution) =>
    model.resolution_duration_options?.[resolution]?.includes(duration),
  )
  // An old invalid node must still expose choices so the user can repair it.
  return compatible.length ? compatible : resolutions
}

export function preferredVideoParameters(
  model?: MediaModelItem,
  current: VideoParameterValues = {},
): VideoParameterValues {
  const allResolutions = [...(model?.resolutions || [])]
  const resolution = allResolutions.includes(current.videoResolution || "")
    ? current.videoResolution
    : allResolutions.includes(model?.default_resolution || "")
      ? model?.default_resolution
      : allResolutions[0]
  const durations = videoDurationOptions(model, resolution)
  const duration = durations.includes(current.durationSec || -1)
    ? current.durationSec
    : durations.includes(model?.default_duration || -1)
      ? model?.default_duration
      : durations[0]
  const ratios = videoAspectRatios(model)
  const aspectRatio = ratios.includes(current.aspectRatio || "")
    ? current.aspectRatio
    : ratios.includes("9:16")
      ? "9:16"
      : ratios[0]
  const modes = model?.modes || []
  const videoMode = modes.includes(current.videoMode || "")
    ? current.videoMode
    : modes[0]
  return {
    videoResolution: resolution,
    durationSec: duration,
    aspectRatio,
    videoMode,
  }
}

export function aspectRatioLabel(ratio: string): string {
  return (
    {
      "9:16": "9:16 竖屏",
      "16:9": "16:9 横屏",
      "1:1": "1:1 方图",
      "3:4": "3:4",
      "4:3": "4:3",
      "21:9": "21:9 超宽屏",
      adaptive: "自适应",
    }[ratio] || ratio
  )
}
