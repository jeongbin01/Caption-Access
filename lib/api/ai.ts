/** `/api/v1/ai/...` — AI caption jobs. Shapes mirror backend/app/schemas/ai.py. */
import type { AiFeature, CaptionJob, CaptionJobStatus } from "@/lib/ai/types"
import type { ApiClient } from "./client"

export type ApiAiJob = {
  id: string
  project_id: string
  media_asset_id: string | null
  features: AiFeature[]
  source_language: string
  target_languages: string[]
  status: CaptionJobStatus
  progress: number | null
  error_code: string | null
  error_message: string | null
  attempts: number
  max_attempts: number
  billed_seconds: number | null
  created_at: string
  started_at: string | null
  finished_at: string | null
  updated_at: string
  /** Stage of a running job, derived by the server from its real progress (backend app/ai/stages.py). */
  stage?: AiJobStage | null
}

export type AiJobStage = "preparing" | "extracting" | "transcription" | "diarization" | "sound-description" | "music-description" | "captions" | "saving"

export type AiIssue = { code: string; severity: "error" | "warning" | "review" | "info"; message: string }

/** One fused CC caption proposal (backend app/ai/fusion.py). `text` has no brackets or speaker label. */
export type AiCaption = {
  id: string
  start: number
  end: number
  kind: "dialogue" | "effect" | "music"
  text: string
  display_text: string
  speaker: string | null
  /** SPEAKER_01 … from diarization; only separates voices. */
  speaker_label?: string | null
  /** Model output of the stage that made this caption — not a probability of being right. */
  confidence: number | null
  score_type?: "word_probability" | "tagging_score"
  source: "speech" | "sound-event" | "music-detection" | string
  model: string | null
  model_version?: string | null
  review_status: "auto" | "needs_review"
  review_reasons: string[]
  issues: AiIssue[]
  sound_key?: string | null
  music_key?: string | null
  marker?: "whole" | "start" | "end"
  segment_id?: string
  background_candidate?: boolean
}

export type AiResultSummary = {
  result: "complete" | "partial" | "empty"
  language: string
  media_seconds: number | null
  total: number
  dialogue: number
  effect: number
  music: number
  speakers: number
  needs_review: number
  errors: number
  warnings: number
  failed_stages: string[]
}

export type AiStage = { status: "ok" | "failed"; error_code?: string; message?: string; [key: string]: unknown }

export type AiResult = {
  id: string
  job_id: string
  language: string | null
  captions: AiCaption[]
  summary: AiResultSummary | null
  quality: { counts: Record<AiIssue["severity"], number> } | null
  stages: Record<string, AiStage>
  partial: boolean
  review: { applied: string[]; discarded: string[] }
  applied_at: string | null
  discarded_at: string | null
}

export type AiDecisions = { applied?: string[]; discarded?: string[]; reset?: string[] }

export type AiServiceStatus = {
  available: boolean
  provider: string | null
  features: { id: AiFeature; ready: boolean }[]
  max_media_seconds: number
}

export type AiUsage = { period_month: string; reserved_seconds: number; settled_seconds: number; limit_seconds: number | null }

export type CreateAiJob = { media_id: string; features: AiFeature[]; source_language?: string; target_languages?: string[]; idempotency_key?: string }

export function toCaptionJob(job: ApiAiJob): CaptionJob {
  return {
    id: job.id,
    projectId: job.project_id,
    features: job.features,
    sourceLanguage: job.source_language,
    targetLanguages: job.target_languages,
    status: job.status,
    progress: job.progress ?? undefined,
    stage: job.stage ?? undefined,
    billedSeconds: job.billed_seconds ?? undefined,
    attempts: job.attempts,
    maxAttempts: job.max_attempts,
    error: job.error_code ? { code: job.error_code, message: job.error_message ?? "작업을 처리하지 못했어요." } : undefined,
    createdAt: Date.parse(job.created_at),
  }
}

const enc = encodeURIComponent

export const aiApi = (client: ApiClient) => ({
  status: (signal?: AbortSignal) => client.request<AiServiceStatus>("/api/v1/ai/status", { signal }),
  list: (projectId?: string, signal?: AbortSignal) =>
    client.request<{ items: ApiAiJob[] }>(`/api/v1/ai/jobs${projectId ? `?project_id=${enc(projectId)}` : ""}`, { signal }),
  get: (id: string, signal?: AbortSignal) => client.request<ApiAiJob>(`/api/v1/ai/jobs/${enc(id)}`, { signal }),
  create: (projectId: string, body: CreateAiJob) =>
    client.request<ApiAiJob>(`/api/v1/projects/${enc(projectId)}/ai/jobs`, { method: "POST", body }),
  cancel: (id: string) => client.request<ApiAiJob>(`/api/v1/ai/jobs/${enc(id)}/cancel`, { method: "POST" }),
  retry: (id: string) => client.request<ApiAiJob>(`/api/v1/ai/jobs/${enc(id)}/retry`, { method: "POST" }),
  usage: (signal?: AbortSignal) => client.request<AiUsage>("/api/v1/ai/usage", { signal }),
  result: (id: string, signal?: AbortSignal) => client.request<AiResult>(`/api/v1/ai/jobs/${enc(id)}/result`, { signal }),
  decide: (id: string, body: AiDecisions) => client.request<AiResult>(`/api/v1/ai/jobs/${enc(id)}/result/decisions`, { method: "POST", body }),
})
