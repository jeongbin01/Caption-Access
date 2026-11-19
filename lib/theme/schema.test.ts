import { describe, expect, it } from "vitest"
import { BUILTIN_THEME, palettesSchema, parseThemeImport, serializeThemes, themeSchema, uiSettingsSchema } from "./schema"

const theme = { ...BUILTIN_THEME, id: "t1", name: "내 테마", builtIn: undefined, seed: "#E11D48", overrides: { dark: { primary: "#FF0000" }, light: {} } }

describe("theme schema", () => {
  it("normalizes colors and drops invalid overrides instead of failing", () => {
    const parsed = themeSchema.parse({ ...theme, overrides: { dark: { primary: "#F00", card: "nope", unknownKey: "#fff" }, light: "broken" } })
    expect(parsed.seed).toBe("#e11d48")
    expect(parsed.overrides.dark).toEqual({ primary: "#ff0000" })
    expect(parsed.overrides.light).toEqual({})
  })

  it("rejects a theme with an invalid seed or empty name", () => {
    expect(themeSchema.safeParse({ ...theme, seed: "purple" }).success).toBe(false)
    expect(themeSchema.safeParse({ ...theme, name: "   " }).success).toBe(false)
  })

  it("repairs corrupted settings fields with defaults", () => {
    const parsed = uiSettingsSchema.parse({ version: 1, activeThemeId: 42, displayMode: "neon", reduceMotion: true })
    expect(parsed).toEqual({ version: 1, activeThemeId: "builtin-default", displayMode: "dark", reduceMotion: "system" })
  })

  it("filters invalid and duplicate palette colors", () => {
    const parsed = palettesSchema.parse({ recent: ["#fff", "bad", 3], favorites: ["#000", "#000000", "x"] })
    expect(parsed.recent).toEqual(["#ffffff"])
    expect(parsed.favorites).toEqual(["#000000"])
  })
})

describe("JSON import/export", () => {
  it("round-trips exported themes", () => {
    const result = parseThemeImport(serializeThemes([themeSchema.parse(theme)]))
    expect(result.ok).toBe(true)
    if (result.ok) {
      expect(result.themes).toHaveLength(1)
      expect(result.themes[0].overrides.dark.primary).toBe("#ff0000")
      expect(result.themes[0].builtIn).toBeUndefined()
    }
  })

  it("accepts a single theme object", () => {
    const result = parseThemeImport(JSON.stringify(theme))
    expect(result.ok && result.themes.length).toBe(1)
  })

  it("skips broken entries and reports them", () => {
    const result = parseThemeImport(JSON.stringify({ themes: [theme, { name: "x" }, null] }))
    expect(result).toMatchObject({ ok: true, skipped: 2 })
  })

  it("returns Korean errors for invalid files", () => {
    for (const text of ["{oops", "[]", JSON.stringify({ themes: [{}] })]) {
      const result = parseThemeImport(text)
      expect(result.ok).toBe(false)
      if (!result.ok) expect(result.error).toMatch(/[가-힣]/)
    }
  })
})
