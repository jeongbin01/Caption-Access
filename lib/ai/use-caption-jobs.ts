"use client"

import { useCallback, useEffect, useState } from "react"
import { api, ApiError } from "@/lib/api"
import { aiApi, toCaptionJob, type AiServiceStatus } from "@/lib/api/ai"
import { useAuthUser } from "@/lib/auth/use-auth-user"
import { isActiveJob } from "./jobs"
import type { CaptionJob } from "./types"

export const ai = aiApi(api)

export type JobsState =
  | { status: "loading" }
  /** Guest, or no server configured: there are no server jobs to show. */
  | { status: "not-connected" }
  | { status: "error"; message: string }
  /** `stale`: the last refresh failed (offline); the list shows the last known state. */
  | { status: "ready"; jobs: CaptionJob[]; stale?: string }

const POLL_MS = 5000
const messageOf = (error: unknown, fallback: string) => (error instanceof ApiError ? error.message : fallback)

/**
 * The signed-in user's AI jobs and whether the AI service is ready (both from the server).
 * Polls only while a job is still running.
 */
export function useCaptionJobs(projectId?: string, options: { pollMs?: number } = {}) {
  const pollMs = options.pollMs ?? POLL_MS
  const user = useAuthUser()
  const signedIn = api.configured && user.status === "signed-in"
  const [state, setState] = useState<JobsState>({ status: "loading" })
  const [service, setService] = useState<AiServiceStatus | null>(null)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    if (!signedIn) return
    let alive = true
    let timer: ReturnType<typeof setTimeout> | undefined
    const controller = new AbortController()
    ai.status(controller.signal).then(s => alive && setService(s), () => alive && setService(null))
    const load = () =>
      ai.list(projectId, controller.signal).then(
        ({ items }) => {
          if (!alive) return
          const jobs = items.map(toCaptionJob)
          setState({ status: "ready", jobs })
          if (jobs.some(isActiveJob)) timer = setTimeout(load, pollMs)
        },
        (error: unknown) => {
          if (!alive || controller.signal.aborted) return
          const message = messageOf(error, "작업 목록을 불러오지 못했어요.")
          // A dropped connection while a job runs: keep the last known jobs and try again.
          if (error instanceof ApiError && (error.code === "network" || error.code === "offline")) {
            setState(s => (s.status === "ready" ? { ...s, stale: message } : { status: "error", message }))
            timer = setTimeout(load, Math.max(pollMs, 5000))
            return
          }
          setState({ status: "error", message })
        },
      )
    void load()
    return () => {
      alive = false
      clearTimeout(timer)
      controller.abort()
    }
  }, [signedIn, projectId, attempt, pollMs])

  /** Reloads the list without showing the loading state. */
  const refresh = useCallback(() => setAttempt(n => n + 1), [])

  const retry = useCallback(() => {
    setState({ status: "loading" })
    setAttempt(n => n + 1)
  }, [])

  /** Runs a job action and puts the server's answer in the list. Returns an error message or null. */
  const act = useCallback(async (run: () => ReturnType<typeof ai.cancel>) => {
    try {
      const job = toCaptionJob(await run())
      setState(s => (s.status === "ready" ? { status: "ready", jobs: s.jobs.map(j => (j.id === job.id ? job : j)) } : s))
      if (isActiveJob(job)) setAttempt(n => n + 1) // resume polling
      return null
    } catch (error) {
      return messageOf(error, "요청을 처리하지 못했어요.")
    }
  }, [])
  const cancelJob = useCallback((id: string) => act(() => ai.cancel(id)), [act])
  const retryJob = useCallback((id: string) => act(() => ai.retry(id)), [act])

  const visible: JobsState = !api.configured || user.status === "guest" ? { status: "not-connected" } : user.status === "loading" ? { status: "loading" } : state
  return { state: visible, retry, refresh, service: signedIn ? service : null, signedIn, cancelJob, retryJob }
}
