/**
 * Safe, schema-validated localStorage access.
 * - Never throws: private mode, quota errors and blocked storage fall back gracefully.
 * - Corrupted data is backed up under `<key>.corrupt` and replaced by the fallback.
 */
import type { z } from "zod"

export const STORAGE_KEYS = {
  ui: "ca:v1:ui",
  themes: "ca:v1:themes",
  palettes: "ca:v1:palettes",
  themeCache: "ca:v1:theme-cache",
  captionStyles: "ca:v1:caption-styles",
  video: (id: string) => `ca:v1:video:${id}`,
  sync: "ca:v1:sync",
} as const

export type ReadResult<T> = { value: T; status: "ok" | "missing" | "corrupt" | "unavailable" }

function storage(): Storage | null {
  try {
    if (typeof window === "undefined") return null
    const s = window.localStorage
    const probe = "__ca_probe__"
    s.setItem(probe, probe)
    s.removeItem(probe)
    return s
  } catch {
    return null
  }
}

export function readStored<T>(key: string, schema: z.ZodType<T>, fallback: T): ReadResult<T> {
  const s = storage()
  if (!s) return { value: fallback, status: "unavailable" }
  let raw: string | null
  try {
    raw = s.getItem(key)
  } catch {
    return { value: fallback, status: "unavailable" }
  }
  if (raw === null) return { value: fallback, status: "missing" }
  try {
    const parsed = schema.safeParse(JSON.parse(raw))
    if (parsed.success) return { value: parsed.data, status: "ok" }
  } catch {
    // fall through to corrupt handling
  }
  try {
    s.setItem(`${key}.corrupt`, raw)
  } catch {
    // ignore backup failure
  }
  return { value: fallback, status: "corrupt" }
}

export function writeStored(key: string, value: unknown): boolean {
  const s = storage()
  if (!s) return false
  try {
    s.setItem(key, JSON.stringify(value))
    return true
  } catch {
    return false
  }
}

export function removeStored(key: string) {
  try {
    storage()?.removeItem(key)
  } catch {
    // ignore
  }
}
