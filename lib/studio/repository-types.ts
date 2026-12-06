import type { ProjectSummary, StudioProject } from "./projects"

export type RepoErrorCode = "not-found" | "corrupt" | "storage-full" | "unauthorized" | "conflict" | "network" | "unknown"
export type RepoError = { code: RepoErrorCode; message: string }
/** `warning`: the call succeeded with partial data (e.g. cloud list failed, browser projects shown). */
export type RepoResult<T> = { ok: true; value: T; warning?: RepoError } | { ok: false; error: RepoError }

export type SaveOptions = {
  /** Shown in the project list for demo media. */
  demoTitle?: string
}

export interface ProjectRepository {
  readonly kind: "local" | "remote" | "hybrid"
  list(): Promise<RepoResult<ProjectSummary[]>>
  load(id: string): Promise<RepoResult<StudioProject>>
  save(project: StudioProject, options?: SaveOptions): Promise<RepoResult<{ updatedAt: number }>>
  remove(id: string): Promise<RepoResult<void>>
}

export const REPO_MESSAGES: Record<RepoErrorCode, string> = {
  "not-found": "프로젝트를 찾을 수 없어요.",
  corrupt: "프로젝트 데이터가 손상되어 열 수 없어요.",
  "storage-full": "프로젝트를 저장할 공간이 부족해요. 사용하지 않는 프로젝트를 삭제해 주세요.",
  unauthorized: "로그인이 필요해요. 다시 로그인해 주세요.",
  conflict: "다른 곳에서 먼저 수정된 프로젝트예요.",
  network: "네트워크에 연결할 수 없어요. 연결을 확인하고 다시 시도해 주세요.",
  unknown: "프로젝트를 처리하지 못했어요. 잠시 후 다시 시도해 주세요.",
}

export const ok = <T>(value: T, warning?: RepoError): RepoResult<T> => (warning ? { ok: true, value, warning } : { ok: true, value })
export const fail = <T>(code: RepoErrorCode, message = REPO_MESSAGES[code]): RepoResult<T> => ({ ok: false, error: { code, message } })
