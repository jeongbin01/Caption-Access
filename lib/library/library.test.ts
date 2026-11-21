import { describe, expect, it } from "vitest"
import { DEMO_MEDIA } from "@/lib/demo/media"
import type { CaptionJobStatus } from "@/lib/ai/types"
import { featureLabels, jobGroup, jobProgressLabel, sortJobs, summarizeJobs } from "@/lib/ai/jobs"
import { buildLibrary, continueWatching, queryLibrary, watchProgress } from "./items"

const projects = [
  { id: "p1", title: "다큐 자막", updatedAt: 200, cueCount: 12, mediaLabel: "영상 없음 (자막만)" },
  { id: "p2", title: "가나다 프로젝트", updatedAt: 100, cueCount: 3, mediaLabel: "내 영상 · clip.mp4" },
]
const watch = (id: string) => (id === "waves-end" ? { time: 54, updatedAt: 300 } : id === "quiet-city" ? { time: 64, updatedAt: 400 } : { time: 0, updatedAt: 0 })

describe("library", () => {
  const items = buildLibrary(DEMO_MEDIA, projects, watch)

  it("clamps watch progress", () => {
    expect(watchProgress(0, 100)).toBe(0)
    expect(watchProgress(50, 100)).toBe(0.5)
    expect(watchProgress(500, 100)).toBe(1)
    expect(watchProgress(10, 0)).toBe(0)
  })

  it("combines projects and demos", () => {
    expect(items).toHaveLength(DEMO_MEDIA.length + projects.length)
    expect(items.find(i => i.id === "waves-end")).toMatchObject({ kind: "demo", progress: 0.5, lastWatchedAt: 300 })
    expect(items.find(i => i.id === "summer-portrait")).toMatchObject({ progress: 0, lastWatchedAt: 0 })
  })

  it("filters, searches and sorts", () => {
    expect(queryLibrary(items, { filter: "project", search: "", sort: "recent" }).map(i => i.id)).toEqual(["p1", "p2"])
    expect(queryLibrary(items, { filter: "all", search: "CLIP", sort: "recent" }).map(i => i.id)).toEqual(["p2"])
    expect(queryLibrary(items, { filter: "all", search: "", sort: "recent" })[0].id).toBe("quiet-city")
    expect(queryLibrary(items, { filter: "project", search: "", sort: "title" }).map(i => i.id)).toEqual(["p2", "p1"])
    expect(queryLibrary(items, { filter: "demo", search: "다큐", sort: "recent" }).map(i => i.id)).toEqual(["quiet-city"])
  })

  it("lists unfinished titles to continue", () => {
    expect(continueWatching(items).map(i => i.id)).toEqual(["waves-end"])
  })
})

describe("ai jobs", () => {
  it("groups and summarizes statuses", () => {
    expect(jobGroup("processing")).toBe("active")
    expect(jobGroup("needs-review")).toBe("review")
    expect(jobGroup("failed")).toBe("done")
    expect(summarizeJobs([{ status: "queued" }, { status: "needs-review" }, { status: "canceled" }, { status: "uploading" }])).toEqual({ active: 2, review: 1, done: 1 })
  })

  it("labels progress only when measurable", () => {
    expect(jobProgressLabel({ status: "processing", progress: 0.426 })).toBe("처리 중 43%")
    expect(jobProgressLabel({ status: "queued", progress: 0.5 })).toBe("대기 중")
    expect(jobProgressLabel({ status: "uploading", progress: 2 })).toBe("업로드 중 100%")
  })

  it("puts review first, then newest", () => {
    const sorted = sortJobs([
      { status: "completed", createdAt: 5 },
      { status: "processing", createdAt: 1 },
      { status: "needs-review", createdAt: 0 },
      { status: "queued", createdAt: 3 },
    ] satisfies { status: CaptionJobStatus; createdAt: number }[])
    expect(sorted.map(j => j.status)).toEqual(["needs-review", "queued", "processing", "completed"])
  })

  it("maps feature ids to labels", () => {
    expect(featureLabels({ features: ["transcription", "translation"] })).toEqual(["음성 인식", "다국어 번역"])
  })
})
