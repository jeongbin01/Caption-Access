/**
 * Caption style model — fully independent from the UI theme.
 * Styles are applied as scoped `--caption-*` CSS variables on the caption overlay only.
 */
import { z } from "zod"
import { normalizeHex } from "@/lib/color/convert"

const hex = z.string().transform((value, ctx) => {
  const normalized = value.trim().startsWith("#") ? normalizeHex(value) : null
  if (!normalized) {
    ctx.addIssue({ code: "custom", message: "올바르지 않은 색상 값입니다." })
    return z.NEVER
  }
  return normalized
})
const num = (min: number, max: number, fallback: number) => z.number().min(min).max(max).catch(fallback)

export const CAPTION_FONTS = {
  sans: { label: "고딕 (Noto Sans KR)", stack: `"Noto Sans KR", "Apple SD Gothic Neo", "Malgun Gothic", system-ui, sans-serif` },
  legible: { label: "가독성 강화 (Atkinson Hyperlegible)", stack: `"Atkinson Hyperlegible", "Noto Sans KR", system-ui, sans-serif` },
  serif: { label: "명조 (Noto Serif KR)", stack: `"Noto Serif KR", "AppleMyungjo", "Batang", serif` },
  rounded: { label: "둥근 고딕 (시스템)", stack: `ui-rounded, "SF Pro Rounded", "Noto Sans KR", system-ui, sans-serif` },
  mono: { label: "고정폭 (시스템)", stack: `ui-monospace, "D2Coding", "Cascadia Mono", "Noto Sans KR", monospace` },
} as const
export type CaptionFont = keyof typeof CAPTION_FONTS

export const MAX_SPEAKER_COLORS = 24

export const DEFAULT_CAPTION_STYLE = {
  fontFamily: "sans" as CaptionFont,
  fontScale: 1,
  fontWeight: 600,
  textColor: "#ffffff",
  backgroundColor: "#000000",
  backgroundOpacity: 0.75,
  backgroundMode: "line" as "line" | "block",
  outlineColor: "#000000",
  outlineWidth: 0,
  shadow: "soft" as "none" | "soft" | "strong",
  lineHeight: 1.4,
  letterSpacing: 0,
  textAlign: "center" as "left" | "center" | "right",
  position: "bottom" as "bottom" | "middle" | "top",
  offset: 8,
  maxWidth: 80,
  showSpeaker: true,
  defaultSpeakerColor: "#ffffff",
  speakerColors: [
    { name: "지훈", color: "#8fd3ff" },
    { name: "민지", color: "#ffd166" },
  ],
  effectColor: "#d6d6d6",
  musicColor: "#c4b5fd",
}

export const captionStyleSchema = z.object({
  fontFamily: z.enum(Object.keys(CAPTION_FONTS) as [CaptionFont, ...CaptionFont[]]).catch(DEFAULT_CAPTION_STYLE.fontFamily),
  fontScale: num(0.5, 2.5, DEFAULT_CAPTION_STYLE.fontScale),
  fontWeight: z.union([z.literal(400), z.literal(500), z.literal(600), z.literal(700), z.literal(800)]).catch(600),
  textColor: hex.catch(DEFAULT_CAPTION_STYLE.textColor),
  backgroundColor: hex.catch(DEFAULT_CAPTION_STYLE.backgroundColor),
  backgroundOpacity: num(0, 1, DEFAULT_CAPTION_STYLE.backgroundOpacity),
  backgroundMode: z.enum(["line", "block"]).catch("line"),
  outlineColor: hex.catch(DEFAULT_CAPTION_STYLE.outlineColor),
  outlineWidth: num(0, 6, 0),
  shadow: z.enum(["none", "soft", "strong"]).catch("soft"),
  lineHeight: num(1, 2.2, DEFAULT_CAPTION_STYLE.lineHeight),
  letterSpacing: num(-0.05, 0.3, 0),
  textAlign: z.enum(["left", "center", "right"]).catch("center"),
  position: z.enum(["bottom", "middle", "top"]).catch("bottom"),
  offset: num(0, 40, DEFAULT_CAPTION_STYLE.offset),
  maxWidth: num(30, 100, DEFAULT_CAPTION_STYLE.maxWidth),
  showSpeaker: z.boolean().catch(true),
  defaultSpeakerColor: hex.catch(DEFAULT_CAPTION_STYLE.defaultSpeakerColor),
  speakerColors: z
    .array(z.object({ name: z.string().trim().min(1).max(20), color: hex }))
    .max(MAX_SPEAKER_COLORS)
    .catch(DEFAULT_CAPTION_STYLE.speakerColors),
  effectColor: hex.catch(DEFAULT_CAPTION_STYLE.effectColor),
  musicColor: hex.catch(DEFAULT_CAPTION_STYLE.musicColor),
})

export type CaptionStyle = z.infer<typeof captionStyleSchema>

export const savedCaptionStyleSchema = z.object({
  id: z.string().min(1).max(64),
  name: z.string().trim().min(1).max(40),
  style: captionStyleSchema,
  createdAt: z.number().catch(() => Date.now()),
  updatedAt: z.number().catch(() => Date.now()),
})
export type SavedCaptionStyle = z.infer<typeof savedCaptionStyleSchema>

export const captionStoreFileSchema = z.object({
  version: z.literal(1),
  current: captionStyleSchema,
  baseId: z.string().nullable().catch(null),
  saved: z.array(z.unknown()).catch([]),
})

const preset = (id: string, name: string, description: string, patch: Partial<CaptionStyle>) => ({
  id,
  name,
  description,
  style: { ...DEFAULT_CAPTION_STYLE, ...patch } as CaptionStyle,
})

/** Read-only starting points. Applying one copies it into the editable current style. */
export const CAPTION_PRESETS = [
  preset("preset-default", "기본", "흰 글자 · 반투명 검정 배경", {}),
  preset("preset-high-contrast", "고대비", "노란 글자 · 불투명 검정 배경 · 굵게", { textColor: "#ffe14d", backgroundOpacity: 1, fontWeight: 700, defaultSpeakerColor: "#ffe14d", shadow: "none" }),
  preset("preset-large", "큰 글씨", "1.5배 크기 · 넉넉한 줄 간격", { fontScale: 1.5, lineHeight: 1.55, fontWeight: 700 }),
  preset("preset-low-vision", "저시력", "1.8배 · 불투명 배경 · 가독성 글꼴", { fontScale: 1.8, fontFamily: "legible", fontWeight: 700, backgroundOpacity: 1, lineHeight: 1.5, letterSpacing: 0.02, maxWidth: 90 }),
  preset("preset-outline", "외곽선", "배경 없이 굵은 검정 외곽선", { backgroundOpacity: 0, outlineWidth: 3, outlineColor: "#000000", shadow: "strong", fontWeight: 700 }),
  preset("preset-light-box", "밝은 상자", "검정 글자 · 흰 상자 배경", { textColor: "#111111", backgroundColor: "#ffffff", backgroundOpacity: 0.92, backgroundMode: "block", shadow: "none", defaultSpeakerColor: "#111111", effectColor: "#333333", musicColor: "#5b21b6", speakerColors: [{ name: "지훈", color: "#0b5cad" }, { name: "민지", color: "#8a4b00" }] }),
]

export const CAPTION_FONT_IMPORT_FAMILIES = ["Noto Serif KR", "Atkinson Hyperlegible"]

/* ---------- CSS ---------- */

export function hexWithAlpha(hexColor: string, alpha: number) {
  const value = Number.parseInt(hexColor.slice(1), 16)
  return `rgb(${(value >> 16) & 255} ${(value >> 8) & 255} ${value & 255} / ${Math.round(Math.min(1, Math.max(0, alpha)) * 1000) / 1000})`
}

const SHADOWS: Record<CaptionStyle["shadow"], string> = {
  none: "none",
  soft: "0 1px 3px rgb(0 0 0 / .65)",
  strong: "0 0 2px rgb(0 0 0 / .95), 0 2px 4px rgb(0 0 0 / .9), 0 0 12px rgb(0 0 0 / .6)",
}

export function speakerColor(style: CaptionStyle, speaker?: string) {
  if (!speaker) return style.defaultSpeakerColor
  return style.speakerColors.find(entry => entry.name === speaker)?.color ?? style.defaultSpeakerColor
}

export function captionCssVariables(style: CaptionStyle): Record<string, string> {
  return {
    "--caption-font": CAPTION_FONTS[style.fontFamily].stack,
    "--caption-scale": String(style.fontScale),
    "--caption-weight": String(style.fontWeight),
    "--caption-text": style.textColor,
    "--caption-background": hexWithAlpha(style.backgroundColor, style.backgroundOpacity),
    "--caption-speaker": style.defaultSpeakerColor,
    "--caption-effect": style.effectColor,
    "--caption-music": style.musicColor,
    "--caption-outline": style.outlineColor,
    "--caption-outline-width": `${style.outlineWidth}px`,
    "--caption-shadow": SHADOWS[style.shadow],
    "--caption-line-height": String(style.lineHeight),
    "--caption-letter-spacing": `${style.letterSpacing}em`,
    "--caption-max-width": `${style.maxWidth}%`,
  }
}
