import { describe, expect, it } from "vitest"
import { contrastRatio } from "@/lib/color/contrast"
import { applyAutoContrast, checkContrast, generatePalette, resolveTokens, toCssVariables } from "./palette"
import { TOKEN_KEYS } from "./tokens"

const seeds = ["#6d4fe0", "#7776f7", "#ff0000", "#ffff00", "#00ff88", "#0057ff", "#000000", "#ffffff", "#808080", "#f472b6", "#14b8a6", "#7c2d12"]

describe("generatePalette", () => {
  it.each(seeds.flatMap(seed => (["dark", "light"] as const).map(mode => [seed, mode] as const)))("%s (%s) produces every token and passes all checks", (seed, mode) => {
    const tokens = generatePalette(seed, mode)
    for (const key of TOKEN_KEYS) expect(tokens[key]).toMatch(/^#[0-9a-f]{6}$/)
    const failures = checkContrast(tokens).filter(result => !result.pass)
    expect(failures.map(f => `${f.label} ${f.ratio.toFixed(2)}`)).toEqual([])
  })

  it("keeps the default brand color when it is already accessible", () => {
    expect(generatePalette("#6d4fe0", "dark").primary).toBe("#6d4fe0")
  })

  it("darkens an inaccessible brand color for button fills", () => {
    const { primary, primaryForeground } = generatePalette("#7776f7", "dark")
    expect(contrastRatio(primary, primaryForeground)).toBeGreaterThanOrEqual(4.5)
  })

  it("light and dark backgrounds differ in luminance direction", () => {
    expect(contrastRatio(generatePalette("#6d4fe0", "dark").background, "#000000")).toBeLessThan(1.5)
    expect(contrastRatio(generatePalette("#6d4fe0", "light").background, "#ffffff")).toBeLessThan(1.1)
  })
})

describe("overrides and auto-contrast", () => {
  it("manual overrides win and invalid values are ignored", () => {
    const tokens = resolveTokens("#6d4fe0", "dark", { background: "#112233", card: "not-a-color" as string })
    expect(tokens.background).toBe("#112233")
    expect(tokens.card).toBe(generatePalette("#6d4fe0", "dark").card)
  })

  it("auto-contrast fixes failures without mutating the input", () => {
    const input = resolveTokens("#6d4fe0", "dark", { foreground: "#333333", link: "#222222" })
    const snapshot = { ...input }
    const { tokens, adjusted } = applyAutoContrast(input)
    expect(input).toEqual(snapshot)
    expect(adjusted).toEqual(expect.arrayContaining(["foreground", "link"]))
    expect(checkContrast(tokens).filter(r => !r.pass && ["foreground", "link"].includes(r.fg))).toEqual([])
  })

  it("never alters background tokens", () => {
    const input = resolveTokens("#6d4fe0", "dark", { background: "#777777", card: "#888888" })
    const { tokens } = applyAutoContrast(input)
    expect(tokens.background).toBe("#777777")
    expect(tokens.card).toBe("#888888")
  })

  it("maps to shadcn css variables", () => {
    const vars = toCssVariables(generatePalette("#6d4fe0", "dark"), "dark")
    for (const name of ["--background", "--foreground", "--primary", "--primary-foreground", "--ring", "--sidebar", "--input-background"]) expect(vars[name]).toMatch(/^#/)
  })
})
