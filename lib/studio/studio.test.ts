import { describe, expect, it } from "vitest"
import type { Cue } from "@/lib/captions/types"
import { applyEdit, createHistory, findFreeSlot, pushHistory, redo, splitTextNear, undo, type EditResult } from "./editor"
import { analyzeCues, formatTimeInput, parseTimeInput, readingSpeed } from "./quality"

const base: Cue[] = [
  { id: "a", start: 1, end: 4, kind: "dialogue", speaker: "지훈", text: "오늘 무슨 일이 있었어? 말해 줘." },
  { id: "b", start: 4.5, end: 6, kind: "dialogue", speaker: "지훈", text: "기다릴게." },
  { id: "c", start: 6.5, end: 8, kind: "effect", text: "문이 닫히는 소리" },
  { id: "d", start: 8.5, end: 10, kind: "dialogue", speaker: "민지", text: "아무것도 아니야." },
]
const ok = (result: EditResult) => {
  if (!result.ok) throw new Error(result.error)
  return result
}

describe("applyEdit", () => {
  it("updates text and re-sorts on timing changes without mutating input", () => {
    const snapshot = structuredClone(base)
    const result = ok(applyEdit(base, { type: "update", id: "d", patch: { start: 0.2, end: 0.9 } }))
    expect(result.cues[0].id).toBe("d")
    expect(base).toEqual(snapshot)
  })

  it("enforces a minimum duration and non-negative start", () => {
    const result = ok(applyEdit(base, { type: "update", id: "a", patch: { start: -3, end: -2 } }))
    const cue = result.cues.find(c => c.id === "a")!
    expect(cue.start).toBe(0)
    expect(cue.end).toBeCloseTo(0.2)
  })

  it("drops the speaker when a cue becomes an effect", () => {
    const cue = ok(applyEdit(base, { type: "update", id: "a", patch: { kind: "effect" } })).cues.find(c => c.id === "a")!
    expect(cue.speaker).toBeUndefined()
  })

  it("splits at the playhead and at whitespace near the ratio", () => {
    const result = ok(applyEdit(base, { type: "split", id: "a", at: 2.5 }))
    const parts = result.cues.filter(c => c.speaker === "지훈" && c.start < 4.5)
    expect(parts.map(p => [p.start, p.end])).toEqual([[1, 2.5], [2.5, 4]])
    expect(parts.map(p => p.text)).toEqual(["오늘 무슨 일이 있었어?", "말해 줘."])
    expect(result.select).toBe(parts[1].id)
  })

  it("splits at an explicit caret position", () => {
    const result = ok(applyEdit(base, { type: "split", id: "a", at: 2, textIndex: 2 }))
    expect(result.cues.filter(c => c.start < 4.5).map(c => c.text)).toEqual(["오늘", "무슨 일이 있었어? 말해 줘."])
  })

  it("refuses to split outside the cue", () => {
    const result = applyEdit(base, { type: "split", id: "a", at: 4.9 })
    expect(result.ok).toBe(false)
  })

  it("merges with the next cue only when kind and speaker match", () => {
    const merged = ok(applyEdit(base, { type: "merge", id: "a" }))
    expect(merged.cues).toHaveLength(3)
    expect(merged.cues[0]).toMatchObject({ start: 1, end: 6, text: "오늘 무슨 일이 있었어? 말해 줘.\n기다릴게." })
    expect(applyEdit(base, { type: "merge", id: "b" }).ok).toBe(false)
    expect(applyEdit(base, { type: "merge", id: "d" }).ok).toBe(false)
  })

  it("deletes and selects the neighbour", () => {
    const result = ok(applyEdit(base, { type: "delete", ids: ["b"] }))
    expect(result.cues.map(c => c.id)).toEqual(["a", "c", "d"])
    expect(result.select).toBe("c")
  })

  it("shifts cues but never before zero", () => {
    const result = ok(applyEdit(base, { type: "shift", ids: ["a", "b"], delta: -5 }))
    expect(result.cues.find(c => c.id === "a")!.start).toBe(0)
    expect(result.cues.find(c => c.id === "b")!.start).toBe(3.5)
  })

  it("renames a speaker everywhere", () => {
    const result = ok(applyEdit(base, { type: "renameSpeaker", from: "지훈", to: "준" }))
    expect(result.cues.filter(c => c.speaker === "준")).toHaveLength(2)
  })

  it("finds a free slot after existing cues in the same lane", () => {
    expect(findFreeSlot(base, 1, 2)).toEqual({ start: 6.05, end: 8.05 })
    expect(findFreeSlot(base, 6.5, 1, "sound")).toEqual({ start: 8.05, end: 9.05 })
  })

  it("splitTextNear handles text without spaces", () => {
    expect(splitTextNear("가나다라마바", 0.5)).toEqual(["가나다", "라마바"])
  })
})

describe("history", () => {
  it("undoes and redoes", () => {
    let h = createHistory(base)
    h = pushHistory(h, ok(applyEdit(h.present, { type: "delete", ids: ["a"] })).cues)
    h = pushHistory(h, ok(applyEdit(h.present, { type: "delete", ids: ["b"] })).cues)
    expect(h.present).toHaveLength(2)
    h = undo(h)
    expect(h.present).toHaveLength(3)
    h = undo(h)
    expect(h.present).toHaveLength(4)
    h = redo(h)
    expect(h.present).toHaveLength(3)
  })

  it("coalesces typing in the same cue into one step", () => {
    let h = createHistory(base)
    for (const [i, text] of ["안", "안녕", "안녕하"].entries()) {
      h = pushHistory(h, ok(applyEdit(h.present, { type: "update", id: "a", patch: { text } })).cues, "text:a", 1000 + i * 300)
    }
    expect(h.past).toHaveLength(1)
    h = pushHistory(h, ok(applyEdit(h.present, { type: "update", id: "a", patch: { text: "x" } })).cues, "text:a", 5000)
    expect(h.past).toHaveLength(2)
    expect(undo(undo(h)).present.find(c => c.id === "a")!.text).toBe(base[0].text)
  })

  it("a new edit clears the redo stack", () => {
    let h = pushHistory(createHistory(base), [])
    h = undo(h)
    expect(h.future).toHaveLength(1)
    h = pushHistory(h, base.slice(0, 1))
    expect(h.future).toHaveLength(0)
  })
})

describe("quality", () => {
  it("flags empty, short, long, fast and overlapping cues per lane", () => {
    const cues: Cue[] = [
      { id: "1", start: 0, end: 0.5, kind: "dialogue", text: "짧" },
      { id: "2", start: 0.4, end: 9, kind: "dialogue", text: "" },
      { id: "3", start: 1, end: 2, kind: "effect", text: "겹쳐도 다른 줄이라 괜찮은 효과음" },
      { id: "4", start: 9.5, end: 10.5, kind: "dialogue", text: "이 문장은 일 초 안에 읽기에는 너무 길어요 정말로" },
    ]
    const issues = analyzeCues(cues)
    const codes = (id: string) => (issues.get(id) ?? []).map(i => i.code).sort()
    expect(codes("1")).toEqual(["overlap", "too-short"])
    expect(codes("2")).toEqual(["empty", "overlap", "too-long"])
    expect(codes("3")).toEqual(["reading-speed"])
    expect(codes("4")).toEqual(["reading-speed"])
    expect(readingSpeed(cues[3])).toBeGreaterThan(12)
  })

  it("parses and formats editable time values", () => {
    expect(parseTimeInput("1:02.5")).toBe(62.5)
    expect(parseTimeInput("00:01:02,500")).toBe(62.5)
    expect(parseTimeInput("62.25")).toBe(62.25)
    expect(parseTimeInput("1:75")).toBeNull()
    expect(parseTimeInput("abc")).toBeNull()
    expect(formatTimeInput(62.5)).toBe("01:02.500")
    expect(formatTimeInput(3725.04)).toBe("1:02:05.040")
  })
})
