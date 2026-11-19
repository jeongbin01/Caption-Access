"use client"

import { useSyncExternalStore } from "react"

/**
 * Minimal external store: immutable updates, selector subscriptions via
 * useSyncExternalStore. Selectors must return stable values (state fields or primitives).
 */
export function createStore<T>(initial: T) {
  let state = initial
  const listeners = new Set<() => void>()
  const store = {
    getState: () => state,
    getInitialState: () => initial,
    setState(patch: Partial<T> | ((current: T) => Partial<T>)) {
      const next = typeof patch === "function" ? patch(state) : patch
      state = { ...state, ...next }
      listeners.forEach(listener => listener())
    },
    subscribe(listener: () => void) {
      listeners.add(listener)
      return () => {
        listeners.delete(listener)
      }
    },
  }
  function useStore<S>(selector: (state: T) => S): S {
    return useSyncExternalStore(store.subscribe, () => selector(state), () => selector(initial))
  }
  return Object.assign(store, { useStore })
}
