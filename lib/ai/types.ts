/**
 * AI caption processing — interfaces only.
 *
 * No AI service is connected in this build. The UI must never present work as
 * processed by AI: `notConnectedProvider` rejects every call, and screens show a
 * "미연결" state. A real provider must run on the server (API keys never reach the
 * client) and the server must verify usage against the user's plan.
 */
import type { Cue } from "@/lib/captions/types"

export type AiFeature = "transcription" | "translation" | "diarization" | "sound-description" | "music-description" | "correction" | "sync"

export const AI_FEATURES: { id: AiFeature; label: string; description: string; minimumPlan: "free" | "starter" | "creator-pro" }[] = [
  { id: "transcription", label: "음성 인식", description: "대사를 받아 적어 자막 초안을 만들어요.", minimumPlan: "free" },
  { id: "diarization", label: "화자 분리", description: "누가 말하는지 구분해 화자 이름 자리를 채워요.", minimumPlan: "starter" },
  { id: "sound-description", label: "효과음·환경음 설명", description: "[문 닫히는 소리]처럼 대사가 아닌 소리를 설명해요.", minimumPlan: "starter" },
  { id: "music-description", label: "배경음악 설명", description: "♪ 긴장감 있는 음악 ♪처럼 분위기를 전달해요.", minimumPlan: "starter" },
  { id: "translation", label: "다국어 번역", description: "완성된 자막을 다른 언어로 옮겨요.", minimumPlan: "creator-pro" },
  { id: "correction", label: "AI 자막 교정", description: "맞춤법과 띄어쓰기, 읽기 속도를 다듬을 제안을 만들어요.", minimumPlan: "creator-pro" },
  { id: "sync", label: "자막 싱크 수정", description: "음성에 맞춰 자막 시작·끝 시간을 보정해요.", minimumPlan: "creator-pro" },
]

export type CaptionJobStatus =
  | "awaiting-consent" // user must confirm what will be uploaded
  | "uploading"
  | "queued"
  | "processing"
  | "needs-review" // AI output exists; user reviews/edits before it replaces anything
  | "completed"
  | "failed"
  | "canceled"

export type CaptionJob = {
  id: string
  projectId: string
  features: AiFeature[]
  sourceLanguage: string
  targetLanguages: string[]
  status: CaptionJobStatus
  /** 0–1, only meaningful while uploading/processing. */
  progress?: number
  /** Billable minutes reported by the server — never computed on the client. */
  billedMinutes?: number
  error?: { code: "not-connected" | "quota-exceeded" | "unsupported-media" | "network" | "internal"; message: string }
  /** Proposed cues; applied only after the user accepts them in review. */
  result?: Cue[]
  createdAt: number
}

export type CreateJobInput = Pick<CaptionJob, "projectId" | "features" | "sourceLanguage" | "targetLanguages"> & { consentGivenAt: number }

export interface CaptionAiProvider {
  readonly connected: boolean
  readonly name: string
  createJob(input: CreateJobInput): Promise<CaptionJob>
  /** The signed-in user's jobs, as reported by the server. */
  listJobs(): Promise<CaptionJob[]>
  getJob(id: string): Promise<CaptionJob>
  cancelJob(id: string): Promise<void>
}

export class AiNotConnectedError extends Error {
  readonly code = "not-connected" as const
  constructor() {
    super("AI 자막 서비스가 아직 연결되지 않았어요.")
  }
}

export const notConnectedProvider: CaptionAiProvider = {
  connected: false,
  name: "미연결",
  createJob: () => Promise.reject(new AiNotConnectedError()),
  listJobs: () => Promise.reject(new AiNotConnectedError()),
  getJob: () => Promise.reject(new AiNotConnectedError()),
  cancelJob: () => Promise.reject(new AiNotConnectedError()),
}

/** The provider used by the app. Replace with a server-backed client when available. */
export const captionAi: CaptionAiProvider = notConnectedProvider

export const JOB_STATUS_LABEL: Record<CaptionJobStatus, string> = {
  "awaiting-consent": "업로드 동의 대기",
  uploading: "업로드 중",
  queued: "대기 중",
  processing: "처리 중",
  "needs-review": "검토 필요",
  completed: "완료",
  failed: "실패",
  canceled: "취소됨",
}
