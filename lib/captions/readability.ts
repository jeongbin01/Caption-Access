/**
 * Caption readability over unknown video content.
 * A semi-transparent caption background is composited over three representative
 * video frames (dark, mid-grey, bright); the *worst* case is reported.
 */
import { CONTRAST, contrastRatio, suggestAccessibleColor } from "@/lib/color/contrast"
import { mixHex } from "@/lib/color/convert"
import type { CaptionStyle } from "./style"

export const VIDEO_BACKDROPS = [
  { id: "dark", label: "어두운 장면", color: "#000000" },
  { id: "mid", label: "중간 밝기 장면", color: "#808080" },
  { id: "bright", label: "밝은 장면", color: "#ffffff" },
] as const

export type ReadabilityRole = { id: string; label: string; color: string; key: "textColor" | "effectColor" | "musicColor" | "defaultSpeakerColor" | `speaker:${string}` }

export type ReadabilityResult = ReadabilityRole & {
  worstRatio: number
  worstBackdrop: string
  pass: boolean
  /** Outline/shadow give a strong edge even when the background is see-through. */
  supportedByOutline: boolean
  suggestion: string | null
}

export const compositeBackground = (style: CaptionStyle, backdrop: string) => mixHex(backdrop, style.backgroundColor, style.backgroundOpacity)

export function captionRoles(style: CaptionStyle): ReadabilityRole[] {
  const roles: ReadabilityRole[] = [
    { id: "text", label: "자막 글자", color: style.textColor, key: "textColor" },
    { id: "effect", label: "효과음 자막", color: style.effectColor, key: "effectColor" },
    { id: "music", label: "음악 자막", color: style.musicColor, key: "musicColor" },
  ]
  if (style.showSpeaker) {
    roles.push({ id: "speaker-default", label: "기본 화자 이름", color: style.defaultSpeakerColor, key: "defaultSpeakerColor" })
    for (const entry of style.speakerColors) roles.push({ id: `speaker-${entry.name}`, label: `화자 ‘${entry.name}’`, color: entry.color, key: `speaker:${entry.name}` })
  }
  return roles
}

export function checkCaptionReadability(style: CaptionStyle): ReadabilityResult[] {
  const backgrounds = VIDEO_BACKDROPS.map(backdrop => ({ ...backdrop, composite: compositeBackground(style, backdrop.color) }))
  const outlined = style.outlineWidth >= 1.5 || style.shadow === "strong"
  return captionRoles(style).map(role => {
    let worst = backgrounds[0]
    let worstRatio = Infinity
    for (const background of backgrounds) {
      const ratio = contrastRatio(role.color, background.composite)
      if (ratio < worstRatio) { worstRatio = ratio; worst = background }
    }
    const pass = worstRatio + 1e-6 >= CONTRAST.text
    const edgeColor = style.outlineWidth >= 1.5 ? style.outlineColor : "#000000"
    const supportedByOutline = !pass && outlined && contrastRatio(role.color, edgeColor) >= CONTRAST.text
    return {
      ...role,
      worstRatio,
      worstBackdrop: worst.label,
      pass,
      supportedByOutline,
      suggestion: pass ? null : suggestAccessibleColor(role.color, worst.composite, CONTRAST.text),
    }
  })
}

/** Smallest background opacity (5% steps) at which every role passes, or null. */
export function minimumBackgroundOpacity(style: CaptionStyle): number | null {
  for (let step = Math.ceil(style.backgroundOpacity * 20); step <= 20; step++) {
    const candidate = { ...style, backgroundOpacity: step / 20 }
    if (checkCaptionReadability(candidate).every(result => result.pass)) return step / 20
  }
  return null
}
