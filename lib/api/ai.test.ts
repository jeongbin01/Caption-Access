import { describe, expect, it } from "vitest"
import { formatSeconds, jobProgressLabel } from "@/lib/ai/jobs"
import { toCaptionJob, type ApiAiJob } from "./ai"

const base: ApiAiJob = {
  id: "j1",
  project_id: "p1",
  media_asset_id: "m1",
  features: ["transcription"],
  source_language: "ko",
  target_languages: [],
  status: "processing",
  progress: 0.42,
  error_code: null,
  error_message: null,
  attempts: 1,
  max_attempts: 3,
  billed_seconds: null,
  created_at: "2026-11-30T00:00:00Z",
  started_at: null,
  finished_at: null,
  updated_at: "2026-11-30T00:00:00Z",
}

describe("toCaptionJob", () => {
  it("maps server jobs without inventing values", () => {
    const job = toCaptionJob(base)
    expect(job).toMatchObject({ id: "j1", projectId: "p1", status: "processing", progress: 0.42, attempts: 1, maxAttempts: 3 })
    expect(job.billedSeconds).toBeUndefined()
    expect(job.error).toBeUndefined()
    expect(jobProgressLabel(job)).toBe("처리 중 42%")
  })
  it("keeps unknown progress unknown and carries server errors", () => {
    const job = toCaptionJob({ ...base, status: "failed", progress: null, error_code: "quota_exceeded", error_message: "이번 달 사용량을 모두 썼어요." })
    expect(job.progress).toBeUndefined()
    expect(job.error).toEqual({ code: "quota_exceeded", message: "이번 달 사용량을 모두 썼어요." })
    expect(jobProgressLabel(toCaptionJob({ ...base, progress: null }))).toBe("처리 중")
  })
})

describe("formatSeconds", () => {
  it("formats usage durations", () => {
    expect(formatSeconds(45)).toBe("45초")
    expect(formatSeconds(120)).toBe("2분")
    expect(formatSeconds(200)).toBe("3분 20초")
  })
})
