import { describe, expect, it } from "vitest"
import { checkUploadFile, daysLeft, MAX_UPLOAD_BYTES } from "./media"

describe("checkUploadFile", () => {
  it("accepts supported audio and video and tells which consent applies", () => {
    expect(checkUploadFile({ name: "clip.MP4", size: 10, type: "video/mp4" })).toEqual({ ok: true, kind: "video" })
    expect(checkUploadFile({ name: "voice.m4a", size: 10, type: "audio/mp4" })).toEqual({ ok: true, kind: "audio" })
  })
  it("rejects other types, empty files and files over 500MB", () => {
    expect(checkUploadFile({ name: "page.html", size: 10, type: "text/html" }).ok).toBe(false)
    expect(checkUploadFile({ name: "fake.mp4", size: 10, type: "audio/mpeg" }).ok).toBe(false)
    expect(checkUploadFile({ name: "a.mp3", size: 0, type: "audio/mpeg" }).ok).toBe(false)
    expect(checkUploadFile({ name: "a.mp4", size: MAX_UPLOAD_BYTES, type: "video/mp4" }).ok).toBe(true)
    expect(checkUploadFile({ name: "a.mp4", size: MAX_UPLOAD_BYTES + 1, type: "video/mp4" })).toMatchObject({ ok: false, message: expect.stringContaining("500MB") })
  })
})

describe("daysLeft", () => {
  it("rounds up to whole days and never goes below zero", () => {
    const now = Date.parse("2026-11-30T00:00:00Z")
    expect(daysLeft("2026-12-07T00:00:00Z", now)).toBe(7)
    expect(daysLeft("2026-11-30T05:00:00Z", now)).toBe(1)
    expect(daysLeft("2026-11-29T00:00:00Z", now)).toBe(0)
  })
})
