"use client"

/**
 * App-wide "who is signed in" for non-React code (e.g. the project repository).
 * `currentUserId()` waits for the first check, so code never mistakes "still loading"
 * for "guest" and writes to the wrong place.
 */
import { authStore } from "./api-auth"
import { auth } from "./provider"

export async function currentUserId(): Promise<string | null> {
  if (!auth.connected) return null
  await authStore.ready()
  const state = authStore.get()
  return state.status === "signed-in" ? state.user.id : null
}

export function onUserChange(fn: (id: string | null) => void): () => void {
  if (!auth.connected) return () => undefined
  let last: string | null | undefined
  return authStore.subscribe(state => {
    if (state.status === "loading") return
    const id = state.status === "signed-in" ? state.user.id : null
    if (id !== last) {
      last = id
      fn(id)
    }
  })
}
