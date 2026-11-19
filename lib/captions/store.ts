"use client"

/**
 * Caption style store.
 * - `current` is the style shown on every video; edits auto-save (debounced).
 * - Presets are read-only; applying one copies it into `current`.
 * - Users can keep any number of named styles.
 */
import { STORAGE_KEYS, readStored, writeStored } from "@/lib/storage/local"
import { createStore } from "@/lib/store"
import { CAPTION_PRESETS, DEFAULT_CAPTION_STYLE, captionStoreFileSchema, savedCaptionStyleSchema, type CaptionStyle, type SavedCaptionStyle } from "./style"

export type SaveStatus = "idle" | "pending" | "saved" | "error"

type CaptionState = {
  hydrated: boolean
  current: CaptionStyle
  /** Preset or saved style the current style was last loaded from. */
  baseId: string | null
  saved: SavedCaptionStyle[]
  status: SaveStatus
  corrupt: boolean
}

const DEFAULT_STYLE = DEFAULT_CAPTION_STYLE as CaptionStyle

export const captionStore = createStore<CaptionState>({
  hydrated: false,
  current: DEFAULT_STYLE,
  baseId: CAPTION_PRESETS[0].id,
  saved: [],
  status: "idle",
  corrupt: false,
})

const fallbackFile = { version: 1 as const, current: DEFAULT_STYLE, baseId: CAPTION_PRESETS[0].id, saved: [] as unknown[] }

let timer: ReturnType<typeof setTimeout> | undefined
function persist(immediate = false) {
  clearTimeout(timer)
  captionStore.setState({ status: "pending" })
  const write = () => {
    const { current, baseId, saved } = captionStore.getState()
    const ok = writeStored(STORAGE_KEYS.captionStyles, { version: 1, current, baseId, saved })
    captionStore.setState({ status: ok ? "saved" : "error" })
  }
  if (immediate) write()
  else timer = setTimeout(write, 350)
}

const newId = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `s-${Date.now()}-${Math.random().toString(36).slice(2)}`)

function uniqueName(base: string) {
  const names = new Set(captionStore.getState().saved.map(style => style.name))
  if (!names.has(base)) return base
  for (let i = 2; ; i++) if (!names.has(`${base} ${i}`)) return `${base} ${i}`
}

export const captionActions = {
  hydrate() {
    if (captionStore.getState().hydrated) return
    const result = readStored(STORAGE_KEYS.captionStyles, captionStoreFileSchema, fallbackFile)
    const saved: SavedCaptionStyle[] = []
    let corrupt = result.status === "corrupt"
    for (const entry of result.value.saved) {
      const parsed = savedCaptionStyleSchema.safeParse(entry)
      if (parsed.success) saved.push(parsed.data)
      else corrupt = true
    }
    captionStore.setState({ hydrated: true, current: result.value.current, baseId: result.value.baseId, saved, corrupt, status: result.status === "ok" ? "saved" : "idle" })
  },

  /** Live edit of the current style (auto-saved). */
  update(patch: Partial<CaptionStyle>) {
    captionStore.setState(s => ({ current: { ...s.current, ...patch } }))
    persist()
  },

  apply(style: CaptionStyle, baseId: string) {
    captionStore.setState({ current: structuredClone(style), baseId })
    persist(true)
  },

  resetToDefault() {
    captionActions.apply(DEFAULT_STYLE, CAPTION_PRESETS[0].id)
  },

  saveAs(name: string) {
    const now = Date.now()
    const entry: SavedCaptionStyle = { id: newId(), name: uniqueName(name.trim().slice(0, 40) || "내 자막 스타일"), style: structuredClone(captionStore.getState().current), createdAt: now, updatedAt: now }
    captionStore.setState(s => ({ saved: [...s.saved, entry], baseId: entry.id }))
    persist(true)
    return entry
  },

  overwrite(id: string) {
    captionStore.setState(s => ({ saved: s.saved.map(entry => (entry.id === id ? { ...entry, style: structuredClone(s.current), updatedAt: Date.now() } : entry)), baseId: id }))
    persist(true)
  },

  rename(id: string, name: string) {
    const trimmed = name.trim().slice(0, 40)
    if (!trimmed) return
    captionStore.setState(s => ({ saved: s.saved.map(entry => (entry.id === id ? { ...entry, name: trimmed, updatedAt: Date.now() } : entry)) }))
    persist(true)
  },

  remove(id: string) {
    captionStore.setState(s => ({ saved: s.saved.filter(entry => entry.id !== id), baseId: s.baseId === id ? null : s.baseId }))
    persist(true)
  },

  /** Re-read storage after another tab changed it. */
  syncFromStorage() {
    captionStore.setState({ hydrated: false })
    captionActions.hydrate()
  },

  acknowledgeCorrupt() {
    captionStore.setState({ corrupt: false })
  },
}

export const useCaptionStore = captionStore.useStore
