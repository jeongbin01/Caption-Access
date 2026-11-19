/**
 * Color conversion and parsing utilities.
 * Pure functions with no DOM access so they can run on the server and in tests.
 * All public "hex" values are normalized to lowercase #rrggbb.
 */

export type Rgb = { r: number; g: number; b: number }
export type Hsl = { h: number; s: number; l: number }
export type Hsv = { h: number; s: number; v: number }
export type Oklch = { l: number; c: number; h: number }

export type ParseResult = { ok: true; hex: string } | { ok: false; error: string }

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value))
const round = (value: number, digits = 0) => {
  const factor = 10 ** digits
  return Math.round(value * factor) / factor
}

const HEX_PATTERN = /^#?([0-9a-f]{3}|[0-9a-f]{4}|[0-9a-f]{6}|[0-9a-f]{8})$/i

export function isHex(value: unknown): value is string {
  return typeof value === "string" && /^#[0-9a-f]{6}$/.test(value)
}

/** Accepts #rgb, #rgba, #rrggbb, #rrggbbaa (alpha is discarded). */
export function normalizeHex(input: string): string | null {
  const match = HEX_PATTERN.exec(input.trim())
  if (!match) return null
  let digits = match[1].toLowerCase()
  if (digits.length === 3 || digits.length === 4) digits = digits.slice(0, 3).split("").map(d => d + d).join("")
  return `#${digits.slice(0, 6)}`
}

export function hexToRgb(hex: string): Rgb {
  const normalized = normalizeHex(hex)
  if (!normalized) throw new Error(`Invalid hex color: ${hex}`)
  const value = Number.parseInt(normalized.slice(1), 16)
  return { r: (value >> 16) & 255, g: (value >> 8) & 255, b: value & 255 }
}

export function rgbToHex({ r, g, b }: Rgb): string {
  return `#${[r, g, b].map(channel => clamp(Math.round(channel), 0, 255).toString(16).padStart(2, "0")).join("")}`
}

export function rgbToHsl({ r, g, b }: Rgb): Hsl {
  const rn = r / 255, gn = g / 255, bn = b / 255
  const max = Math.max(rn, gn, bn), min = Math.min(rn, gn, bn)
  const l = (max + min) / 2
  const d = max - min
  if (d === 0) return { h: 0, s: 0, l: round(l * 100, 1) }
  const s = d / (1 - Math.abs(2 * l - 1))
  let h: number
  if (max === rn) h = ((gn - bn) / d) % 6
  else if (max === gn) h = (bn - rn) / d + 2
  else h = (rn - gn) / d + 4
  h = (h * 60 + 360) % 360
  return { h: round(h, 1), s: round(s * 100, 1), l: round(l * 100, 1) }
}

export function hslToRgb({ h, s, l }: Hsl): Rgb {
  const sn = clamp(s, 0, 100) / 100, ln = clamp(l, 0, 100) / 100
  const hn = ((h % 360) + 360) % 360
  const c = (1 - Math.abs(2 * ln - 1)) * sn
  const x = c * (1 - Math.abs(((hn / 60) % 2) - 1))
  const m = ln - c / 2
  const [r1, g1, b1] =
    hn < 60 ? [c, x, 0] : hn < 120 ? [x, c, 0] : hn < 180 ? [0, c, x] : hn < 240 ? [0, x, c] : hn < 300 ? [x, 0, c] : [c, 0, x]
  return { r: (r1 + m) * 255, g: (g1 + m) * 255, b: (b1 + m) * 255 }
}

export function rgbToHsv({ r, g, b }: Rgb): Hsv {
  const rn = r / 255, gn = g / 255, bn = b / 255
  const max = Math.max(rn, gn, bn), min = Math.min(rn, gn, bn)
  const d = max - min
  let h = 0
  if (d !== 0) {
    if (max === rn) h = ((gn - bn) / d) % 6
    else if (max === gn) h = (bn - rn) / d + 2
    else h = (rn - gn) / d + 4
    h = (h * 60 + 360) % 360
  }
  return { h, s: max === 0 ? 0 : (d / max) * 100, v: max * 100 }
}

export function hsvToRgb({ h, s, v }: Hsv): Rgb {
  const sn = clamp(s, 0, 100) / 100, vn = clamp(v, 0, 100) / 100
  const hn = ((h % 360) + 360) % 360
  const c = vn * sn
  const x = c * (1 - Math.abs(((hn / 60) % 2) - 1))
  const m = vn - c
  const [r1, g1, b1] =
    hn < 60 ? [c, x, 0] : hn < 120 ? [x, c, 0] : hn < 180 ? [0, c, x] : hn < 240 ? [0, x, c] : hn < 300 ? [x, 0, c] : [c, 0, x]
  return { r: (r1 + m) * 255, g: (g1 + m) * 255, b: (b1 + m) * 255 }
}

/* ---------- OKLCH (perceptual) ---------- */

const toLinear = (channel: number) => {
  const c = channel / 255
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
}
const fromLinear = (channel: number) => {
  const c = channel <= 0.0031308 ? channel * 12.92 : 1.055 * channel ** (1 / 2.4) - 0.055
  return c * 255
}

export function rgbToOklch(rgb: Rgb): Oklch {
  const r = toLinear(rgb.r), g = toLinear(rgb.g), b = toLinear(rgb.b)
  const l_ = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
  const m_ = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
  const s_ = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
  const L = 0.2104542553 * l_ + 0.793617785 * m_ - 0.0040720468 * s_
  const A = 1.9779984951 * l_ - 2.428592205 * m_ + 0.4505937099 * s_
  const B = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.808675766 * s_
  const c = Math.sqrt(A * A + B * B)
  const h = c < 1e-4 ? 0 : ((Math.atan2(B, A) * 180) / Math.PI + 360) % 360
  return { l: L, c, h }
}

function oklchToLinear({ l, c, h }: Oklch) {
  const hr = (h * Math.PI) / 180
  const A = c * Math.cos(hr), B = c * Math.sin(hr)
  const l_ = (l + 0.3963377774 * A + 0.2158037573 * B) ** 3
  const m_ = (l - 0.1055613458 * A - 0.0638541728 * B) ** 3
  const s_ = (l - 0.0894841775 * A - 1.291485548 * B) ** 3
  return {
    r: 4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
    g: -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
    b: -0.0041960863 * l_ - 0.7034186147 * m_ + 1.707614701 * s_,
  }
}

const inGamut = ({ r, g, b }: { r: number; g: number; b: number }) =>
  [r, g, b].every(channel => channel >= -1e-4 && channel <= 1 + 1e-4)

/** Converts OKLCH to sRGB, reducing chroma until the color fits the sRGB gamut. */
export function oklchToRgb(color: Oklch): Rgb {
  const target = { l: clamp(color.l, 0, 1), c: Math.max(0, color.c), h: color.h }
  let linear = oklchToLinear(target)
  if (!inGamut(linear)) {
    let low = 0, high = target.c
    for (let i = 0; i < 24; i++) {
      const mid = (low + high) / 2
      if (inGamut(oklchToLinear({ ...target, c: mid }))) low = mid
      else high = mid
    }
    linear = oklchToLinear({ ...target, c: low })
  }
  return { r: fromLinear(clamp(linear.r, 0, 1)), g: fromLinear(clamp(linear.g, 0, 1)), b: fromLinear(clamp(linear.b, 0, 1)) }
}

export const hexToOklch = (hex: string) => rgbToOklch(hexToRgb(hex))
export const oklchToHex = (color: Oklch) => rgbToHex(oklchToRgb(color))

/* ---------- Formatting & parsing user input ---------- */

export function formatRgb(hex: string) {
  const { r, g, b } = hexToRgb(hex)
  return `rgb(${r}, ${g}, ${b})`
}

export function formatHsl(hex: string) {
  const { h, s, l } = rgbToHsl(hexToRgb(hex))
  return `hsl(${Math.round(h)}, ${Math.round(s)}%, ${Math.round(l)}%)`
}

const NUMBER = String.raw`\s*(-?\d+(?:\.\d+)?)\s*`
const RGB_PATTERN = new RegExp(String.raw`^rgba?\(${NUMBER},${NUMBER},${NUMBER}(?:,${NUMBER})?\)$`, "i")
const RGB_SPACE_PATTERN = new RegExp(String.raw`^rgba?\(${NUMBER}\s${NUMBER}\s${NUMBER}(?:\/${NUMBER}%?)?\)$`, "i")
const HSL_PATTERN = new RegExp(String.raw`^hsla?\(${NUMBER}(?:deg)?,${NUMBER}%?,${NUMBER}%?(?:,${NUMBER})?\)$`, "i")
const HSL_SPACE_PATTERN = new RegExp(String.raw`^hsla?\(${NUMBER}(?:deg)?\s${NUMBER}%?\s${NUMBER}%?(?:\/${NUMBER}%?)?\)$`, "i")

export function validateRgb(r: number, g: number, b: number): ParseResult {
  for (const [label, value] of [["R", r], ["G", g], ["B", b]] as const) {
    if (!Number.isFinite(value)) return { ok: false, error: `${label} 값을 숫자로 입력해 주세요.` }
    if (value < 0 || value > 255) return { ok: false, error: `${label} 값은 0~255 사이여야 해요.` }
  }
  return { ok: true, hex: rgbToHex({ r, g, b }) }
}

export function validateHsl(h: number, s: number, l: number): ParseResult {
  if (![h, s, l].every(Number.isFinite)) return { ok: false, error: "H, S, L 값을 숫자로 입력해 주세요." }
  if (h < 0 || h > 360) return { ok: false, error: "H(색상) 값은 0~360 사이여야 해요." }
  if (s < 0 || s > 100) return { ok: false, error: "S(채도) 값은 0~100 사이여야 해요." }
  if (l < 0 || l > 100) return { ok: false, error: "L(밝기) 값은 0~100 사이여야 해요." }
  return { ok: true, hex: rgbToHex(hslToRgb({ h, s, l })) }
}

/** Parses HEX, rgb() or hsl() user input. Returns a Korean error message on failure. */
export function parseColor(input: string): ParseResult {
  const value = input.trim()
  if (!value) return { ok: false, error: "색상 값을 입력해 주세요." }
  const hex = normalizeHex(value)
  if (hex) return { ok: true, hex }
  const rgb = RGB_PATTERN.exec(value) ?? RGB_SPACE_PATTERN.exec(value)
  if (rgb) return validateRgb(Number(rgb[1]), Number(rgb[2]), Number(rgb[3]))
  const hsl = HSL_PATTERN.exec(value) ?? HSL_SPACE_PATTERN.exec(value)
  if (hsl) return validateHsl(Number(hsl[1]), Number(hsl[2]), Number(hsl[3]))
  if (value.startsWith("#") || /^[0-9a-f]+$/i.test(value)) return { ok: false, error: "HEX 코드는 #RGB 또는 #RRGGBB 형식이어야 해요." }
  return { ok: false, error: "HEX, rgb(), hsl() 형식 중 하나로 입력해 주세요." }
}

/** Mixes two hex colors in sRGB space; amount 0 → a, 1 → b. */
export function mixHex(a: string, b: string, amount: number) {
  const ca = hexToRgb(a), cb = hexToRgb(b)
  const t = clamp(amount, 0, 1)
  return rgbToHex({ r: ca.r + (cb.r - ca.r) * t, g: ca.g + (cb.g - ca.g) * t, b: ca.b + (cb.b - ca.b) * t })
}
