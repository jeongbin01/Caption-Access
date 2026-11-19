import { z } from "zod"
import { normalizeHex } from "@/lib/color/convert"
import { TOKEN_KEYS, type TokenKey } from "./tokens"

export const DEFAULT_SEED = "#6d4fe0"
export const DEFAULT_THEME_ID = "builtin-default"
export const MAX_RECENT_COLORS = 16
export const MAX_FAVORITE_COLORS = 48

/** Stored/imported colors must be "#"-prefixed hex (typing without "#" is only allowed in inputs). */
const normalizeStoredHex = (value: string) => (value.trim().startsWith("#") ? normalizeHex(value) : null)

/** Hex string, normalized to #rrggbb. Rejects anything else. */
export const hexSchema = z
  .string()
  .transform((value, ctx) => {
    const hex = normalizeStoredHex(value)
    if (!hex) {
      ctx.addIssue({ code: "custom", message: "올바르지 않은 색상 값입니다." })
      return z.NEVER
    }
    return hex
  })

/** Overrides: unknown keys and invalid colors are dropped instead of failing the whole theme. */
const overridesSchema = z
  .record(z.string(), z.unknown())
  .catch({})
  .transform(record => {
    const result: Partial<Record<TokenKey, string>> = {}
    for (const key of TOKEN_KEYS) {
      const value = record[key]
      if (typeof value !== "string") continue
      const hex = normalizeStoredHex(value)
      if (hex) result[key] = hex
    }
    return result
  })

export const themeSchema = z.object({
  id: z.string().min(1).max(64),
  name: z.string().trim().min(1).max(40),
  seed: hexSchema,
  overrides: z.object({ dark: overridesSchema, light: overridesSchema }).catch({ dark: {}, light: {} }),
  autoContrast: z.boolean().catch(false),
  builtIn: z.boolean().optional(),
  createdAt: z.number().catch(() => Date.now()),
  updatedAt: z.number().catch(() => Date.now()),
})

export type ThemeDefinition = z.infer<typeof themeSchema>
export type ThemeOverrides = ThemeDefinition["overrides"]

export const displayModeSchema = z.enum(["dark", "light", "system"])
export type DisplayModeSetting = z.infer<typeof displayModeSchema>

export const uiSettingsSchema = z.object({
  version: z.literal(1),
  activeThemeId: z.string().catch(DEFAULT_THEME_ID),
  displayMode: displayModeSchema.catch("dark"),
  reduceMotion: z.enum(["system", "reduce"]).catch("system"),
})
export type UiSettings = z.infer<typeof uiSettingsSchema>

export const themesFileSchema = z.object({ version: z.literal(1), themes: z.array(z.unknown()) })

export const palettesSchema = z.object({
  recent: z.array(hexSchema.catch("")).catch([]).transform(list => list.filter(Boolean).slice(0, MAX_RECENT_COLORS)),
  favorites: z.array(hexSchema.catch("")).catch([]).transform(list => [...new Set(list.filter(Boolean))].slice(0, MAX_FAVORITE_COLORS)),
})
export type SavedPalettes = z.infer<typeof palettesSchema>

export const themeCacheSchema = z.object({ mode: z.enum(["dark", "light"]), vars: z.record(z.string(), z.string()) })

export const DEFAULT_UI_SETTINGS: UiSettings = { version: 1, activeThemeId: DEFAULT_THEME_ID, displayMode: "dark", reduceMotion: "system" }

export const BUILTIN_THEME: ThemeDefinition = {
  id: DEFAULT_THEME_ID,
  name: "Caption Access 기본",
  seed: DEFAULT_SEED,
  overrides: { dark: {}, light: {} },
  autoContrast: false,
  builtIn: true,
  createdAt: 0,
  updatedAt: 0,
}

/* ---------- JSON import / export ---------- */

export const EXPORT_FORMAT = "caption-access.themes"

export function serializeThemes(themes: ThemeDefinition[]) {
  return JSON.stringify(
    { format: EXPORT_FORMAT, version: 1, exportedAt: new Date().toISOString(), themes: themes.map(theme => { const copy: Partial<ThemeDefinition> = { ...theme }; delete copy.builtIn; return copy }) },
    null,
    2,
  )
}

export type ImportResult = { ok: true; themes: ThemeDefinition[]; skipped: number } | { ok: false; error: string }

/** Parses exported JSON (a bundle or a single theme). Invalid entries are skipped and counted. */
export function parseThemeImport(text: string): ImportResult {
  let data: unknown
  try {
    data = JSON.parse(text)
  } catch {
    return { ok: false, error: "JSON 형식이 올바르지 않아요. 내보낸 테마 파일인지 확인해 주세요." }
  }
  const list: unknown[] =
    data && typeof data === "object" && "themes" in data && Array.isArray((data as { themes: unknown }).themes)
      ? (data as { themes: unknown[] }).themes
      : [data]
  const themes: ThemeDefinition[] = []
  let skipped = 0
  for (const entry of list) {
    const parsed = themeSchema.safeParse(entry)
    if (parsed.success) themes.push({ ...parsed.data, builtIn: undefined })
    else skipped++
  }
  if (!themes.length) return { ok: false, error: "가져올 수 있는 테마가 없어요. 파일 내용이 손상되었을 수 있어요." }
  return { ok: true, themes, skipped }
}
