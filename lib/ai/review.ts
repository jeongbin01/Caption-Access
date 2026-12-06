/**
 * AI caption review — pure helpers (no React, no network).
 *
 * A proposal is a fused CC caption from the server (backend app/ai/fusion.py). The user can edit it
 * locally (text, time, kind, speaker names) before applying. Applying turns it into a normal studio
 * `Cue` whose id is the proposal id ("ai-…"), so:
 * - "applied" simply means "a cue with this id is in the project" — it stays true after reload and
 *   becomes false again after an undo;
 * - applying the same proposal twice can never create a second cue.
 * Model scores are shown as model output, never as accuracy.
 */
import type { AiCaption, AiJobStage } from "@/lib/api/ai"
import type { Cue, CueKind } from "@/lib/captions/types"

export const STAGE_LABEL: Record<AiJobStage, string> = {
  preparing: "분석 요청 준비",
  extracting: "오디오 추출 중",
  transcription: "음성 인식 중",
  diarization: "화자 분리 중",
  "sound-description": "효과음 분석 중",
  "music-description": "음악 분석 중",
  captions: "CC 자막 통합·품질 검증 중",
  saving: "결과 저장 중",
}

export const REVIEW_REASON_LABEL: Record<string, string> = {
  low_score: "음성 인식 점수 낮음",
  speaker_uncertain: "화자 불확실",
  overlapping_speech: "동시 발화",
  uncertain_sound: "불확실한 효과음",
  uncertain_music: "불확실한 음악",
}

export const FAILED_STAGE_LABEL: Record<string, string> = {
  transcription: "음성 인식",
  diarization: "화자 분리",
  "sound-description": "효과음 인식",
  "music-description": "음악 인식",
  captions: "CC 자막 통합",
}

/** What the user changed on a proposal before applying it. */
export type ProposalEdit = Partial<Pick<Cue, "text" | "start" | "end" | "kind">> & { speaker?: string | null }
export type ReviewEdits = Record<string, ProposalEdit>
/** Speaker display name from the AI ("화자 1") -> name chosen by the user. */
export type SpeakerNames = Record<string, string>

export type Proposal = {
  id: string
  caption: AiCaption
  cue: Cue
  edited: boolean
  /** Issues that block applying as is (checked again after local edits). */
  blocking: string[]
  status: CompareStatus
  /** Existing cue this proposal duplicates or collides with. */
  related?: Cue
}

export type CompareStatus = "applied" | "applied-edited" | "duplicate" | "conflict" | "new"

export const COMPARE_LABEL: Record<CompareStatus, string> = {
  applied: "적용됨",
  "applied-edited": "적용 후 수정됨",
  duplicate: "기존 자막과 중복",
  conflict: "기존 대사와 시간 겹침",
  new: "새 자막",
}

const round = (t: number) => Math.round(t * 1000) / 1000
const norm = (text: string) => text.replace(/[\s.,!?…~'"“”‘’()[\]-]/g, "").toLowerCase()
const overlap = (a: Pick<Cue, "start" | "end">, b: Pick<Cue, "start" | "end">) => Math.min(a.end, b.end) - Math.max(a.start, b.start)
const sameCue = (a: Cue, b: Cue) => a.kind === b.kind && a.start === b.start && a.end === b.end && a.text === b.text && (a.speaker ?? "") === (b.speaker ?? "")

/** The studio cue a proposal becomes, with local edits and speaker names applied. */
export function toCue(caption: AiCaption, edit: ProposalEdit | undefined, names: SpeakerNames): Cue {
  const kind: CueKind = edit?.kind ?? caption.kind
  const baseSpeaker = edit?.speaker !== undefined ? edit.speaker : caption.speaker
  const speaker = kind === "dialogue" && baseSpeaker ? (names[baseSpeaker]?.trim() || baseSpeaker).slice(0, 20) : undefined
  return {
    id: caption.id,
    start: round(edit?.start ?? caption.start),
    end: round(edit?.end ?? caption.end),
    kind,
    text: edit?.text ?? caption.text,
    ...(speaker ? { speaker } : {}),
  }
}

/** Problems that make a proposal unusable as it is now (server errors are re-checked after edits). */
export function blockingIssues(cue: Cue, duration: number | null): string[] {
  const out: string[] = []
  if (!cue.text.trim()) out.push("내용이 비어 있어요.")
  if (!(cue.end > cue.start) || cue.start < 0) out.push("시작·종료 시간이 올바르지 않아요.")
  else if (duration && cue.end > duration + 0.001) out.push("미디어 길이를 넘어요.")
  return out
}

/** Compares one proposal with the project's cues. `byId` maps existing cue ids. */
export function compare(cue: Cue, existing: Cue[], byId: Map<string, Cue>): { status: CompareStatus; related?: Cue } {
  const current = byId.get(cue.id)
  if (current) return { status: sameCue(current, cue) ? "applied" : "applied-edited", related: current }
  let conflict: Cue | undefined
  for (const other of existing) {
    if (other.start >= cue.end) break // sorted by start
    const shared = overlap(other, cue)
    if (shared <= 0) continue
    const shorter = Math.min(other.end - other.start, cue.end - cue.start)
    if (other.kind === cue.kind && norm(other.text) === norm(cue.text) && shared >= shorter * 0.5) return { status: "duplicate", related: other }
    if (other.kind === "dialogue" && cue.kind === "dialogue" && !conflict) conflict = other
  }
  return conflict ? { status: "conflict", related: conflict } : { status: "new" }
}

export function buildProposals(captions: AiCaption[], existing: Cue[], edits: ReviewEdits, names: SpeakerNames, duration: number | null): Proposal[] {
  const sorted = [...existing].sort((a, b) => a.start - b.start)
  const byId = new Map(existing.map(c => [c.id, c]))
  return captions.map(caption => {
    const edit = edits[caption.id]
    const cue = toCue(caption, edit, names)
    return { id: caption.id, caption, cue, edited: Boolean(edit && Object.keys(edit).length), blocking: blockingIssues(cue, duration), ...compare(cue, sorted, byId) }
  })
}

export type ReviewFilter =
  | { type: "all" } | { type: "kind"; kind: CueKind } | { type: "speaker"; speaker: string } | { type: "review" }
  | { type: "warnings" } | { type: "applied" } | { type: "unapplied" } | { type: "discarded" }

export const isApplied = (p: Proposal) => p.status === "applied" || p.status === "applied-edited"
const hasWarning = (p: Proposal) => p.blocking.length > 0 || p.caption.issues.some(i => i.severity === "warning" || i.severity === "error")

/** Discarded proposals only show under the "discarded" filter. */
export function filterProposals(list: Proposal[], filter: ReviewFilter, discarded: Set<string>): Proposal[] {
  return list.filter(p => {
    if (filter.type === "discarded") return discarded.has(p.id)
    if (discarded.has(p.id)) return false
    switch (filter.type) {
      case "all": return true
      case "kind": return p.cue.kind === filter.kind
      case "speaker": return p.caption.speaker === filter.speaker
      case "review": return p.caption.review_status === "needs_review"
      case "warnings": return hasWarning(p)
      case "applied": return isApplied(p)
      case "unapplied": return !isApplied(p)
    }
  })
}

export type ApplyMode = "merge" | "replace"
export type ApplyPlan = {
  cues: Cue[]
  /** Proposal ids that end up in the project. */
  applied: string[]
  skipped: { duplicate: number; blocked: number; already: number }
  /** Existing cues removed (replace mode only). */
  removed: number
}

/**
 * The project's cues after applying `chosen` proposals.
 * - merge: existing cues stay; duplicates of existing cues and already-applied proposals are skipped.
 * - replace: the project's cues become exactly the chosen proposals (the caller confirms first).
 * Proposals with blocking issues are never applied.
 */
export function planApply(existing: Cue[], chosen: Proposal[], mode: ApplyMode): ApplyPlan {
  const skipped = { duplicate: 0, blocked: 0, already: 0 }
  const usable = chosen.filter(p => {
    if (p.blocking.length) { skipped.blocked++; return false }
    return true
  })
  if (mode === "replace") {
    return { cues: usable.map(p => p.cue), applied: usable.map(p => p.id), skipped, removed: existing.filter(c => !usable.some(p => p.id === c.id)).length }
  }
  const ids = new Set(existing.map(c => c.id))
  const added: Proposal[] = []
  for (const p of usable) {
    if (ids.has(p.id)) { skipped.already++; continue }
    if (p.status === "duplicate") { skipped.duplicate++; continue }
    added.push(p)
    ids.add(p.id)
  }
  return { cues: [...existing, ...added.map(p => p.cue)], applied: added.map(p => p.id), skipped, removed: 0 }
}

/** Speakers as the AI labeled them, in order of first appearance, with their raw labels. */
export function aiSpeakers(captions: AiCaption[]): { name: string; label: string | null; count: number }[] {
  const out = new Map<string, { name: string; label: string | null; count: number }>()
  for (const c of captions) {
    if (c.kind !== "dialogue" || !c.speaker) continue
    const entry = out.get(c.speaker) ?? { name: c.speaker, label: c.speaker_label ?? null, count: 0 }
    entry.count++
    out.set(c.speaker, entry)
  }
  return [...out.values()]
}

/** "모델 점수 0.82 (단어 확률)" — always labeled as a model score. */
export function scoreLabel(caption: Pick<AiCaption, "confidence" | "score_type">) {
  if (caption.confidence === null || caption.confidence === undefined) return null
  const kind = caption.score_type === "word_probability" ? "단어 확률 평균" : "분류 점수"
  return `모델 점수 ${caption.confidence.toFixed(2)} (${kind})`
}
