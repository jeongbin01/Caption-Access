"use client"

import { useCallback, useEffect, useState } from "react"
import { api, ApiError } from "./index"
import { accountApi, type Me } from "./account"

export type MeState =
  | { status: "not-configured" }
  | { status: "loading" }
  | { status: "offline" | "error" | "unauthorized"; message: string }
  | { status: "ready"; me: Me }

export const account = accountApi(api)

function toState(error: unknown): MeState {
  if (error instanceof ApiError) {
    if (error.status === 401) return { status: "unauthorized", message: error.message }
    if (error.code === "offline" || error.code === "network") return { status: "offline", message: error.message }
    return { status: "error", message: error.message }
  }
  return { status: "error", message: "계정 정보를 불러오지 못했어요." }
}

/** The signed-in user's server-side account (`enabled` = a session exists). */
export function useMe(enabled: boolean) {
  const [state, setState] = useState<MeState>(() => (api.configured ? { status: "loading" } : { status: "not-configured" }))
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    if (!api.configured || !enabled) return
    const controller = new AbortController()
    account.getMe(controller.signal).then(
      me => setState({ status: "ready", me }),
      error => {
        if (!controller.signal.aborted) setState(toState(error))
      },
    )
    return () => controller.abort()
  }, [enabled, attempt])

  const retry = useCallback(() => {
    setState({ status: "loading" })
    setAttempt(n => n + 1)
  }, [])
  const replace = useCallback((me: Me) => setState({ status: "ready", me }), [])

  return { state, retry, replace }
}
