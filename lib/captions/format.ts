/**
 * SRT / WebVTT parsing and serialization, entirely in the browser.
 * Parsing is forgiving: malformed blocks are skipped and reported as warnings.
 */
import type { Cue } from "./types"

export type ParseResult = { cues: Cue[]; warnings: string[]; format: "srt" | "vtt" }

const TIME = /(?:(\d{1,2}):)?(\d{1,2}):(\d{2})[.,](\d{1,3})/
const TIMING_LINE = new RegExp(`${TIME.source}\\s*-->\\s*${TIME.source}`)

function toSeconds(h: string | undefined, m: string, s: string, ms: string) {
  // Sum whole milliseconds first so "00:00:01,820" is exactly 1.82 (not 1.8199999999999998).
  return (Number(h ?? 0) * 3_600_000 + Number(m) * 60_000 + Number(s) * 1000 + Number(ms.padEnd(3, "0"))) / 1000
}

export function formatTimestamp(seconds: number, separator: "," | "." = ".") {
  const total = Math.max(0, Math.round(seconds * 1000))
  const ms = total % 1000
  const s = Math.floor(total / 1000) % 60
  const m = Math.floor(total / 60000) % 60
  const h = Math.floor(total / 3600000)
  const pad = (value: number, size = 2) => String(value).padStart(size, "0")
  return `${pad(h)}:${pad(m)}:${pad(s)}${separator}${pad(ms, 3)}`
}

/** "01:02" / "1:02:03" for player UI. */
export function formatClock(seconds: number) {
  const total = Math.max(0, Math.floor(Number.isFinite(seconds) ? seconds : 0))
  const s = total % 60
  const m = Math.floor(total / 60) % 60
  const h = Math.floor(total / 3600)
  return h > 0 ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`
}

/** Screen-reader friendly duration, e.g. "1분 5초". */
export function spokenClock(seconds: number) {
  const total = Math.max(0, Math.floor(seconds))
  const h = Math.floor(total / 3600), m = Math.floor(total / 60) % 60, s = total % 60
  return [h && `${h}시간`, m && `${m}분`, `${s}초`].filter(Boolean).join(" ")
}

const stripTags = (text: string) =>
  text
    // A tag never contains "<": stopping there keeps one pass linear (an unclosed "<b " repeated
    // thousands of times made each "<" rescan to the end of the text).
    .replace(/<\/?(?:b|i|u|c|ruby|rt|lang)(?:\.[^<>\s]*)?(?:\s[^<>]*)?>/gi, "")
    .replace(/<\d{2}:\d{2}[.:]\d{2,3}>/g, "")
    .replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&nbsp;/g, " ")

/** Detects speaker labels, [sound effects] and ♪ music ♪ in a cue's text. */
export function classifyText(raw: string): Pick<Cue, "kind" | "speaker" | "text"> {
  const voice = /^<v(?:\.[^\s>]*)?\s+([^>]+)>([\s\S]*?)(?:<\/v>)?$/i.exec(raw.trim())
  if (voice) return { kind: "dialogue", speaker: stripTags(voice[1]).trim(), text: stripTags(voice[2]).trim() }

  const text = stripTags(raw).trim()
  const music = /^[♪♫]+\s*([\s\S]*?)\s*[♪♫]*$/.exec(text)
  if (music) return { kind: "music", text: music[1].trim() }

  const whole = /^[[(（]([^\])）]+)[\])）]$/.exec(text)
  if (whole) return { kind: "effect", text: whole[1].trim() }

  const labeled = /^[[(]([^\])\n]{1,20})[\])]\s+([\s\S]+)$/.exec(text)
  if (labeled) return { kind: "dialogue", speaker: labeled[1].trim(), text: labeled[2].trim() }

  const colon = /^([^\s:：\n]{1,12}(?:\s[^\s:：\n]{1,12})?)\s*[:：]\s+([\s\S]+)$/.exec(text)
  if (colon && !/^\d/.test(colon[1])) return { kind: "dialogue", speaker: colon[1].trim(), text: colon[2].trim() }

  return { kind: "dialogue", text }
}

let idCounter = 0
const nextId = () => `cue-${Date.now().toString(36)}-${(idCounter++).toString(36)}`

export function parseSubtitles(input: string, hint?: "srt" | "vtt"): ParseResult {
  const text = input.replace(/^﻿/, "").replace(/\r\n?/g, "\n")
  const format: "srt" | "vtt" = hint ?? (/^WEBVTT/.test(text.trimStart()) ? "vtt" : "srt")
  const blocks = text.split(/\n{2,}/)
  const cues: Cue[] = []
  const warnings: string[] = []
  let skipped = 0

  for (const block of blocks) {
    const lines = block.split("\n").filter(line => line.trim() !== "")
    if (!lines.length) continue
    if (/^(WEBVTT|NOTE|STYLE|REGION)\b/.test(lines[0])) continue
    const timingIndex = lines.findIndex(line => line.includes("-->"))
    if (timingIndex === -1 || timingIndex > 1) { skipped++; continue }
    const match = TIMING_LINE.exec(lines[timingIndex])
    if (!match) { skipped++; continue }
    const start = toSeconds(match[1], match[2], match[3], match[4])
    const end = toSeconds(match[5], match[6], match[7], match[8])
    const body = lines.slice(timingIndex + 1).join("\n")
    if (!body.trim() || end <= start) { skipped++; continue }
    cues.push({ id: nextId(), start, end, ...classifyText(body) })
  }

  if (skipped) warnings.push(`형식이 올바르지 않은 자막 ${skipped}개를 건너뛰었어요.`)
  if (!cues.length) warnings.push("읽을 수 있는 자막이 없어요. SRT 또는 WebVTT 파일인지 확인해 주세요.")
  cues.sort((a, b) => a.start - b.start || a.end - b.end)
  return { cues, warnings, format }
}

/** Plain caption line as it should be read (and exported to SRT). */
export function cueToPlainText(cue: Pick<Cue, "kind" | "speaker" | "text">, options: { showSpeaker?: boolean } = {}) {
  if (cue.kind === "effect") return `[${cue.text}]`
  if (cue.kind === "music") return `♪ ${cue.text} ♪`
  return cue.speaker && options.showSpeaker !== false ? `[${cue.speaker}] ${cue.text}` : cue.text
}

/**
 * A cue as it goes into a file: a blank line ends a cue in SRT and WebVTT, so text keeps its line
 * breaks but never an empty line, and a speaker name is one line. Otherwise one cue's text could
 * add cues of its own to the exported file.
 */
function exportable(cue: Cue): Cue {
  const lines = cue.text.replace(/\r\n?/g, "\n").split("\n").map(line => line.trimEnd()).filter(line => line.trim() !== "")
  const speaker = cue.speaker?.replace(/\s+/g, " ").trim() || undefined
  return { ...cue, text: lines.join("\n"), speaker }
}

export function toSrt(cues: Cue[]) {
  return cues
    .map(exportable)
    .map((cue, index) => `${index + 1}\n${formatTimestamp(cue.start, ",")} --> ${formatTimestamp(cue.end, ",")}\n${cueToPlainText(cue)}`)
    .join("\n\n")
    .concat("\n")
}

const escapeVtt = (text: string) => text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/-->/g, "--&gt;")

export function toVtt(cues: Cue[]) {
  const body = cues.map(exportable).map(cue => {
    const text = cue.kind === "dialogue" && cue.speaker ? `<v ${escapeVtt(cue.speaker)}>${escapeVtt(cue.text)}` : escapeVtt(cueToPlainText(cue))
    return `${formatTimestamp(cue.start)} --> ${formatTimestamp(cue.end)}\n${text}`
  })
  return `WEBVTT\n\n${body.join("\n\n")}\n`
}

/** Cues visible at `time`. Cues must be sorted by start. */
export function activeCuesAt(cues: Cue[], time: number): Cue[] {
  let low = 0, high = cues.length - 1, last = -1
  while (low <= high) {
    const mid = (low + high) >> 1
    if (cues[mid].start <= time) { last = mid; low = mid + 1 } else high = mid - 1
  }
  const result: Cue[] = []
  // Overlapping cues are rare and short-lived; scan back a bounded window.
  for (let i = last; i >= 0 && i > last - 24; i--) if (cues[i].end > time) result.unshift(cues[i])
  return result
}
