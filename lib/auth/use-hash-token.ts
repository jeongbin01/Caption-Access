"use client"

import { useSyncExternalStore } from "react"
import { takeTokenFromHash } from "./errors"

// The token is removed from the address bar when read, so remember it for this page.
let taken: { path: string; token: string | null } | null = null

function read(): string | null {
  const path = window.location.pathname
  const fresh = takeTokenFromHash()
  if (fresh || taken?.path !== path) taken = { path, token: fresh }
  return taken.token
}

// A newer emailed link opened in the same tab only changes the hash (no page load): read it again.
function subscribe(onChange: () => void) {
  window.addEventListener("hashchange", onChange)
  return () => window.removeEventListener("hashchange", onChange)
}

/**
 * One-time token from an emailed link (`#token=…`).
 * `undefined` during server render and hydration, then the token or `null` when absent/invalid.
 */
export function useHashToken(): string | null | undefined {
  return useSyncExternalStore(subscribe, read, () => undefined)
}

/** Forget the token once it has been used. */
export function clearHashToken() {
  taken = null
}
