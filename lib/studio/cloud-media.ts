"use client"

/**
 * Files stored with an account project (signed-in users only).
 *
 * - Upload with real progress (XMLHttpRequest), cancel and retry. The file stays in memory
 *   until the upload finishes so a retry needs no re-pick.
 * - Playback uses the server's short-lived signed link. When it expires (the <video> errors on
 *   the next range request) `refreshPlayback` fetches a new one; the player keeps its position.
 * - Local playback (object URL of the user's own file) is unchanged and needs none of this.
 */
import { api, ApiError } from "@/lib/api"
import { checkUploadFile, mediaApi, type Media, type MediaKind } from "@/lib/api/media"
import { createStore } from "@/lib/store"

export const media = mediaApi(api)

export type UploadState = {
  projectId: string
  file: File
  kind: MediaKind
  loaded: number
  total: number
  status: "uploading" | "failed" | "canceled"
  error: string | null
  /** Server error code, e.g. `consent_required` / `consent_outdated` → ask for consent again. */
  code: string | null
}

export type CloudPlayback = { mediaId: string; name: string; url: string; expiresAt: number }

type CloudMediaState = {
  projectId: string | null
  items: Media[] | null
  listStatus: "idle" | "loading" | "ready" | "error"
  listError: string | null
  upload: UploadState | null
  playback: CloudPlayback | null
}

const INITIAL: CloudMediaState = { projectId: null, items: null, listStatus: "idle", listError: null, upload: null, playback: null }

export const cloudMediaStore = createStore<CloudMediaState>(INITIAL)
export const useCloudMedia = cloudMediaStore.useStore

let uploadController: AbortController | null = null
let listSeq = 0

const messageOf = (error: unknown, fallback: string) => (error instanceof ApiError ? error.message : fallback)
const isAbort = (error: unknown) => error instanceof DOMException && error.name === "AbortError"
const fileName = (item: Pick<Media, "original_filename" | "kind">) => item.original_filename ?? (item.kind === "video" ? "영상 파일" : "오디오 파일")

const beforeUnload = (event: BeforeUnloadEvent) => event.preventDefault()
const guardUnload = (on: boolean) => {
  if (typeof window === "undefined") return
  if (on) window.addEventListener("beforeunload", beforeUnload)
  else window.removeEventListener("beforeunload", beforeUnload)
}

export const cloudMedia = {
  /** Switches to a project's files (null = none open). An upload already running continues. */
  bind(projectId: string | null) {
    const state = cloudMediaStore.getState()
    if (state.projectId === projectId) return
    listSeq++
    cloudMediaStore.setState({ projectId, items: null, listStatus: "idle", listError: null, playback: null })
  },

  async refresh() {
    const { projectId } = cloudMediaStore.getState()
    if (!projectId) return
    const seq = ++listSeq
    cloudMediaStore.setState({ listStatus: "loading", listError: null })
    try {
      const { items } = await media.list(projectId)
      if (seq === listSeq) cloudMediaStore.setState({ items, listStatus: "ready" })
    } catch (error) {
      if (seq === listSeq) cloudMediaStore.setState({ listStatus: "error", listError: messageOf(error, "파일 목록을 불러오지 못했어요.") })
    }
  },

  /** Starts (or restarts) an upload. Resolves with the stored file, or null if it failed or was canceled. */
  async upload(file: File): Promise<Media | null> {
    const { projectId, upload: current } = cloudMediaStore.getState()
    if (!projectId) return null
    if (current?.status === "uploading") return null
    const check = checkUploadFile(file)
    if (!check.ok) {
      cloudMediaStore.setState({ upload: { projectId, file, kind: "video", loaded: 0, total: file.size, status: "failed", error: check.message, code: "invalid_file" } })
      return null
    }
    const controller = new AbortController()
    uploadController = controller
    const patch = (next: Partial<UploadState>) =>
      cloudMediaStore.setState(s => (s.upload && s.upload.file === file ? { upload: { ...s.upload, ...next } } : {}))
    cloudMediaStore.setState({ upload: { projectId, file, kind: check.kind, loaded: 0, total: file.size, status: "uploading", error: null, code: null } })
    guardUnload(true)
    try {
      const stored = await media.upload(projectId, check.kind, file, {
        signal: controller.signal,
        onProgress: (loaded, total) => patch({ loaded, total: total || file.size }),
      })
      cloudMediaStore.setState(s => ({
        upload: null,
        items: s.projectId === projectId ? [stored, ...(s.items ?? []).filter(i => i.id !== stored.id)] : s.items,
      }))
      return stored
    } catch (error) {
      if (isAbort(error)) patch({ status: "canceled", error: null, code: null })
      else patch({ status: "failed", error: messageOf(error, "업로드하지 못했어요. 잠시 후 다시 시도해 주세요."), code: error instanceof ApiError ? error.code : null })
      return null
    } finally {
      if (uploadController === controller) uploadController = null
      guardUnload(false)
    }
  },

  cancelUpload() {
    uploadController?.abort()
  },

  retryUpload() {
    const { upload } = cloudMediaStore.getState()
    return upload && upload.status !== "uploading" ? cloudMedia.upload(upload.file) : Promise.resolve(null)
  },

  dismissUpload() {
    if (cloudMediaStore.getState().upload?.status !== "uploading") cloudMediaStore.setState({ upload: null })
  },

  async remove(id: string): Promise<string | null> {
    try {
      await media.remove(id)
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 404)) return messageOf(error, "파일을 삭제하지 못했어요.")
    }
    cloudMediaStore.setState(s => ({
      items: s.items?.filter(i => i.id !== id) ?? null,
      playback: s.playback?.mediaId === id ? null : s.playback,
    }))
    return null
  },

  /** Plays a stored file through a fresh signed link. Returns an error message on failure. */
  async play(item: Media): Promise<string | null> {
    try {
      const link = await media.downloadUrl(item.id)
      cloudMediaStore.setState({ playback: { mediaId: item.id, name: fileName(item), url: link.url, expiresAt: Date.now() + link.expires_in * 1000 } })
      return null
    } catch (error) {
      return messageOf(error, "재생 링크를 받지 못했어요.")
    }
  },

  /** New signed link for the file being played (the old one expired). False if it can't be renewed. */
  async refreshPlayback(): Promise<boolean> {
    const current = cloudMediaStore.getState().playback
    if (!current) return false
    try {
      const link = await media.downloadUrl(current.mediaId)
      cloudMediaStore.setState(s =>
        s.playback?.mediaId === current.mediaId ? { playback: { ...current, url: link.url, expiresAt: Date.now() + link.expires_in * 1000 } } : {},
      )
      return true
    } catch (error) {
      // Deleted or purged meanwhile: stop pointing at it.
      if (error instanceof ApiError && error.status === 404) cloudMediaStore.setState(s => ({ playback: null, items: s.items?.filter(i => i.id !== current.mediaId) ?? null }))
      return false
    }
  },

  stopPlayback() {
    cloudMediaStore.setState({ playback: null })
  },
}

export { fileName as cloudFileName }
