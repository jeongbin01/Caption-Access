"use client"

import { useCallback, useState, useSyncExternalStore } from "react"
import { DEMO_MEDIA } from "@/lib/demo/media"
import { buildLibrary, type LibraryItem } from "@/lib/library/items"
import { readVideoPrefs } from "@/lib/player/video-prefs"
import { listProjects } from "@/lib/studio/projects"

const noopSubscribe = () => () => {}

/** False during SSR and hydration; render browser-storage UI only after it turns true. */
export const useMounted = () => useSyncExternalStore(noopSubscribe, () => true, () => false)

const readLibrary = () => buildLibrary(DEMO_MEDIA, listProjects(), id => readVideoPrefs(id))

/** Library items from this browser. Call only from components rendered after mount. */
export function useLibraryItems() {
  const [items, setItems] = useState<LibraryItem[]>(readLibrary)
  const refresh = useCallback(() => setItems(readLibrary()), [])
  return { items, refresh }
}
