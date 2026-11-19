/**
 * Caption quality checks shown in the studio.
 * Reading speed follows common Korean subtitle guidance (~12 characters/second).
 */
import type { Cue } from "@/lib/captions/types"

export type IssueCode = "empty" | "too-short" | "too-long" | "overlap" | "reading-speed"
export type CueIssue = { code: IssueCode; message: string }

export const QUALITY_LIMITS = { minDuration: 0.7, maxDuration: 7, maxCps: 12 } as const

const lane = (cue: Cue) => (cue.kind === "dialogue" ? "dialogue" : "sound")

/** Characters per second, ignoring whitespace and punctuation. */
export function readingSpeed(cue: Cue) {
  const chars = cue.text.replace(/[\s.,!?…~'"“”‘’()\[\]-]/g, "").length
  const duration = Math.max(0.001, cue.end - cue.start)
  return chars / duration
}

/** Issues per cue id. Cues must be sorted by start time. */
export function analyzeCues(cues: Cue[]): Map<string, CueIssue[]> {
  const result = new Map<string, CueIssue[]>()
  const lastEnd: Record<"dialogue" | "sound", Cue | null> = { dialogue: null, sound: null }
  for (const cue of cues) {
    const issues: CueIssue[] = []
    const duration = cue.end - cue.start
    if (!cue.text.trim()) issues.push({ code: "empty", message: "내용이 비어 있어요." })
    if (duration < QUALITY_LIMITS.minDuration) issues.push({ code: "too-short", message: `표시 시간이 ${duration.toFixed(1)}초로 너무 짧아요 (권장 ${QUALITY_LIMITS.minDuration}초 이상).` })
    if (duration > QUALITY_LIMITS.maxDuration) issues.push({ code: "too-long", message: `한 번에 ${duration.toFixed(1)}초 동안 표시돼요. 나누는 것을 권장해요.` })
    const cps = readingSpeed(cue)
    if (cue.text.trim() && cps > QUALITY_LIMITS.maxCps) issues.push({ code: "reading-speed", message: `읽기 속도가 초당 ${cps.toFixed(1)}자로 빨라요 (권장 ${QUALITY_LIMITS.maxCps}자 이하).` })
    const previous = lastEnd[lane(cue)]
    if (previous && previous.end > cue.start + 0.001) {
      const message = "같은 줄의 이전 자막과 시간이 겹쳐요."
      issues.push({ code: "overlap", message })
      const prevIssues = result.get(previous.id) ?? []
      if (!prevIssues.some(i => i.code === "overlap")) result.set(previous.id, [...prevIssues, { code: "overlap", message: "다음 자막과 시간이 겹쳐요." }])
    }
    if (!previous || cue.end > previous.end) lastEnd[lane(cue)] = cue
    if (issues.length) result.set(cue.id, [...(result.get(cue.id) ?? []), ...issues])
  }
  return result
}

/** Parses "1:02.5", "00:01:02,500", "62.5" into seconds. Returns null when invalid. */
export function parseTimeInput(input: string): number | null {
  const value = input.trim().replace(",", ".")
  if (!value) return null
  if (/^\d+(\.\d+)?$/.test(value)) return Number(value)
  const match = /^(?:(\d{1,2}):)?(\d{1,2}):(\d{1,2}(?:\.\d{1,3})?)$/.exec(value)
  if (!match) return null
  const h = Number(match[1] ?? 0), m = Number(match[2]), s = Number(match[3])
  if (m >= 60 || s >= 60) return null
  return Math.round((h * 3600 + m * 60 + s) * 1000) / 1000
}

/** "01:02.500" (or "1:01:02.500") for editable time fields. */
export function formatTimeInput(seconds: number) {
  const total = Math.max(0, Math.round(seconds * 1000))
  const ms = total % 1000, s = Math.floor(total / 1000) % 60, m = Math.floor(total / 60000) % 60, h = Math.floor(total / 3600000)
  const core = `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}.${String(ms).padStart(3, "0")}`
  return h ? `${h}:${core}` : core
}
