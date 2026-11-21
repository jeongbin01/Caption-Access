/**
 * Palette generation and CSS-variable mapping.
 *
 * Pipeline (never mutates user input):
 *   generatePalette(seed, mode)  → automatic tokens from one brand color
 *   resolveTokens(...)           → manual overrides win over generated values
 *   applyAutoContrast(...)       → optional, derived layer; returns adjusted copy + report
 */
import { CONTRAST, contrastRatio, meets, readableOn, suggestAccessibleColor } from "@/lib/color/contrast"
import { hexToOklch, isHex, mixHex, oklchToHex, type Oklch } from "@/lib/color/convert"
import { ADJUSTABLE_FOREGROUNDS, CONTRAST_CHECKS, TOKEN_KEYS, type DisplayMode, type ThemeTokens, type TokenKey } from "./tokens"

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value))

/** Ensures a button-like background can carry readable text; shifts lightness only if needed. */
function accessibleFill(seed: Oklch, mode: DisplayMode) {
  const base = oklchToHex(seed)
  const fg = readableOn(base)
  if (contrastRatio(fg, base) >= CONTRAST.text) return { fill: base, fg }
  // Darken in dark UIs (white text), lighten in light UIs only if that reads better.
  for (let step = 1; step <= 60; step++) {
    const darker = oklchToHex({ ...seed, l: clamp(seed.l - step * 0.01, 0, 1) })
    if (contrastRatio("#ffffff", darker) >= CONTRAST.text) return { fill: darker, fg: "#ffffff" }
    if (mode === "light" || seed.l > 0.75) {
      const lighter = oklchToHex({ ...seed, l: clamp(seed.l + step * 0.01, 0, 1) })
      if (contrastRatio("#0b0b0e", lighter) >= CONTRAST.text) return { fill: lighter, fg: "#0b0b0e" }
    }
  }
  return { fill: base, fg }
}

export function generatePalette(seedHex: string, mode: DisplayMode): ThemeTokens {
  const seed = hexToOklch(seedHex)
  const h = seed.h
  // Neutral surfaces carry a faint tint of the brand hue so the UI feels related but calm.
  const tint = Math.min(seed.c, 0.2) * 0.06
  const n = (l: number, chromaScale = 1) => oklchToHex({ l, c: tint * chromaScale, h })
  const { fill: primary, fg: primaryForeground } = accessibleFill(seed, mode)
  const primaryL = hexToOklch(primary)
  // Hover/active move *away* from the text color so contrast only ever increases.
  const awayFromText = contrastRatio(primaryForeground, "#ffffff") > 1.5 ? 1 : -1
  const shade = (amount: number) => oklchToHex({ ...primaryL, l: clamp(primaryL.l + awayFromText * amount, 0, 1) })
  const vivid = (l: number, maxC = 0.17) => oklchToHex({ l, c: Math.min(seed.c, maxC), h })

  if (mode === "dark") {
    const background = n(0.16)
    const card = n(0.2)
    const tokens: ThemeTokens = {
      background,
      surface: n(0.185),
      card,
      sidebar: n(0.175),
      header: n(0.17),
      foreground: n(0.96, 0.4),
      mutedForeground: n(0.74, 0.8),
      border: n(0.3, 1.2),
      input: n(0.215),
      primary,
      primaryForeground,
      primaryHover: shade(0.05),
      primaryActive: shade(0.1),
      secondary: n(0.26, 1.4),
      secondaryForeground: n(0.95, 0.4),
      accent: oklchToHex({ l: 0.28, c: Math.min(seed.c, 0.2) * 0.35, h }),
      accentForeground: n(0.97, 0.3),
      link: vivid(0.8),
      ring: vivid(0.74),
      timeline: oklchToHex({ l: 0.34, c: Math.min(seed.c, 0.2) * 0.45, h }),
      progress: vivid(0.76),
    }
    return ensureGeneratedContrast(tokens)
  }

  const tokens: ThemeTokens = {
    background: n(0.985, 0.4),
    surface: n(0.965, 0.6),
    card: "#ffffff",
    sidebar: n(0.97, 0.6),
    header: n(0.99, 0.3),
    foreground: n(0.22, 1.5),
    mutedForeground: n(0.45, 1.5),
    border: n(0.89, 1.2),
    input: "#ffffff",
    primary,
    primaryForeground,
    primaryHover: shade(0.06),
    primaryActive: shade(0.12),
    secondary: n(0.93, 1.4),
    secondaryForeground: n(0.24, 1.5),
    accent: oklchToHex({ l: 0.94, c: Math.min(seed.c, 0.2) * 0.25, h }),
    accentForeground: n(0.24, 1.5),
    link: vivid(0.5, 0.2),
    ring: vivid(0.55, 0.2),
    timeline: oklchToHex({ l: 0.86, c: Math.min(seed.c, 0.2) * 0.4, h }),
    progress: vivid(0.52, 0.2),
  }
  return ensureGeneratedContrast(tokens)
}

/** Generated palettes always pass every check: fix any edge case (e.g. extreme seeds). */
function ensureGeneratedContrast(tokens: ThemeTokens): ThemeTokens {
  return applyAutoContrast(tokens).tokens
}

export function resolveTokens(seed: string, mode: DisplayMode, overrides: Partial<Record<TokenKey, string>>): ThemeTokens {
  const generated = generatePalette(seed, mode)
  const resolved = { ...generated }
  for (const key of TOKEN_KEYS) {
    const value = overrides[key]
    if (isHex(value)) resolved[key] = value
  }
  return resolved
}

export type ContrastResult = {
  id: string
  label: string
  fg: TokenKey
  bg: TokenKey
  ratio: number
  required: number
  pass: boolean
  suggestion: string | null
}

export function checkContrast(tokens: ThemeTokens): ContrastResult[] {
  return CONTRAST_CHECKS.map(check => {
    const ratio = contrastRatio(tokens[check.fg], tokens[check.bg])
    const pass = meets(ratio, check.level)
    return {
      id: check.id,
      label: check.label,
      fg: check.fg,
      bg: check.bg,
      ratio,
      required: CONTRAST[check.level],
      pass,
      suggestion: pass ? null : suggestAccessibleColor(tokens[check.fg], tokens[check.bg], CONTRAST[check.level]),
    }
  })
}

/**
 * Returns a corrected *copy* of the tokens. Only foreground-like tokens are adjusted,
 * and each one must satisfy every background it is checked against.
 */
export function applyAutoContrast(tokens: ThemeTokens): { tokens: ThemeTokens; adjusted: TokenKey[] } {
  const next = { ...tokens }
  const adjusted = new Set<TokenKey>()
  for (let pass = 0; pass < 3; pass++) {
    let changed = false
    for (const check of CONTRAST_CHECKS) {
      if (!ADJUSTABLE_FOREGROUNDS.has(check.fg)) continue
      const target = CONTRAST[check.level]
      if (meets(contrastRatio(next[check.fg], next[check.bg]), check.level)) continue
      // Work against the hardest background this token appears on.
      const backgrounds = CONTRAST_CHECKS.filter(c => c.fg === check.fg).map(c => next[c.bg])
      const hardest = backgrounds.reduce((worst, bg) => (contrastRatio(next[check.fg], bg) < contrastRatio(next[check.fg], worst) ? bg : worst))
      let candidate = suggestAccessibleColor(next[check.fg], hardest, target + 0.05)
      if (candidate && backgrounds.some(bg => contrastRatio(candidate!, bg) < target)) candidate = readableOn(hardest)
      if (candidate && candidate !== next[check.fg]) {
        next[check.fg] = candidate
        adjusted.add(check.fg)
        changed = true
      }
    }
    if (!changed) break
  }
  return { tokens: next, adjusted: [...adjusted] }
}

export const DESTRUCTIVE: Record<DisplayMode, { bg: string; fg: string }> = {
  dark: { bg: "#f87171", fg: "#1a0b0b" },
  light: { bg: "#c42b2b", fg: "#ffffff" },
}

/** Maps semantic tokens to the CSS variables consumed by shadcn/ui and app styles. */
export function toCssVariables(tokens: ThemeTokens, mode: DisplayMode): Record<string, string> {
  const elevated = mode === "dark" ? mixHex(tokens.card, "#ffffff", 0.04) : tokens.card
  return {
    "--background": tokens.background,
    "--foreground": tokens.foreground,
    "--surface": tokens.surface,
    "--card": tokens.card,
    "--card-foreground": tokens.foreground,
    "--popover": elevated,
    "--popover-foreground": tokens.foreground,
    "--primary": tokens.primary,
    "--primary-foreground": tokens.primaryForeground,
    "--primary-hover": tokens.primaryHover,
    "--primary-active": tokens.primaryActive,
    "--secondary": tokens.secondary,
    "--secondary-foreground": tokens.secondaryForeground,
    "--muted": tokens.surface,
    "--muted-foreground": tokens.mutedForeground,
    "--accent": tokens.accent,
    "--accent-foreground": tokens.accentForeground,
    "--destructive": DESTRUCTIVE[mode].bg,
    "--destructive-foreground": DESTRUCTIVE[mode].fg,
    "--border": tokens.border,
    // shadcn uses --input for form-control borders; background is a separate token.
    "--input": mixHex(tokens.border, tokens.foreground, 0.12),
    "--input-background": tokens.input,
    "--ring": tokens.ring,
    "--link": tokens.link,
    "--header": tokens.header,
    "--timeline": tokens.timeline,
    "--progress": tokens.progress,
    "--sidebar": tokens.sidebar,
    "--sidebar-foreground": tokens.foreground,
    "--sidebar-primary": tokens.primary,
    "--sidebar-primary-foreground": tokens.primaryForeground,
    "--sidebar-accent": tokens.accent,
    "--sidebar-accent-foreground": tokens.accentForeground,
    "--sidebar-border": tokens.border,
    "--sidebar-ring": tokens.ring,
    "--selection": mixHex(tokens.ring, tokens.background, 0.55),
  }
}
