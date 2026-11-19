/**
 * Theme state store (framework-agnostic).
 *
 * Applying a theme only writes CSS variables on <html>; React components do not
 * re-render or remount when colors change. Components subscribe to slices
 * through `useThemeStore(selector)` (see hooks.ts).
 */
import { STORAGE_KEYS, readStored, writeStored } from "@/lib/storage/local"
import { applyAutoContrast, resolveTokens, toCssVariables } from "./palette"
import {
  BUILTIN_THEME,
  DEFAULT_THEME_ID,
  DEFAULT_UI_SETTINGS,
  MAX_FAVORITE_COLORS,
  MAX_RECENT_COLORS,
  palettesSchema,
  parseThemeImport,
  themeSchema,
  themesFileSchema,
  uiSettingsSchema,
  type DisplayModeSetting,
  type SavedPalettes,
  type ThemeDefinition,
  type UiSettings,
} from "./schema"
import type { DisplayMode, ThemeTokens, TokenKey } from "./tokens"

export type StorageIssue = "corrupt" | "unavailable"

export type ThemeState = {
  hydrated: boolean
  settings: UiSettings
  themes: ThemeDefinition[]
  palettes: SavedPalettes
  systemMode: DisplayMode
  /** Unsaved edits of one theme. While set, the draft is what the page shows. */
  draft: ThemeDefinition | null
  past: ThemeDefinition[]
  future: ThemeDefinition[]
  storageIssues: StorageIssue[]
}

const HISTORY_LIMIT = 60

const initialState: ThemeState = {
  hydrated: false,
  settings: DEFAULT_UI_SETTINGS,
  themes: [BUILTIN_THEME],
  palettes: { recent: [], favorites: [] },
  systemMode: "dark",
  draft: null,
  past: [],
  future: [],
  storageIssues: [],
}

let state = initialState
const listeners = new Set<() => void>()

export const themeStore = {
  getState: () => state,
  getServerState: () => initialState,
  subscribe(listener: () => void) {
    listeners.add(listener)
    return () => listeners.delete(listener)
  },
}

function setState(patch: Partial<ThemeState> | ((current: ThemeState) => Partial<ThemeState>)) {
  const next = typeof patch === "function" ? patch(state) : patch
  state = { ...state, ...next }
  scheduleApply()
  listeners.forEach(listener => listener())
}

/* ---------- Derived values ---------- */

export const resolveMode = (s: ThemeState): DisplayMode => (s.settings.displayMode === "system" ? s.systemMode : s.settings.displayMode)

export const activeTheme = (s: ThemeState) => s.themes.find(theme => theme.id === s.settings.activeThemeId) ?? s.themes[0] ?? BUILTIN_THEME

/** The theme currently painted on screen (draft wins while editing). */
export const displayedTheme = (s: ThemeState) => s.draft ?? activeTheme(s)

export function computeTokens(theme: ThemeDefinition, mode: DisplayMode): { tokens: ThemeTokens; base: ThemeTokens; adjusted: TokenKey[] } {
  const base = resolveTokens(theme.seed, mode, theme.overrides[mode])
  if (!theme.autoContrast) return { tokens: base, base, adjusted: [] }
  const { tokens, adjusted } = applyAutoContrast(base)
  return { tokens, base, adjusted }
}

/* ---------- Applying to the DOM (batched per frame) ---------- */

let applyQueued = false
let lastAppliedKey = ""
let lastCachedKey = ""

const themeKey = (theme: ThemeDefinition, mode: DisplayMode) => JSON.stringify([mode, theme.seed, theme.overrides[mode], theme.autoContrast])

function scheduleApply() {
  if (typeof window === "undefined" || !state.hydrated || applyQueued) return
  applyQueued = true
  requestAnimationFrame(() => {
    applyQueued = false
    applyToDocument()
  })
}

function applyToDocument() {
  const mode = resolveMode(state)
  const theme = displayedTheme(state)
  const key = themeKey(theme, mode)
  const root = document.documentElement
  root.classList.toggle("dark", mode === "dark")
  root.classList.toggle("light", mode === "light")
  root.style.colorScheme = mode
  root.dataset.reduceMotion = state.settings.reduceMotion
  // Cache the *saved* theme (never an unsaved draft) so the next load paints it before hydration.
  const saved = activeTheme(state)
  const savedKey = themeKey(saved, mode)
  if (savedKey !== lastCachedKey) {
    lastCachedKey = savedKey
    writeStored(STORAGE_KEYS.themeCache, { mode, vars: toCssVariables(computeTokens(saved, mode).tokens, mode) })
  }
  if (key === lastAppliedKey) return
  lastAppliedKey = key
  const vars = toCssVariables(computeTokens(theme, mode).tokens, mode)
  for (const [name, value] of Object.entries(vars)) root.style.setProperty(name, value)
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", vars["--background"])
}

/* ---------- Persistence ---------- */

function persistSettings() {
  writeStored(STORAGE_KEYS.ui, state.settings)
}
function persistThemes() {
  writeStored(STORAGE_KEYS.themes, { version: 1, themes: state.themes.filter(theme => !theme.builtIn) })
}
function persistPalettes() {
  writeStored(STORAGE_KEYS.palettes, state.palettes)
}

function loadFromStorage(): Partial<ThemeState> {
  const issues = new Set<StorageIssue>()
  const settings = readStored(STORAGE_KEYS.ui, uiSettingsSchema, DEFAULT_UI_SETTINGS)
  const themesFile = readStored(STORAGE_KEYS.themes, themesFileSchema, { version: 1 as const, themes: [] })
  const palettes = readStored(STORAGE_KEYS.palettes, palettesSchema, { recent: [], favorites: [] })
  for (const result of [settings, themesFile, palettes]) if (result.status === "corrupt" || result.status === "unavailable") issues.add(result.status)

  const userThemes: ThemeDefinition[] = []
  for (const entry of themesFile.value.themes) {
    const parsed = themeSchema.safeParse(entry)
    if (parsed.success && parsed.data.id !== DEFAULT_THEME_ID) userThemes.push({ ...parsed.data, builtIn: undefined })
    else issues.add("corrupt")
  }
  const themes = [BUILTIN_THEME, ...userThemes]
  const activeThemeId = themes.some(theme => theme.id === settings.value.activeThemeId) ? settings.value.activeThemeId : DEFAULT_THEME_ID
  return { settings: { ...settings.value, activeThemeId }, themes, palettes: palettes.value, storageIssues: [...issues] }
}

/* ---------- Actions ---------- */

const newId = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `t-${Date.now()}-${Math.random().toString(36).slice(2)}`)

function uniqueName(base: string) {
  const names = new Set(state.themes.map(theme => theme.name))
  if (!names.has(base)) return base
  for (let i = 2; ; i++) if (!names.has(`${base} ${i}`)) return `${base} ${i}`
}

export const themeActions = {
  hydrate() {
    if (state.hydrated) return
    const systemMode: DisplayMode = window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark"
    setState({ ...loadFromStorage(), systemMode, hydrated: true })
  },

  /** Re-read storage after another tab changed it. Drafts are kept. */
  syncFromStorage() {
    setState(loadFromStorage())
  },

  setSystemMode(systemMode: DisplayMode) {
    setState({ systemMode })
  },

  setDisplayMode(displayMode: DisplayModeSetting) {
    setState(s => ({ settings: { ...s.settings, displayMode } }))
    persistSettings()
  },

  setReduceMotion(reduceMotion: UiSettings["reduceMotion"]) {
    setState(s => ({ settings: { ...s.settings, reduceMotion } }))
    persistSettings()
  },

  selectTheme(id: string) {
    if (!state.themes.some(theme => theme.id === id)) return
    setState(s => ({ settings: { ...s.settings, activeThemeId: id }, draft: null, past: [], future: [] }))
    persistSettings()
  },

  createTheme(options: { name?: string; seed?: string; from?: ThemeDefinition } = {}) {
    const now = Date.now()
    const source = options.from
    const theme: ThemeDefinition = {
      id: newId(),
      name: uniqueName(options.name ?? (source ? `${source.name} 복사본` : "새 테마")),
      seed: options.seed ?? source?.seed ?? BUILTIN_THEME.seed,
      overrides: source ? structuredClone(source.overrides) : { dark: {}, light: {} },
      autoContrast: source?.autoContrast ?? false,
      createdAt: now,
      updatedAt: now,
    }
    setState(s => ({ themes: [...s.themes, theme], settings: { ...s.settings, activeThemeId: theme.id }, draft: null, past: [], future: [] }))
    persistThemes()
    persistSettings()
    return theme
  },

  duplicateTheme(id: string) {
    const source = state.themes.find(theme => theme.id === id)
    return source ? themeActions.createTheme({ from: source }) : null
  },

  renameTheme(id: string, name: string) {
    const trimmed = name.trim().slice(0, 40)
    if (!trimmed) return false
    setState(s => ({
      themes: s.themes.map(theme => (theme.id === id && !theme.builtIn ? { ...theme, name: trimmed, updatedAt: Date.now() } : theme)),
      draft: s.draft?.id === id ? { ...s.draft, name: trimmed } : s.draft,
    }))
    persistThemes()
    return true
  },

  deleteTheme(id: string) {
    const target = state.themes.find(theme => theme.id === id)
    if (!target || target.builtIn) return false
    setState(s => {
      const themes = s.themes.filter(theme => theme.id !== id)
      const activeThemeId = s.settings.activeThemeId === id ? DEFAULT_THEME_ID : s.settings.activeThemeId
      return { themes, settings: { ...s.settings, activeThemeId }, draft: s.draft?.id === id ? null : s.draft }
    })
    persistThemes()
    persistSettings()
    return true
  },

  /* Draft editing with undo/redo */

  beginDraft() {
    if (state.draft) return
    setState(s => ({ draft: structuredClone(activeTheme(s)), past: [], future: [] }))
  },

  updateDraft(recipe: (draft: ThemeDefinition) => ThemeDefinition, options: { coalesce?: boolean } = {}) {
    setState(s => {
      const current = s.draft ?? structuredClone(activeTheme(s))
      const next = recipe(current)
      // Coalesced updates (e.g. dragging a picker) replace the last history entry.
      const past = options.coalesce && s.past.length ? s.past : [...s.past, current].slice(-HISTORY_LIMIT)
      return { draft: next, past, future: [] }
    })
  },

  undo() {
    setState(s => {
      if (!s.draft || !s.past.length) return {}
      const previous = s.past[s.past.length - 1]
      return { draft: previous, past: s.past.slice(0, -1), future: [s.draft, ...s.future].slice(0, HISTORY_LIMIT) }
    })
  },

  redo() {
    setState(s => {
      if (!s.draft || !s.future.length) return {}
      const [next, ...future] = s.future
      return { draft: next, past: [...s.past, s.draft].slice(-HISTORY_LIMIT), future }
    })
  },

  /** Saves the draft. Editing the built-in theme saves a new custom theme instead. */
  commitDraft(): ThemeDefinition | null {
    const draft = state.draft
    if (!draft) return null
    const original = state.themes.find(theme => theme.id === draft.id)
    if (!original || original.builtIn) {
      const created = themeActions.createTheme({ name: original?.builtIn ? "나의 테마" : draft.name, from: draft })
      return created
    }
    const saved = { ...draft, updatedAt: Date.now() }
    setState(s => ({ themes: s.themes.map(theme => (theme.id === saved.id ? saved : theme)), draft: null, past: [], future: [] }))
    persistThemes()
    return saved
  },

  discardDraft() {
    if (!state.draft) return
    setState({ draft: null, past: [], future: [] })
  },

  /* Colors */

  rememberColor(hex: string) {
    setState(s => ({ palettes: { ...s.palettes, recent: [hex, ...s.palettes.recent.filter(color => color !== hex)].slice(0, MAX_RECENT_COLORS) } }))
    persistPalettes()
  },

  toggleFavorite(hex: string) {
    setState(s => {
      const has = s.palettes.favorites.includes(hex)
      const favorites = has ? s.palettes.favorites.filter(color => color !== hex) : [hex, ...s.palettes.favorites].slice(0, MAX_FAVORITE_COLORS)
      return { palettes: { ...s.palettes, favorites } }
    })
    persistPalettes()
  },

  clearRecent() {
    setState(s => ({ palettes: { ...s.palettes, recent: [] } }))
    persistPalettes()
  },

  /* Import / export */

  importThemes(text: string) {
    const result = parseThemeImport(text)
    if (!result.ok) return result
    const now = Date.now()
    const imported = result.themes.map(theme => ({ ...theme, id: newId(), name: uniqueName(theme.name), createdAt: now, updatedAt: now }))
    setState(s => ({ themes: [...s.themes, ...imported] }))
    persistThemes()
    return { ...result, themes: imported }
  },

  /** Restores factory settings for UI appearance. Custom themes are kept unless `removeThemes`. */
  resetAppearance(options: { removeThemes?: boolean } = {}) {
    setState(s => ({
      settings: DEFAULT_UI_SETTINGS,
      themes: options.removeThemes ? [BUILTIN_THEME] : s.themes,
      draft: null,
      past: [],
      future: [],
    }))
    persistSettings()
    if (options.removeThemes) persistThemes()
  },

  dismissStorageIssues() {
    setState({ storageIssues: [] })
  },
}
