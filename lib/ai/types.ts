/**
 * AI caption processing — shared types.
 *
 * Jobs live on the server (`/api/v1/ai/...`, see lib/api/ai.ts). No speech-recognition
 * model is installed yet: the server reports `available: false`, job requests are refused,
 * and screens show "준비 중". The UI must never present work as processed by AI. Usage is
 * measured and verified by the server only.
 */
import type { AiJobStage } from "@/lib/api/ai"
import type { Cue } from "@/lib/captions/types"

export type AiFeature = "transcription" | "translation" | "diarization" | "sound-description" | "music-description" | "correction" | "sync"

export const AI_FEATURES: { id: AiFeature; label: string; description: string; minimumPlan: "free" | "starter" | "creator-pro" }[] = [
  { id: "transcription", label: "음성 인식", description: "대사를 받아 적어 자막 초안을 만들어요.", minimumPlan: "free" },
  { id: "diarization", label: "화자 분리", description: "누가 말하는지 구분해 화자 이름 자리를 채워요.", minimumPlan: "starter" },
  { id: "sound-description", label: "효과음·환경음 설명", description: "[문 닫히는 소리]처럼 대사가 아닌 소리를 설명해요.", minimumPlan: "starter" },
  { id: "music-description", label: "음악 구간 표시", description: "♪ 음악이 흐름 ♪처럼 음악이 나오는 구간을 알려요.", minimumPlan: "starter" },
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
  /** Current pipeline stage while processing (server-reported). */
  stage?: AiJobStage
  /** Billable seconds reported by the server — never computed on the client. */
  billedSeconds?: number
  attempts?: number
  maxAttempts?: number
  /** Server error code (e.g. `ai_unavailable`, `quota_exceeded`, `audio_extract_failed`) and a message to show. */
  error?: { code: string; message: string }
  /** Proposed cues; applied only after the user accepts them in review. */
  result?: Cue[]
  createdAt: number
}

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
