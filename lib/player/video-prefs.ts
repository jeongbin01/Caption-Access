import { z } from "zod"
import { STORAGE_KEYS, readStored, writeStored } from "@/lib/storage/local"

/** Per-video viewing preferences (kept separately from the global caption style). */
export const videoPrefsSchema = z.object({
  version: z.literal(1),
  time: z.number().min(0).catch(0),
  rate: z.number().min(0.25).max(3).catch(1),
  volume: z.number().min(0).max(1).catch(1),
  muted: z.boolean().catch(false),
  captionsOn: z.boolean().catch(true),
  trackId: z.string().nullable().catch(null),
  /** Caption placement for this video only; null = follow the global caption style. */
  placement: z
    .object({ position: z.enum(["bottom", "middle", "top"]), offset: z.number().min(0).max(40) })
    .nullable()
    .catch(null),
  updatedAt: z.number().catch(0),
})

export type VideoPrefs = z.infer<typeof videoPrefsSchema>

export const DEFAULT_VIDEO_PREFS: VideoPrefs = { version: 1, time: 0, rate: 1, volume: 1, muted: false, captionsOn: true, trackId: null, placement: null, updatedAt: 0 }

export const readVideoPrefs = (videoId: string) => readStored(STORAGE_KEYS.video(videoId), videoPrefsSchema, DEFAULT_VIDEO_PREFS).value

export const writeVideoPrefs = (videoId: string, prefs: VideoPrefs) => writeStored(STORAGE_KEYS.video(videoId), { ...prefs, updatedAt: Date.now() })

export const PLAYBACK_RATES = [0.5, 0.75, 1, 1.25, 1.5, 1.75, 2] as const
