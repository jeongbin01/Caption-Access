import { describe, expect, it } from "vitest"
import { activeCuesAt, classifyText, cueToPlainText, formatClock, formatTimestamp, parseSubtitles, toSrt, toVtt } from "./format"
import { checkCaptionReadability, minimumBackgroundOpacity } from "./readability"
import { CAPTION_PRESETS, DEFAULT_CAPTION_STYLE, captionCssVariables, captionStyleSchema, hexWithAlpha, speakerColor } from "./style"
import type { Cue } from "./types"

const SRT = `1
00:00:01,000 --> 00:00:03,500
[지훈] 오늘 무슨 일이 있었어?

2
00:00:04,000 --> 00:00:05,200
민지: 아무것도 아니야.

3
00:00:05,500 --> 00:00:07,000
[문이 세게 닫히는 소리]

broken block without timing

4
00:00:08,000 --> 00:00:10,000
♪ 긴장감 있는 배경음악 ♪

5
00:00:12,000 --> 00:00:11,000
end before start
`

const VTT = `WEBVTT

NOTE comment block

intro
00:01.000 --> 00:02.500 align:center
<v 지훈>안녕<i>하세요</i></v>

00:00:03.000 --> 00:00:04.000
(사람들이 웃는 소리)
`

describe("parseSubtitles", () => {
  it("parses SRT, classifies cue kinds and reports skipped blocks", () => {
    const { cues, warnings, format } = parseSubtitles(SRT)
    expect(format).toBe("srt")
    expect(cues.map(c => [c.kind, c.speaker ?? null, c.text])).toEqual([
      ["dialogue", "지훈", "오늘 무슨 일이 있었어?"],
      ["dialogue", "민지", "아무것도 아니야."],
      ["effect", null, "문이 세게 닫히는 소리"],
      ["music", null, "긴장감 있는 배경음악"],
    ])
    expect(cues[0]).toMatchObject({ start: 1, end: 3.5 })
    expect(warnings[0]).toMatch(/2개를 건너뛰었어요/)
  })

  it("parses WebVTT with voice tags, cue ids, settings and NOTE blocks", () => {
    const { cues, format } = parseSubtitles(VTT)
    expect(format).toBe("vtt")
    expect(cues).toHaveLength(2)
    expect(cues[0]).toMatchObject({ kind: "dialogue", speaker: "지훈", text: "안녕하세요", start: 1, end: 2.5 })
    expect(cues[1]).toMatchObject({ kind: "effect", text: "사람들이 웃는 소리" })
  })

  it("handles BOM, CRLF and empty input", () => {
    expect(parseSubtitles("﻿1\r\n00:00:01,000 --> 00:00:02,000\r\n안녕\r\n").cues).toHaveLength(1)
    const empty = parseSubtitles("")
    expect(empty.cues).toHaveLength(0)
    expect(empty.warnings.join()).toMatch(/읽을 수 있는 자막이 없어요/)
  })

  it("does not treat times or numbers as speakers", () => {
    expect(classifyText("10: 시작합니다").speaker).toBeUndefined()
    expect(classifyText("오늘 정말 좋았어").kind).toBe("dialogue")
  })
})

describe("serialization", () => {
  const cues: Cue[] = [
    { id: "a", start: 1, end: 2.5, kind: "dialogue", speaker: "지훈", text: "오늘 <무슨> 일이 있었어?" },
    { id: "b", start: 3, end: 4, kind: "effect", text: "문이 닫히는 소리" },
    { id: "c", start: 3661.25, end: 3662, kind: "music", text: "잔잔한 피아노" },
  ]

  it("formats timestamps", () => {
    expect(formatTimestamp(3661.25, ",")).toBe("01:01:01,250")
    expect(formatTimestamp(0.0004)).toBe("00:00:00.000")
    expect(formatClock(65)).toBe("01:05")
    expect(formatClock(3725)).toBe("1:02:05")
  })

  it("round-trips through SRT and VTT", () => {
    for (const text of [toSrt(cues), toVtt(cues)]) {
      const back = parseSubtitles(text).cues
      expect(back.map(c => [c.start, c.end, c.kind, c.speaker ?? null, c.text])).toEqual(cues.map(c => [c.start, c.end, c.kind, c.speaker ?? null, c.text]))
    }
  })

  it("keeps non-speech markers in plain text", () => {
    expect(cueToPlainText(cues[1])).toBe("[문이 닫히는 소리]")
    expect(cueToPlainText(cues[2])).toBe("♪ 잔잔한 피아노 ♪")
    expect(cueToPlainText(cues[0], { showSpeaker: false })).toBe("오늘 <무슨> 일이 있었어?")
  })
})

describe("activeCuesAt", () => {
  const cues: Cue[] = Array.from({ length: 500 }, (_, i) => ({ id: String(i), start: i * 2, end: i * 2 + 1.5, kind: "dialogue" as const, text: `#${i}` }))
  cues.push({ id: "long", start: 100.5, end: 104, kind: "music", text: "bgm" })
  cues.sort((a, b) => a.start - b.start)
  it("finds the cue at a time, including overlaps, and nothing in gaps", () => {
    expect(activeCuesAt(cues, 0.2).map(c => c.id)).toEqual(["0"])
    expect(activeCuesAt(cues, 1.7)).toEqual([])
    expect(activeCuesAt(cues, 102.2).map(c => c.id).sort()).toEqual(["51", "long"])
    expect(activeCuesAt(cues, 5000)).toEqual([])
  })
})

describe("caption style", () => {
  it("repairs invalid stored values field by field", () => {
    const parsed = captionStyleSchema.parse({ ...DEFAULT_CAPTION_STYLE, fontScale: 99, textColor: "red", fontFamily: "comic", speakerColors: "x" })
    expect(parsed.fontScale).toBe(1)
    expect(parsed.textColor).toBe("#ffffff")
    expect(parsed.fontFamily).toBe("sans")
    expect(parsed.speakerColors).toEqual(DEFAULT_CAPTION_STYLE.speakerColors)
  })

  it("maps to scoped css variables", () => {
    const vars = captionCssVariables(captionStyleSchema.parse(DEFAULT_CAPTION_STYLE))
    expect(vars["--caption-background"]).toBe("rgb(0 0 0 / 0.75)")
    expect(vars["--caption-text"]).toBe("#ffffff")
    expect(hexWithAlpha("#ff8000", 2)).toBe("rgb(255 128 0 / 1)")
  })

  it("resolves speaker colors with a default fallback", () => {
    const style = captionStyleSchema.parse(DEFAULT_CAPTION_STYLE)
    expect(speakerColor(style, "민지")).toBe("#ffd166")
    expect(speakerColor(style, "누군가")).toBe(style.defaultSpeakerColor)
  })
})

describe("caption readability", () => {
  it("all built-in presets are readable on any video frame", () => {
    for (const preset of CAPTION_PRESETS) {
      const failures = checkCaptionReadability(preset.style).filter(r => !r.pass && !r.supportedByOutline)
      expect([preset.name, failures.map(f => `${f.label} ${f.worstRatio.toFixed(2)}`)]).toEqual([preset.name, []])
    }
  })

  it("flags see-through backgrounds and suggests a minimum opacity", () => {
    const style = { ...captionStyleSchema.parse(DEFAULT_CAPTION_STYLE), backgroundOpacity: 0.1, shadow: "none" as const }
    const results = checkCaptionReadability(style)
    const text = results.find(r => r.id === "text")!
    expect(text.pass).toBe(false)
    expect(text.worstBackdrop).toBe("밝은 장면")
    const minimum = minimumBackgroundOpacity(style)
    expect(minimum).not.toBeNull()
    expect(checkCaptionReadability({ ...style, backgroundOpacity: minimum! }).every(r => r.pass)).toBe(true)
  })

  it("credits a strong outline on transparent backgrounds", () => {
    const style = { ...captionStyleSchema.parse(DEFAULT_CAPTION_STYLE), backgroundOpacity: 0, outlineWidth: 3 }
    const text = checkCaptionReadability(style).find(r => r.id === "text")!
    expect(text.pass).toBe(false)
    expect(text.supportedByOutline).toBe(true)
  })
})
