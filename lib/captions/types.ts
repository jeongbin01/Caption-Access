/**
 * Closed-caption data model.
 * A cue is one caption unit. `kind` separates dialogue from non-speech information
 * (sound effects, music) so each can be styled — and never conveyed by color alone:
 * effects keep their [brackets], music keeps its ♪ marks, speakers keep their names.
 */
export type CueKind = "dialogue" | "effect" | "music"

export type Cue = {
  id: string
  /** Seconds */
  start: number
  /** Seconds */
  end: number
  kind: CueKind
  /** Speaker name for dialogue cues. */
  speaker?: string
  /** Caption text without the speaker label or effect brackets. May contain "\n". */
  text: string
}

export type CaptionTrack = {
  id: string
  /** BCP 47 language tag, e.g. "ko", "en" */
  language: string
  label: string
  cues: Cue[]
}

export const CUE_KIND_LABEL: Record<CueKind, string> = {
  dialogue: "대사",
  effect: "효과음·환경음",
  music: "음악",
}
