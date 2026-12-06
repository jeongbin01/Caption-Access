/**
 * Real faster-whisper (small, int8) output recorded in the STEP 01 end-to-end run (2026-12-02),
 * pushed through the studio's SRT/WebVTT export and back through the importer.
 */
import { describe, expect, it } from "vitest"
import { parseSubtitles, toSrt, toVtt } from "./format"
import type { Cue } from "./types"

const recorded: Array<[number, number, string]> = [
  [0.0, 0.78, "안녕하세요."],
  [1.82, 3.12, "캡션 악세스입니다."],
  [4.12, 8.76, "누구나 영상 콘텐츠를 즐길 수 있도록 자막을 쉽게 만들어드립니다."],
  [9.7, 12.84, "오늘은 인공지능 자막 기능을 시험해 보겠습니다."],
  [13.89, 18.65, "음성 인식이 끝나면 편집기에서 자막을 검토하고 수정할 수 있습니다."],
  [19.67, 19.95, "감사합니다."],
  [20.0, 22.24, "Hello, and welcome to Caption Access."],
  [23.33, 27.57, "We make captions easy to create, so everyone can enjoy video content."],
  [28.62, 31.1, "Today we are testing the speech recognition feature."],
  [32.11, 35.85, "When it finishes, you can review and edit every caption in the studio."],
  [36.75, 37.83, "Thank you for listening."],
]

const cues: Cue[] = recorded.map(([start, end, text], i) => ({ id: `ai-${i}`, start, end, kind: "dialogue", text }))

describe("AI speech cues survive SRT/WebVTT export and re-import", () => {
  for (const [format, serialize] of [["srt", toSrt], ["vtt", toVtt]] as const) {
    it(format, () => {
      const parsed = parseSubtitles(serialize(cues), format)
      expect(parsed.warnings).toEqual([])
      expect(parsed.cues.map(c => [c.start, c.end, c.kind, c.text])).toEqual(recorded.map(([s, e, t]) => [s, e, "dialogue", t]))
    })
  }

  it("keeps a speaker label through WebVTT voice tags and SRT brackets", () => {
    const withSpeaker: Cue[] = [{ ...cues[0], speaker: "화자 1" }]
    for (const out of [toVtt(withSpeaker), toSrt(withSpeaker)]) {
      const [cue] = parseSubtitles(out).cues
      expect(cue).toMatchObject({ speaker: "화자 1", text: "안녕하세요.", kind: "dialogue" })
    }
  })
})
