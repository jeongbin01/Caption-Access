/** Projects / tracks / cues API. Shapes mirror backend/app/schemas/project.py (times in seconds). */
import type { Cue } from "@/lib/captions/types"
import type { ProjectMedia, StudioProject } from "@/lib/studio/projects"
import type { ApiClient } from "./client"

export type ApiCue = { id: string; start: number; end: number; kind: Cue["kind"]; speaker?: string | null; text: string }

export type ApiProject = {
  id: string
  title: string
  language: string
  media: ProjectMedia
  local_id: string | null
  revision: number
  created_at: string
  updated_at: string
  primary_track_id: string | null
  cue_count: number
}

export type ApiTrack = {
  id: string
  project_id: string
  language: string
  label: string
  is_primary: boolean
  source: "manual" | "import" | "ai" | "translation"
  revision: number
  cue_count: number
}

export type ApiProjectDetail = ApiProject & { primary_track: (ApiTrack & { cues: ApiCue[] }) | null }

export type CueSave =
  | { mode: "replace"; base_revision: number; cues: ApiCue[] }
  | { mode: "patch"; base_revision: number; upsert: ApiCue[]; delete: string[] }

export type CueSaveResult = { track_id: string; revision: number; cue_count: number; updated_at: string }

export const toApiCue = (cue: Cue): ApiCue => ({ id: cue.id, start: cue.start, end: cue.end, kind: cue.kind, speaker: cue.speaker || null, text: cue.text })

export const fromApiCue = (cue: ApiCue): Cue => ({ id: cue.id, start: cue.start, end: cue.end, kind: cue.kind, text: cue.text, ...(cue.speaker ? { speaker: cue.speaker } : {}) })

export function toStudioProject(detail: ApiProjectDetail): StudioProject {
  return {
    version: 1,
    id: detail.id,
    title: detail.title,
    language: detail.language,
    media: detail.media,
    cues: (detail.primary_track?.cues ?? []).map(fromApiCue),
    createdAt: Date.parse(detail.created_at),
    updatedAt: Date.parse(detail.updated_at),
  }
}

export const projectsApi = (client: ApiClient) => ({
  list: (limit = 200) => client.request<{ items: ApiProject[]; total: number }>(`/api/v1/projects?limit=${limit}`),
  get: (id: string) => client.request<ApiProjectDetail>(`/api/v1/projects/${encodeURIComponent(id)}`),
  create: (body: { id: string; title: string; language: string; media: ProjectMedia; cues: ApiCue[]; local_id?: string }) =>
    client.request<ApiProjectDetail>("/api/v1/projects", { method: "POST", body }),
  update: (id: string, body: { base_revision: number; title?: string; language?: string; media?: ProjectMedia }) =>
    client.request<ApiProject>(`/api/v1/projects/${encodeURIComponent(id)}`, { method: "PATCH", body }),
  remove: (id: string) => client.request<void>(`/api/v1/projects/${encodeURIComponent(id)}`, { method: "DELETE" }),
  saveCues: (trackId: string, body: CueSave) => client.request<CueSaveResult>(`/api/v1/tracks/${encodeURIComponent(trackId)}/cues`, { method: "PUT", body }),
})

export type ProjectsApi = ReturnType<typeof projectsApi>
