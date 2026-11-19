/**
 * WCAG 2.x contrast helpers.
 * The user's chosen color is never mutated: helpers return *suggested* colors.
 */
import { hexToOklch, hexToRgb, oklchToHex } from "./convert"

export const CONTRAST = {
  /** 1.4.3 normal text */
  text: 4.5,
  /** 1.4.3 large text (≥24px or ≥18.66px bold) */
  largeText: 3,
  /** 1.4.11 non-text: focus indicators, control boundaries, state */
  ui: 3,
} as const

export type ContrastLevel = keyof typeof CONTRAST
export type ContrastRating = "AAA" | "AA" | "AA-large" | "fail"

const channel = (value: number) => {
  const c = value / 255
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
}

export function relativeLuminance(hex: string) {
  const { r, g, b } = hexToRgb(hex)
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
}

export function contrastRatio(a: string, b: string) {
  const la = relativeLuminance(a), lb = relativeLuminance(b)
  const [light, dark] = la > lb ? [la, lb] : [lb, la]
  return (light + 0.05) / (dark + 0.05)
}

export function rateContrast(ratio: number): ContrastRating {
  if (ratio >= 7) return "AAA"
  if (ratio >= 4.5) return "AA"
  if (ratio >= 3) return "AA-large"
  return "fail"
}

export function meets(ratio: number, level: ContrastLevel) {
  // Compare with a tiny epsilon so 4.4999 rounding noise does not flip results.
  return ratio + 1e-6 >= CONTRAST[level]
}

/** Formats a ratio the way WCAG tools usually show it, e.g. "4.52:1". */
export const formatRatio = (ratio: number) => `${(Math.floor(ratio * 100) / 100).toFixed(2)}:1`

/** Picks pure white or near-black text, whichever contrasts more with `background`. */
export function readableOn(background: string, light = "#ffffff", dark = "#0b0b0e") {
  return contrastRatio(light, background) >= contrastRatio(dark, background) ? light : dark
}

/**
 * Finds the color closest to `foreground` (same hue and chroma, shifted lightness)
 * that reaches `target` contrast against `background`. Returns null if impossible.
 */
export function suggestAccessibleColor(foreground: string, background: string, target: number = CONTRAST.text): string | null {
  if (contrastRatio(foreground, background) + 1e-6 >= target) return foreground
  const base = hexToOklch(foreground)
  const bgLum = relativeLuminance(background)
  // Try both directions; prefer the one requiring the smaller lightness change.
  const candidates: { hex: string; delta: number }[] = []
  for (const direction of [1, -1] as const) {
    let found: string | null = null
    for (let step = 1; step <= 100; step++) {
      const l = base.l + direction * step * 0.01
      if (l < 0 || l > 1) break
      const hex = oklchToHex({ ...base, l })
      if (contrastRatio(hex, background) + 1e-6 >= target) { found = hex; candidates.push({ hex, delta: step }); break }
    }
    if (!found) {
      const extreme = direction === 1 ? "#ffffff" : "#000000"
      if (contrastRatio(extreme, background) >= target) candidates.push({ hex: extreme, delta: 101 })
    }
  }
  if (!candidates.length) return null
  // When deltas tie, move away from the background's luminance.
  candidates.sort((a, b) => a.delta - b.delta || (bgLum < 0.18 ? relativeLuminance(b.hex) - relativeLuminance(a.hex) : relativeLuminance(a.hex) - relativeLuminance(b.hex)))
  return candidates[0].hex
}
