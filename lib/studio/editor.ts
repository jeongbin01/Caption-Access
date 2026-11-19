/**
 * Caption document editing — pure functions + undo/redo history.
 * Every edit returns a new sorted cue array; nothing is mutated in place.
 */
import type { Cue, CueKind } from "@/lib/captions/types"

export const MIN_CUE_DURATION = 0.2

export type EditAction =
  | { type: "update"; id: string; patch: Partial<Omit<Cue, "id">> }
  | { type: "insert"; cue: Cue }
  | { type: "delete"; ids: string[] }
  | { type: "split"; id: string; at: number; textIndex?: number }
  | { type: "merge"; id: string }
  | { type: "shift"; ids: string[]; delta: number }
  | { type: "replaceAll"; cues: Cue[] }
  | { type: "renameSpeaker"; from: string; to: string }

export type EditResult = { ok: true; cues: Cue[]; select?: string | null } | { ok: false; error: string }

let counter = 0
export const newCueId = () => `c${Date.now().toString(36)}${(counter++).toString(36)}${Math.random().toString(36).slice(2, 6)}`

const round = (t: number) => Math.round(t * 1000) / 1000
export const sortCues = (cues: Cue[]) => [...cues].sort((a, b) => a.start - b.start || a.end - b.end)

function normalizeTiming(cue: Cue): Cue {
  const start = round(Math.max(0, cue.start))
  const end = round(Math.max(start + MIN_CUE_DURATION, cue.end))
  return { ...cue, start, end }
}

/**
 * Splits text near `ratio` (0–1). Sentence ends (. ? ! …) are preferred over
 * plain spaces when they are reasonably close, matching subtitle conventions.
 */
export function splitTextNear(text: string, ratio: number): [string, string] {
  const target = Math.round(text.length * Math.min(1, Math.max(0, ratio)))
  const sentenceBonus = text.length * 0.3
  let best = -1
  let bestScore = Infinity
  for (let i = 1; i < text.length; i++) {
    const sentenceEnd = /[.!?…。]/.test(text[i - 1]) && /[\s\n]/.test(text[i])
    const boundary = sentenceEnd || /[\s\n]/.test(text[i]) || /[,、]/.test(text[i - 1])
    if (!boundary) continue
    const score = Math.abs(i - target) - (sentenceEnd ? sentenceBonus : 0)
    if (score < bestScore) { bestScore = score; best = i }
  }
  const index = best === -1 ? target : best
  return [text.slice(0, index).trim(), text.slice(index).trim()]
}

export function applyEdit(cues: Cue[], action: EditAction): EditResult {
  switch (action.type) {
    case "update": {
      const index = cues.findIndex(c => c.id === action.id)
      if (index === -1) return { ok: false, error: "편집할 자막을 찾을 수 없어요." }
      const next = { ...cues[index], ...action.patch }
      if (next.kind !== "dialogue") delete next.speaker
      if (next.speaker !== undefined && !next.speaker.trim()) delete next.speaker
      const updated = [...cues]
      updated[index] = normalizeTiming(next)
      return { ok: true, cues: sortCues(updated), select: action.id }
    }
    case "insert":
      return { ok: true, cues: sortCues([...cues, normalizeTiming(action.cue)]), select: action.cue.id }
    case "delete": {
      const ids = new Set(action.ids)
      const remaining = cues.filter(c => !ids.has(c.id))
      if (remaining.length === cues.length) return { ok: false, error: "삭제할 자막이 없어요." }
      // Select the cue that took the first deleted cue's place.
      const firstIndex = cues.findIndex(c => ids.has(c.id))
      return { ok: true, cues: remaining, select: remaining[Math.min(firstIndex, remaining.length - 1)]?.id ?? null }
    }
    case "split": {
      const cue = cues.find(c => c.id === action.id)
      if (!cue) return { ok: false, error: "나눌 자막을 찾을 수 없어요." }
      const at = round(action.at)
      if (at < cue.start + MIN_CUE_DURATION || at > cue.end - MIN_CUE_DURATION) {
        return { ok: false, error: "재생 위치가 자막 구간 안쪽에 있어야 나눌 수 있어요. 구간 양 끝에서 0.2초 이상 떨어진 곳으로 이동해 주세요." }
      }
      const [first, second] =
        action.textIndex !== undefined && action.textIndex > 0 && action.textIndex < cue.text.length
          ? [cue.text.slice(0, action.textIndex).trim(), cue.text.slice(action.textIndex).trim()]
          : splitTextNear(cue.text, (at - cue.start) / (cue.end - cue.start))
      const secondCue: Cue = { ...cue, id: newCueId(), start: at, end: cue.end, text: second }
      return { ok: true, cues: sortCues([...cues.filter(c => c.id !== cue.id), { ...cue, end: at, text: first }, secondCue]), select: secondCue.id }
    }
    case "merge": {
      const index = cues.findIndex(c => c.id === action.id)
      const a = cues[index], b = cues[index + 1]
      if (!a || !b) return { ok: false, error: "다음 자막이 없어서 합칠 수 없어요." }
      if (a.kind !== b.kind) return { ok: false, error: "종류가 다른 자막(대사·효과음·음악)은 합칠 수 없어요." }
      if ((a.speaker ?? "") !== (b.speaker ?? "")) return { ok: false, error: "화자가 다른 대사는 합칠 수 없어요. 먼저 화자를 맞춰 주세요." }
      const merged: Cue = { ...a, start: Math.min(a.start, b.start), end: Math.max(a.end, b.end), text: [a.text, b.text].filter(Boolean).join(a.kind === "dialogue" ? "\n" : ", ") }
      return { ok: true, cues: sortCues([...cues.filter(c => c.id !== a.id && c.id !== b.id), merged]), select: merged.id }
    }
    case "shift": {
      const ids = new Set(action.ids)
      const moving = cues.filter(c => ids.has(c.id))
      if (!moving.length) return { ok: false, error: "이동할 자막이 없어요." }
      const minStart = Math.min(...moving.map(c => c.start))
      const delta = Math.max(action.delta, -minStart)
      return { ok: true, cues: sortCues(cues.map(c => (ids.has(c.id) ? { ...c, start: round(c.start + delta), end: round(c.end + delta) } : c))), select: action.ids[0] }
    }
    case "replaceAll":
      return { ok: true, cues: sortCues(action.cues.map(normalizeTiming)), select: action.cues[0]?.id ?? null }
    case "renameSpeaker": {
      const to = action.to.trim()
      if (!to) return { ok: false, error: "새 화자 이름을 입력해 주세요." }
      if (to.length > 20) return { ok: false, error: "화자 이름은 20자 이하로 입력해 주세요." }
      return { ok: true, cues: cues.map(c => (c.speaker === action.from ? { ...c, speaker: to } : c)) }
    }
  }
}

export function createCue(kind: CueKind, start: number, end: number, options: { speaker?: string; text?: string } = {}): Cue {
  const defaults: Record<CueKind, string> = { dialogue: "", effect: "효과음 설명", music: "음악 설명" }
  return { id: newCueId(), kind, start, end, text: options.text ?? defaults[kind], ...(kind === "dialogue" && options.speaker ? { speaker: options.speaker } : {}) }
}

/** Finds a free slot after `after` seconds for a new cue in the same lane. */
export function findFreeSlot(cues: Cue[], after: number, duration = 2, lane: "dialogue" | "sound" = "dialogue") {
  const sameLane = cues.filter(c => (lane === "dialogue" ? c.kind === "dialogue" : c.kind !== "dialogue"))
  let start = round(after)
  for (const cue of sortCues(sameLane)) {
    if (cue.end <= start) continue
    if (cue.start >= start + duration) break
    start = round(cue.end + 0.05)
  }
  return { start, end: round(start + duration) }
}

export const speakersIn = (cues: Cue[]) => [...new Set(cues.map(c => c.speaker).filter((s): s is string => Boolean(s)))]

/* ---------- History ---------- */

export type History = { past: Cue[][]; present: Cue[]; future: Cue[][]; coalesceKey: string | null; coalesceAt: number }

export const HISTORY_LIMIT = 200
const COALESCE_MS = 1200

export const createHistory = (cues: Cue[]): History => ({ past: [], present: sortCues(cues), future: [], coalesceKey: null, coalesceAt: 0 })

/**
 * Pushes a new state. Consecutive edits with the same `coalesceKey` within 1.2s
 * (e.g. typing in one cue) collapse into a single undo step.
 */
export function pushHistory(history: History, cues: Cue[], coalesceKey: string | null = null, now = Date.now()): History {
  const coalesce = coalesceKey !== null && coalesceKey === history.coalesceKey && now - history.coalesceAt < COALESCE_MS
  return {
    past: coalesce ? history.past : [...history.past, history.present].slice(-HISTORY_LIMIT),
    present: cues,
    future: [],
    coalesceKey,
    coalesceAt: now,
  }
}

export function undo(history: History): History {
  if (!history.past.length) return history
  return { past: history.past.slice(0, -1), present: history.past[history.past.length - 1], future: [history.present, ...history.future], coalesceKey: null, coalesceAt: 0 }
}

export function redo(history: History): History {
  if (!history.future.length) return history
  return { past: [...history.past, history.present], present: history.future[0], future: history.future.slice(1), coalesceKey: null, coalesceAt: 0 }
}
