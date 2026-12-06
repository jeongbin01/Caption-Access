/**
 * What changed between the last saved cues and the editor's cues, so autosave sends only
 * the difference (a one-word edit in a 3,000-cue project sends one cue, not 3,000).
 */
import type { Cue } from "@/lib/captions/types"

export type CueSnapshot = Map<string, string>

const fingerprint = (cue: Cue) => JSON.stringify([cue.start, cue.end, cue.kind, cue.speaker || null, cue.text])

export const snapshotCues = (cues: Cue[]): CueSnapshot => new Map(cues.map(cue => [cue.id, fingerprint(cue)]))

export type CueDiff =
  | { kind: "none" }
  | { kind: "patch"; upsert: Cue[]; remove: string[] }
  /** Most cues changed (e.g. "replace all" import): one full write is smaller and simpler. */
  | { kind: "replace"; cues: Cue[] }

/** A full replace is chosen once the patch would carry more than half of the cues. */
export function diffCues(saved: CueSnapshot, current: Cue[], replaceRatio = 0.5): CueDiff {
  const upsert: Cue[] = []
  const seen = new Set<string>()
  for (const cue of current) {
    seen.add(cue.id)
    if (saved.get(cue.id) !== fingerprint(cue)) upsert.push(cue)
  }
  const remove: string[] = []
  for (const id of saved.keys()) if (!seen.has(id)) remove.push(id)

  if (!upsert.length && !remove.length) return { kind: "none" }
  const changes = upsert.length + remove.length
  if (current.length > 0 && changes > 50 && changes > Math.max(current.length, saved.size) * replaceRatio) return { kind: "replace", cues: current }
  return { kind: "patch", upsert, remove }
}
