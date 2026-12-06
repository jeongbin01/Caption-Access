/**
 * Uploaded media (`/api/v1/.../media`). Shapes mirror backend/app/schemas/media.py.
 * Uploads belong to a project stored in the account; playback uses short-lived signed links.
 */
import type { ApiClient } from "./client"

export type MediaKind = "audio" | "video"

export type Media = {
  id: string
  project_id: string | null
  kind: MediaKind
  status: "pending_upload" | "uploaded" | "verified" | "rejected" | "deleted"
  original_filename: string | null
  mime_type: string
  size_bytes: number
  sha256: string | null
  created_at: string
  expires_at: string
}

export type DownloadUrl = { url: string; expires_in: number }

/** Server limits (backend MAX_UPLOAD_MB / MEDIA_RETENTION_DAYS defaults). */
export const MAX_UPLOAD_MB = 500
export const MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
export const MEDIA_RETENTION_DAYS = 7

/** Extensions the server accepts (backend/app/services/file_types.py). */
const AUDIO_EXT = ["mp3", "wav", "m4a", "aac", "ogg", "flac", "webm"]
const VIDEO_EXT = ["mp4", "m4v", "mov", "webm"]
export const MEDIA_ACCEPT = [...new Set([...AUDIO_EXT, ...VIDEO_EXT])].map(ext => `.${ext}`).join(",") + ",audio/*,video/*"

export type UploadCheck = { ok: true; kind: MediaKind } | { ok: false; message: string }

/** Client-side pre-check; the server checks extension, MIME type and file contents again. */
export function checkUploadFile(file: Pick<File, "name" | "size" | "type">): UploadCheck {
  const ext = file.name.toLowerCase().split(".").pop() ?? ""
  const kind: MediaKind | null = file.type.startsWith("video/") ? "video" : file.type.startsWith("audio/") ? "audio" : null
  if (!kind || !(kind === "video" ? VIDEO_EXT : AUDIO_EXT).includes(ext)) {
    return { ok: false, message: "지원하지 않는 파일 형식이에요. MP4·MOV·WebM 영상이나 MP3·WAV·M4A·AAC·OGG·FLAC 오디오를 선택해 주세요." }
  }
  if (file.size === 0) return { ok: false, message: "빈 파일은 올릴 수 없어요." }
  if (file.size > MAX_UPLOAD_BYTES) return { ok: false, message: `파일이 너무 커요. ${MAX_UPLOAD_MB}MB 이하로 올려 주세요.` }
  return { ok: true, kind }
}

/** Whole days left before the retention purge (0 = today). */
export function daysLeft(expiresAt: string, now = Date.now()) {
  return Math.max(0, Math.ceil((Date.parse(expiresAt) - now) / 86_400_000))
}

export const mediaApi = (client: ApiClient) => ({
  /** Needs the matching upload consent (ai_audio_upload / ai_video_upload) at the current version first. */
  upload: (projectId: string, kind: MediaKind, file: File, options: { signal?: AbortSignal; onProgress?: (loaded: number, total: number) => void } = {}) =>
    client.upload<Media>(
      `/api/v1/projects/${encodeURIComponent(projectId)}/media?kind=${kind}&filename=${encodeURIComponent(file.name)}`,
      file,
      { contentType: file.type, ...options },
    ),
  list: (projectId: string, signal?: AbortSignal) =>
    client.request<{ items: Media[] }>(`/api/v1/projects/${encodeURIComponent(projectId)}/media`, { signal }),
  get: (id: string, signal?: AbortSignal) => client.request<Media>(`/api/v1/media/${encodeURIComponent(id)}`, { signal }),
  /** Time-limited link usable as <audio>/<video> src (supports seeking). */
  downloadUrl: (id: string, signal?: AbortSignal) => client.request<DownloadUrl>(`/api/v1/media/${encodeURIComponent(id)}/download-url`, { signal }),
  remove: (id: string) => client.request<void>(`/api/v1/media/${encodeURIComponent(id)}`, { method: "DELETE" }),
})
