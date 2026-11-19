"use client"

import { useCallback, useSyncExternalStore } from "react"

/** Client-side media query. Server render returns `fallback`. */
export function useMediaQuery(query: string, fallback = false) {
  const subscribe = useCallback((onChange: () => void) => {
    const mql = window.matchMedia(query)
    mql.addEventListener("change", onChange)
    return () => mql.removeEventListener("change", onChange)
  }, [query])
  return useSyncExternalStore(subscribe, () => window.matchMedia(query).matches, () => fallback)
}
