import { describe, expect, it } from "vitest"
import { parseSubtitles, toSrt, toVtt } from "./format"
import type { Cue } from "./types"

// STEP 08: one cue's text or speaker name must never add cues to, or break, an exported file.
const hostile: Cue[] = [
  { id: "a", start: 0, end: 1, kind: "dialogue", speaker: "A>\n\n00:00:05.000 --> 00:00:09.000\nX", text: "hi" },
  { id: "b", start: 1, end: 2, kind: "dialogue", text: "line one\n\n\n00:00:05.000 --> 00:00:09.000\nINJECTED" },
  { id: "c", start: 2, end: 3, kind: "dialogue", speaker: "<script>", text: "</v><c.x>a & b --> c" },
  { id: "d", start: 3, end: 4, kind: "effect", text: "문 \r\n\r\n 닫힘" },
]

describe("export safety", () => {
  it.each([
    ["vtt", toVtt],
    ["srt", toSrt],
  ] as const)("%s export keeps exactly one cue per cue", (format, write) => {
    const file = write(hostile)
    const { cues, warnings } = parseSubtitles(file, format)
    expect(warnings).toEqual([])
    expect(cues.map(c => c.start)).toEqual([0, 1, 2, 3])
    expect(cues.some(c => c.text.includes("INJECTED") && c.start === 5)).toBe(false)
    expect(file).not.toMatch(/\n\n00:00:05/)
  })

  it("keeps speaker names and text intact through WebVTT", () => {
    const [a, b, c] = parseSubtitles(toVtt(hostile), "vtt").cues
    expect(a.speaker).toBe("A> 00:00:05.000 --> 00:00:09.000 X")
    expect(b.text).toBe("line one\n00:00:05.000 --> 00:00:09.000\nINJECTED")
    expect(c).toMatchObject({ speaker: "<script>", text: "</v><c.x>a & b --> c" })
  })

  it("imports huge and malformed files quickly", () => {
    const many = Array.from({ length: 30_000 }, (_, i) => `${i + 1}\n00:00:${String(i % 60).padStart(2, "0")},000 --> 00:00:${String(i % 60).padStart(2, "0")},500\n자막 ${i}`).join("\n\n")
    const t0 = performance.now()
    expect(parseSubtitles(many, "srt").cues).toHaveLength(30_000)
    const longLine = `1\n00:00:00,000 --> 00:00:01,000\n${"<b ".repeat(30_000)}\n\n2\n99:99:99,999 --> 00:00:01,000\nbad\n\n3\nnot a time\nx`
    const r = parseSubtitles(longLine, "srt")
    expect(r.cues).toHaveLength(1)
    expect(r.warnings.join(" ")).toContain("2개")
    expect(performance.now() - t0).toBeLessThan(5_000)
  })
})
