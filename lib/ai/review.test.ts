import { describe, expect, it } from "vitest"
import type { AiCaption } from "@/lib/api/ai"
import { parseSubtitles, toSrt, toVtt } from "@/lib/captions/format"
import type { Cue } from "@/lib/captions/types"
import { aiSpeakers, buildProposals, filterProposals, planApply, scoreLabel, toCue } from "./review"

const cap = (id: string, start: number, end: number, kind: AiCaption["kind"], text: string, extra: Partial<AiCaption> = {}): AiCaption => ({
  id, start, end, kind, text, display_text: text, speaker: null, confidence: 0.8, score_type: kind === "dialogue" ? "word_probability" : "tagging_score",
  source: kind === "dialogue" ? "speech" : kind === "effect" ? "sound-event" : "music-detection", model: "m", review_status: "auto",
  review_reasons: [], issues: [], ...extra,
})

const captions: AiCaption[] = [
  cap("ai-1", 0, 2, "dialogue", "안녕하세요.", { speaker: "화자 1", speaker_label: "SPEAKER_01" }),
  cap("ai-2", 0, 2.5, "music", "음악 시작", { marker: "start", review_status: "needs_review", review_reasons: ["uncertain_music"] }),
  cap("ai-3", 2.5, 4, "dialogue", "반갑습니다.", { speaker: "화자 2", speaker_label: "SPEAKER_02" }),
  cap("ai-4", 3, 4, "effect", "박수 소리"),
  cap("ai-5", 5, 5, "dialogue", "", { issues: [{ code: "empty", severity: "error", message: "" }] }),
]

describe("AI review proposals", () => {
  it("turns proposals into studio cues with local edits and speaker names", () => {
    const cue = toCue(captions[0], { text: "안녕!" }, { "화자 1": "민지" })
    expect(cue).toEqual({ id: "ai-1", start: 0, end: 2, kind: "dialogue", text: "안녕!", speaker: "민지" })
    expect(toCue(captions[3], undefined, {})).toEqual({ id: "ai-4", start: 3, end: 4, kind: "effect", text: "박수 소리" })
  })

  it("compares with existing cues: applied, duplicate, conflict, new", () => {
    const existing: Cue[] = [
      { id: "ai-1", start: 0, end: 2, kind: "dialogue", text: "안녕하세요.", speaker: "화자 1" },
      { id: "m1", start: 2.6, end: 3.9, kind: "dialogue", text: "직접 쓴 대사" },
      { id: "m2", start: 3, end: 4, kind: "effect", text: "박수 소리" },
    ]
    const status = Object.fromEntries(buildProposals(captions, existing, {}, {}, 10).map(p => [p.id, p.status]))
    expect(status).toEqual({ "ai-1": "applied", "ai-2": "new", "ai-3": "conflict", "ai-4": "duplicate", "ai-5": "new" })
    const edited = buildProposals(captions, [{ ...existing[0], text: "고친 대사" }], {}, {}, 10)
    expect(edited[0].status).toBe("applied-edited")
  })

  it("blocks empty or invalid proposals until they are fixed", () => {
    const [p] = buildProposals([captions[4]], [], {}, {}, 10)
    expect(p.blocking.length).toBe(2)
    const [fixed] = buildProposals([captions[4]], [], { "ai-5": { text: "네", end: 6 } }, {}, 10)
    expect(fixed.blocking).toEqual([])
    const [late] = buildProposals([captions[0]], [], { "ai-1": { end: 12 } }, {}, 10)
    expect(late.blocking).toEqual(["미디어 길이를 넘어요."])
  })

  it("filters by kind, speaker, review, applied and discarded", () => {
    const list = buildProposals(captions, [{ id: "ai-4", start: 3, end: 4, kind: "effect", text: "박수 소리" }], {}, {}, 10)
    const ids = (f: Parameters<typeof filterProposals>[1], discarded = new Set<string>()) => filterProposals(list, f, discarded).map(p => p.id)
    expect(ids({ type: "kind", kind: "dialogue" })).toEqual(["ai-1", "ai-3", "ai-5"])
    expect(ids({ type: "speaker", speaker: "화자 2" })).toEqual(["ai-3"])
    expect(ids({ type: "review" })).toEqual(["ai-2"])
    expect(ids({ type: "applied" })).toEqual(["ai-4"])
    expect(ids({ type: "unapplied" })).toEqual(["ai-1", "ai-2", "ai-3", "ai-5"])
    expect(ids({ type: "warnings" })).toEqual(["ai-5"])
    expect(ids({ type: "all" }, new Set(["ai-2"]))).not.toContain("ai-2")
    expect(ids({ type: "discarded" }, new Set(["ai-2"]))).toEqual(["ai-2"])
  })
})

describe("planApply", () => {
  const manual: Cue = { id: "m1", start: 10, end: 12, kind: "dialogue", text: "직접 쓴 대사" }

  it("merge keeps manual cues, skips duplicates, blocked and already applied proposals", () => {
    const existing: Cue[] = [manual, { id: "m2", start: 3, end: 4, kind: "effect", text: "박수 소리" }]
    const list = buildProposals(captions, existing, {}, {}, 20)
    const plan = planApply(existing, list, "merge")
    expect(plan.applied).toEqual(["ai-1", "ai-2", "ai-3"])
    expect(plan.skipped).toEqual({ duplicate: 1, blocked: 1, already: 0 })
    expect(plan.cues.map(c => c.id)).toEqual(["m1", "m2", "ai-1", "ai-2", "ai-3"])
    // Applying again adds nothing.
    const again = planApply(plan.cues, buildProposals(captions, plan.cues, {}, {}, 20), "merge")
    expect(again.applied).toEqual([])
    expect(again.cues).toHaveLength(plan.cues.length)
  })

  it("replace swaps the project cues for the chosen proposals only", () => {
    const list = buildProposals(captions.slice(0, 4), [manual], {}, {}, 20)
    const plan = planApply([manual], list, "replace")
    expect(plan.cues.map(c => c.id)).toEqual(["ai-1", "ai-2", "ai-3", "ai-4"])
    expect(plan.removed).toBe(1)
  })
})

describe("labels", () => {
  it("lists AI speakers with their raw labels and labels scores as model output", () => {
    expect(aiSpeakers(captions)).toEqual([{ name: "화자 1", label: "SPEAKER_01", count: 1 }, { name: "화자 2", label: "SPEAKER_02", count: 1 }])
    expect(scoreLabel(captions[0])).toBe("모델 점수 0.80 (단어 확률 평균)")
    expect(scoreLabel({ confidence: null })).toBeNull()
  })
})

describe("applied AI captions survive SRT/WebVTT export and re-import", () => {
  const cues = buildProposals(captions.slice(0, 4), [], {}, { "화자 2": "Speaker B" }, 10).map(p => p.cue)
  for (const [format, serialize] of [["srt", toSrt], ["vtt", toVtt]] as const) {
    it(format, () => {
      const out = serialize(cues)
      if (format === "srt") expect(out).toContain("[화자 1] 안녕하세요.\n")
      expect(out).toContain("[박수 소리]")
      expect(out).toContain("♪ 음악 시작 ♪")
      const back = parseSubtitles(out, format)
      expect(back.warnings).toEqual([])
      expect(back.cues.map(c => [c.start, c.end, c.kind, c.speaker ?? null, c.text])).toEqual(cues.map(c => [c.start, c.end, c.kind, c.speaker ?? null, c.text]))
    })
  }
})
