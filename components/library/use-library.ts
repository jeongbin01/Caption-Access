"use client"

import { useCallback, useEffect, useState, useSyncExternalStore } from "react"
import { DEMO_MEDIA } from "@/lib/demo/media"
import { buildLibrary, type LibraryItem } from "@/lib/library/items"
import { readVideoPrefs } from "@/lib/player/video-prefs"
import { getProjectRepository } from "@/lib/studio/repository"

const noopSubscribe = () => () => {}

/** False during SSR and hydration; render browser-storage UI only after it turns true. */
export const useMounted = () => useSyncExternalStore(noopSubscribe, () => true, () => false)

async function readLibrary() {
  const result = await getProjectRepository().list()
  return { items: buildLibrary(DEMO_MEDIA, result.ok ? result.value : [], id => readVideoPrefs(id)), error: result.ok ? null : result.error.message }
}

/** Library items (null while loading). Call only from components rendered after mount. */
export function useLibraryItems() {
  const [items, setItems] = useState<LibraryItem[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const apply = useCallback((next: Awaited<ReturnType<typeof readLibrary>>) => {
    setItems(next.items)
    setError(next.error)
  }, [])
  const refresh = useCallback(() => readLibrary().then(apply), [apply])
  useEffect(() => {
    let active = true
    readLibrary().then(next => { if (active) apply(next) })
    return () => { active = false }
  }, [apply])
  return { items, error, refresh }
}
