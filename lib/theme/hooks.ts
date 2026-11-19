"use client"

import { useSyncExternalStore } from "react"
import { themeStore, type ThemeState } from "./store"

/**
 * Subscribe to a slice of the theme store. Selectors must return stable values
 * (state fields or primitives) to avoid re-rendering on unrelated changes.
 */
export function useThemeStore<T>(selector: (state: ThemeState) => T): T {
  return useSyncExternalStore(
    themeStore.subscribe,
    () => selector(themeStore.getState()),
    () => selector(themeStore.getServerState()),
  )
}
