"use client"

/**
 * In-memory session for a video the user opened from their own device.
 * The file never leaves the browser: it is played through an object URL and is
 * forgotten on reload (object URLs cannot be persisted).
 */
import type { CaptionTrack } from "@/lib/captions/types"
import { createStore } from "@/lib/store"

export type LocalMedia = { id: string; title: string; src: string; tracks: CaptionTrack[]; sizeLabel: string }

export const localMediaStore = createStore<{ media: LocalMedia | null }>({ media: null })

export function openLocalMedia(file: File, tracks: CaptionTrack[]) {
  const previous = localMediaStore.getState().media
  if (previous) URL.revokeObjectURL(previous.src)
  const media: LocalMedia = {
    // Same file name + size → same per-video preferences next time it is opened.
    id: `local-${hash(`${file.name}:${file.size}`)}`,
    title: file.name.replace(/\.[^.]+$/, ""),
    src: URL.createObjectURL(file),
    tracks,
    sizeLabel: `${(file.size / (1024 * 1024)).toFixed(1)}MB`,
  }
  localMediaStore.setState({ media })
  return media
}

function hash(text: string) {
  let h = 2166136261
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619)
  return (h >>> 0).toString(36)
}

export const MAX_SUBTITLE_BYTES = 5 * 1024 * 1024
export const SUBTITLE_ACCEPT = ".srt,.vtt,text/vtt,application/x-subrip"
