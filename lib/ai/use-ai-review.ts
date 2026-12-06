"use client"

import { useEffect, useState } from "react"
import { z } from "zod"
import { ApiError } from "@/lib/api"
import type { AiDecisions, AiResult } from "@/lib/api/ai"
import { readStored, writeStored } from "@/lib/storage/local"
import { isActiveJob } from "./jobs"
import type { ReviewEdits, SpeakerNames } from "./review"
import { ai, useCaptionJobs } from "./use-caption-jobs"

/** Faster than the jobs page: the studio shows the running stage. */
const STUDIO_POLL_MS = 2000
const EMPTY_EDITS: ReviewEdits = {}
const EMPTY_NAMES: SpeakerNames = {}

export type ResultState =
  | { status: "none" }
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; result: AiResult }

const editsSchema = z.object({
  edits: z.record(z.string(), z.object({
    text: z.string().max(2000).optional(), start: z.number().optional(), end: z.number().optional(),
    kind: z.enum(["dialogue", "effect", "music"]).optional(), speaker: z.string().max(20).nullable().optional(),
  })),
  names: z.record(z.string(), z.string().max(20)),
})
const storageKey = (jobId: string) => `caption-access:ai-review:${jobId}`
function readEdits(jobId: string) {
  const value = readStored(storageKey(jobId), editsSchema, { edits: {}, names: {} }).value
  return { jobId, edits: value.edits as ReviewEdits, names: value.names }
}

export const errorMessage = (error: unknown, fallback: string) =>
  error instanceof ApiError ? (error.status === 401 ? "로그인이 만료되었어요. 다시 로그인해 주세요." : error.message) : fallback

/**
 * The newest AI job of the open project, its proposal, and the user's review work on it.
 * Local edits and speaker names are kept in this browser per job, so a reload keeps them;
 * applied/discarded decisions are stored on the server.
 */
export function useAiReview(projectId: string | undefined) {
  const jobs = useCaptionJobs(projectId, { pollMs: STUDIO_POLL_MS })
  const latest = jobs.state.status === "ready" ? [...jobs.state.jobs].sort((a, b) => b.createdAt - a.createdAt)[0] ?? null : null
  const reviewable = latest && (latest.status === "needs-review" || latest.status === "completed")
  const [attempt, setAttempt] = useState(0)
  const jobId = reviewable ? latest.id : null
  const fetchKey = jobId ? `${jobId}:${attempt}` : null
  // The result for `fetchKey`; anything else means "still loading" (no setState inside the effect body).
  const [fetched, setFetched] = useState<{ key: string; state: ResultState } | null>(null)
  const [local, setLocal] = useState<{ jobId: string; edits: ReviewEdits; names: SpeakerNames } | null>(null)

  useEffect(() => {
    if (!jobId || !fetchKey) return
    const controller = new AbortController()
    ai.result(jobId, controller.signal).then(
      value => setFetched({ key: fetchKey, state: { status: "ready", result: value } }),
      error => !controller.signal.aborted && setFetched({ key: fetchKey, state: { status: "error", message: errorMessage(error, "AI 결과를 불러오지 못했어요.") } }),
    )
    return () => controller.abort()
  }, [jobId, fetchKey])

  // Edits saved in this browser for the job (the React Compiler memoizes this per job id).
  const current = local?.jobId === jobId ? local : jobId ? readEdits(jobId) : null
  const result: ResultState = !fetchKey ? { status: "none" } : fetched?.key === fetchKey ? fetched.state : { status: "loading" }

  const persist = (next: { jobId: string; edits: ReviewEdits; names: SpeakerNames }) => {
    setLocal(next)
    writeStored(storageKey(next.jobId), { edits: next.edits, names: next.names })
  }

  const editProposal = (id: string, patch: ReviewEdits[string]) => {
    if (current) persist({ ...current, edits: { ...current.edits, [id]: { ...current.edits[id], ...patch } } })
  }
  const resetProposal = (id: string) => {
    if (!current) return
    const edits = { ...current.edits }
    delete edits[id]
    persist({ ...current, edits })
  }
  const renameSpeaker = (from: string, to: string) => {
    if (current) persist({ ...current, names: { ...current.names, [from]: to.slice(0, 20) } })
  }

  const { refresh } = jobs
  // A request from any AI dialog (toolbar or panel) shows up without waiting for the next poll.
  useEffect(() => {
    window.addEventListener("caption-access:ai-requested", refresh)
    return () => window.removeEventListener("caption-access:ai-requested", refresh)
  }, [refresh])
  /** Records decisions on the server; the returned result replaces the shown one. */
  const decide = async (body: AiDecisions): Promise<string | null> => {
    if (!jobId || !fetchKey) return "검토할 결과가 없어요."
    try {
      const next = await ai.decide(jobId, body)
      setFetched({ key: fetchKey, state: { status: "ready", result: next } })
      refresh() // job status may have moved to "completed"
      return null
    } catch (error) {
      return errorMessage(error, "결정을 저장하지 못했어요.")
    }
  }

  const discarded = new Set(result.status === "ready" ? result.result.review.discarded : [])

  return {
    jobs,
    latest,
    running: latest ? isActiveJob(latest) : false,
    result,
    edits: current?.edits ?? EMPTY_EDITS,
    names: current?.names ?? EMPTY_NAMES,
    discarded,
    editProposal,
    resetProposal,
    renameSpeaker,
    decide,
    reloadResult: () => setAttempt(n => n + 1),
  }
}
