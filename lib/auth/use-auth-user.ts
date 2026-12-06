"use client"

import { useSyncExternalStore } from "react"
import { authStore, type AuthState } from "./api-auth"
import { auth } from "./provider"

export type AuthUserState = AuthState

const GUEST: AuthState = { status: "guest" }
const LOADING: AuthState = { status: "loading" }
const noop = () => () => undefined

/** Current signed-in user (guest when auth isn't connected). Updates on login/logout in any tab. */
export function useAuthUser(): AuthUserState {
  return useSyncExternalStore(
    auth.connected ? authStore.subscribe : noop,
    auth.connected ? authStore.get : () => GUEST,
    // Server render and hydration: loading until the session check runs in the browser.
    () => (auth.connected ? LOADING : GUEST),
  )
}
