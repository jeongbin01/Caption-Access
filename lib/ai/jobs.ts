/** Pure helpers for presenting AI caption jobs. Jobs only ever come from the server. */
import { AI_FEATURES, JOB_STATUS_LABEL, type CaptionJob, type CaptionJobStatus } from "./types"

export const ACTIVE_STATUSES: CaptionJobStatus[] = ["awaiting-consent", "uploading", "queued", "processing"]

export const isActiveJob = (job: Pick<CaptionJob, "status">) => ACTIVE_STATUSES.includes(job.status)

export type JobGroup = "active" | "review" | "done"

export function jobGroup(status: CaptionJobStatus): JobGroup {
  if (status === "needs-review") return "review"
  return ACTIVE_STATUSES.includes(status) ? "active" : "done"
}

export function summarizeJobs(jobs: Pick<CaptionJob, "status">[]): Record<JobGroup, number> {
  const counts: Record<JobGroup, number> = { active: 0, review: 0, done: 0 }
  for (const job of jobs) counts[jobGroup(job.status)]++
  return counts
}

/** Progress text; only uploading/processing report a number. */
export function jobProgressLabel(job: Pick<CaptionJob, "status" | "progress">) {
  if ((job.status === "uploading" || job.status === "processing") && typeof job.progress === "number") {
    return `${JOB_STATUS_LABEL[job.status]} ${Math.round(Math.min(1, Math.max(0, job.progress)) * 100)}%`
  }
  return JOB_STATUS_LABEL[job.status]
}

/** "3분 20초" style duration for usage reported by the server. */
export function formatSeconds(total: number) {
  const s = Math.max(0, Math.round(total))
  const m = Math.floor(s / 60)
  return m ? `${m}분${s % 60 ? ` ${s % 60}초` : ""}` : `${s}초`
}

export const featureLabels = (job: Pick<CaptionJob, "features">) => job.features.map(id => AI_FEATURES.find(f => f.id === id)?.label ?? id)

/** Jobs that need the user's attention first, then newest. */
export function sortJobs<T extends Pick<CaptionJob, "status" | "createdAt">>(jobs: T[]): T[] {
  const rank: Record<JobGroup, number> = { review: 0, active: 1, done: 2 }
  return [...jobs].sort((a, b) => rank[jobGroup(a.status)] - rank[jobGroup(b.status)] || b.createdAt - a.createdAt)
}

/** The order a job moves through — shown as a guide, never as a real job. */
export const JOB_FLOW: { status: CaptionJobStatus; description: string }[] = [
  { status: "awaiting-consent", description: "업로드할 내용을 확인하고 동의해요." },
  { status: "uploading", description: "음성 트랙을 암호화해 전송해요." },
  { status: "queued", description: "처리 순서를 기다려요." },
  { status: "processing", description: "자막 초안을 만들어요." },
  { status: "needs-review", description: "결과를 검토하고 반영할지 정해요." },
  { status: "completed", description: "검토한 자막이 프로젝트에 반영돼요." },
]
