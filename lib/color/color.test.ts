import { describe, expect, it } from "vitest"
import { contrastRatio, formatRatio, rateContrast, readableOn, suggestAccessibleColor } from "./contrast"
import { formatHsl, formatRgb, hexToOklch, hexToRgb, hslToRgb, hsvToRgb, normalizeHex, oklchToHex, parseColor, rgbToHex, rgbToHsl, rgbToHsv } from "./convert"

describe("hex parsing", () => {
  it("normalizes short, long and alpha hex", () => {
    expect(normalizeHex("#ABC")).toBe("#aabbcc")
    expect(normalizeHex("abc")).toBe("#aabbcc")
    expect(normalizeHex("#6D4FE0")).toBe("#6d4fe0")
    expect(normalizeHex("#6d4fe080")).toBe("#6d4fe0")
    expect(normalizeHex("#abcd")).toBe("#aabbcc")
  })
  it("rejects invalid hex", () => {
    for (const bad of ["", "#", "#12", "#12345", "#ggg", "#1234567", "red"]) expect(normalizeHex(bad)).toBeNull()
  })
})

describe("conversions round-trip", () => {
  const samples = ["#000000", "#ffffff", "#6d4fe0", "#ff0000", "#00ff00", "#0000ff", "#808080", "#123456", "#fbbf24"]
  it.each(samples)("rgb <-> hex %s", hex => expect(rgbToHex(hexToRgb(hex))).toBe(hex))
  it.each(samples)("hsl round-trip %s", hex => {
    const back = rgbToHex(hslToRgb(rgbToHsl(hexToRgb(hex))))
    const a = hexToRgb(hex), b = hexToRgb(back)
    expect(Math.abs(a.r - b.r) + Math.abs(a.g - b.g) + Math.abs(a.b - b.b)).toBeLessThanOrEqual(6)
  })
  it.each(samples)("hsv round-trip %s", hex => expect(rgbToHex(hsvToRgb(rgbToHsv(hexToRgb(hex))))).toBe(hex))
  it.each(samples)("oklch round-trip %s", hex => expect(oklchToHex(hexToOklch(hex))).toBe(hex))
  it("clamps out-of-gamut oklch into sRGB", () => {
    expect(oklchToHex({ l: 0.7, c: 0.5, h: 150 })).toMatch(/^#[0-9a-f]{6}$/)
  })
})

describe("parseColor", () => {
  it("accepts hex, rgb and hsl in comma and space syntax", () => {
    expect(parseColor(" #FFF ")).toEqual({ ok: true, hex: "#ffffff" })
    expect(parseColor("rgb(109, 79, 224)")).toEqual({ ok: true, hex: "#6d4fe0" })
    expect(parseColor("rgb(109 79 224 / 50%)")).toEqual({ ok: true, hex: "#6d4fe0" })
    expect(parseColor("hsl(0, 100%, 50%)")).toEqual({ ok: true, hex: "#ff0000" })
    expect(parseColor("hsl(120deg 100% 50%)")).toEqual({ ok: true, hex: "#00ff00" })
  })
  it("returns Korean error messages for invalid input", () => {
    const cases = ["", "#12", "rgb(300, 0, 0)", "hsl(400, 10%, 10%)", "hsl(10, 120%, 10%)", "banana"]
    for (const input of cases) {
      const result = parseColor(input)
      expect(result.ok).toBe(false)
      if (!result.ok) expect(result.error).toMatch(/[가-힣]/)
    }
  })
  it("formats rgb/hsl strings", () => {
    expect(formatRgb("#6d4fe0")).toBe("rgb(109, 79, 224)")
    expect(formatHsl("#ff0000")).toBe("hsl(0, 100%, 50%)")
  })
})

describe("contrast", () => {
  it("matches known WCAG ratios", () => {
    expect(contrastRatio("#ffffff", "#000000")).toBeCloseTo(21, 5)
    expect(contrastRatio("#777777", "#ffffff")).toBeCloseTo(4.48, 2)
    expect(contrastRatio("#ffffff", "#7776f7")).toBeCloseTo(3.67, 2)
  })
  it("is symmetric", () => expect(contrastRatio("#123456", "#abcdef")).toBeCloseTo(contrastRatio("#abcdef", "#123456"), 10))
  it("rates and formats", () => {
    expect(rateContrast(7.2)).toBe("AAA")
    expect(rateContrast(4.6)).toBe("AA")
    expect(rateContrast(3.2)).toBe("AA-large")
    expect(rateContrast(2)).toBe("fail")
    expect(formatRatio(4.499)).toBe("4.49:1")
  })
  it("picks readable text", () => {
    expect(readableOn("#000000")).toBe("#ffffff")
    expect(readableOn("#ffffff")).toBe("#0b0b0e")
  })
  it("suggests the nearest passing color without changing input", () => {
    const original = "#7776f7"
    const suggestion = suggestAccessibleColor("#ffffff", original, 4.5)
    expect(suggestion).not.toBeNull()
    expect(contrastRatio(suggestion!, original)).toBeGreaterThanOrEqual(4.5)
    const darkerPurple = suggestAccessibleColor(original, "#ffffff", 4.5)!
    expect(contrastRatio(darkerPurple, "#ffffff")).toBeGreaterThanOrEqual(4.5)
    // Same hue family: hue stays within a few degrees.
    expect(Math.abs(hexToOklch(darkerPurple).h - hexToOklch(original).h)).toBeLessThan(6)
  })
  it("returns the input when it already passes", () => expect(suggestAccessibleColor("#ffffff", "#000000")).toBe("#ffffff"))
})
