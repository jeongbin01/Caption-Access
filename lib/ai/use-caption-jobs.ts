"use client"

import { useCallback, useEffect, useState } from "react"
import { isActiveJob } from "./jobs"
import { captionAi, type CaptionJob } from "./types"

export type JobsState =
  | { status: "loading" }
  | { status: "not-connected" }
  | { status: "error"; message: string }
  | { status: "ready"; jobs: CaptionJob[] }

const POLL_MS = 5000

/** Loads jobs from the AI provider; polls only while a job is still running. */
export function useCaptionJobs() {
  const [state, setState] = useState<JobsState>(() => (captionAi.connected ? { status: "loading" } : { status: "not-connected" }))
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    if (!captionAi.connected) return
    let alive = true
    let timer: ReturnType<typeof setTimeout> | undefined
    const load = () =>
      captionAi.listJobs().then(
        jobs => {
          if (!alive) return
          setState({ status: "ready", jobs })
          if (jobs.some(isActiveJob)) timer = setTimeout(load, POLL_MS)
        },
        (error: unknown) => {
          if (!alive) return
          setState({ status: "error", message: error instanceof Error ? error.message : "작업 목록을 불러오지 못했어요." })
        },
      )
    void load()
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [attempt])

  const retry = useCallback(() => {
    setState({ status: "loading" })
    setAttempt(n => n + 1)
  }, [])

  return { state, retry, provider: captionAi }
}
