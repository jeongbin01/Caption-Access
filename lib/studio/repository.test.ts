import { afterEach, beforeEach, describe, expect, it } from "vitest"
import { createProject, listProjects, loadProject } from "./projects"
import { localProjectRepository as repo } from "./repository"
import { selectCues, studioActions, studioStore } from "./store"

function memoryStorage(limit = Infinity): Storage {
  const data = new Map<string, string>()
  return {
    get length() { return data.size },
    key: i => [...data.keys()][i] ?? null,
    getItem: k => data.get(k) ?? null,
    setItem: (k, v) => {
      if (k !== "__ca_probe__" && [...data.values()].join("").length + v.length > limit) throw new Error("QuotaExceededError")
      data.set(k, String(v))
    },
    removeItem: k => { data.delete(k) },
    clear: () => data.clear(),
  }
}

const g = globalThis as { window?: { localStorage: Storage } }

describe("localProjectRepository", () => {
  beforeEach(() => { g.window = { localStorage: memoryStorage() } })
  afterEach(() => { delete g.window })

  it("saves, lists, loads and removes using the existing storage format", async () => {
    const project = createProject({ title: "테스트", media: { kind: "none" }, cues: [{ id: "c1", start: 0, end: 1, kind: "dialogue", text: "안녕" }] })
    const saved = await repo.save(project)
    expect(saved.ok).toBe(true)

    expect(listProjects().map(p => p.id)).toEqual([project.id]) // same data the old functions read
    const listed = await repo.list()
    expect(listed.ok && listed.value[0]).toMatchObject({ id: project.id, title: "테스트", cueCount: 1 })

    const loaded = await repo.load(project.id)
    expect(loaded.ok && loaded.value.cues[0].text).toBe("안녕")

    expect((await repo.remove(project.id)).ok).toBe(true)
    expect(await repo.load(project.id)).toMatchObject({ ok: false, error: { code: "not-found" } })
  })

  it("reports corrupt data without deleting it", async () => {
    g.window!.localStorage.setItem("ca:v1:project:bad", "{not json")
    expect(await repo.load("bad")).toMatchObject({ ok: false, error: { code: "corrupt" } })
    expect(g.window!.localStorage.getItem("ca:v1:project:bad")).toBe("{not json")
  })

  it("reports a full storage as storage-full", async () => {
    g.window = { localStorage: memoryStorage(10) }
    const result = await repo.save(createProject({ title: "큰 프로젝트", media: { kind: "none" } }))
    expect(result).toMatchObject({ ok: false, error: { code: "storage-full" } })
  })
})

describe("studio store via repository", () => {
  beforeEach(() => { g.window = { localStorage: memoryStorage() } })
  afterEach(() => { studioActions.unload(); delete g.window })

  const seed = async (title: string) => {
    const project = createProject({ title, media: { kind: "none" }, cues: [{ id: "c1", start: 0, end: 1, kind: "dialogue", text: "원본" }] })
    await repo.save(project)
    return project
  }

  it("loads a project, saves edits and reports the result", async () => {
    const project = await seed("편집")
    await studioActions.load(project.id)
    expect(studioStore.getState().loadState).toBe("ready")
    expect(selectCues(studioStore.getState())[0].text).toBe("원본")

    expect(studioActions.edit({ type: "update", id: "c1", patch: { text: "수정됨" } })).toBeNull()
    expect(await studioActions.saveNow()).toBe(true)
    expect(studioStore.getState().status).toBe("saved")
    expect(loadProject(project.id).project?.cues[0].text).toBe("수정됨")
  })

  it("marks missing and corrupt projects", async () => {
    await studioActions.load("nope")
    expect(studioStore.getState().loadState).toBe("missing")
    g.window!.localStorage.setItem("ca:v1:project:bad", "{")
    await studioActions.load("bad")
    expect(studioStore.getState().loadState).toBe("corrupt")
  })

  it("ignores a slower, older load when a newer one starts", async () => {
    const a = await seed("A")
    const b = await seed("B")
    const first = studioActions.load(a.id)
    const second = studioActions.load(b.id)
    await Promise.all([first, second])
    expect(studioStore.getState().project?.title).toBe("B")
  })

  it("flushes a pending edit on unload", async () => {
    const project = await seed("나가기")
    await studioActions.load(project.id)
    studioActions.edit({ type: "update", id: "c1", patch: { text: "저장 전 이탈" } })
    studioActions.unload()
    await studioActions.saveNow() // waits for the queued write
    expect(loadProject(project.id).project?.cues[0].text).toBe("저장 전 이탈")
  })
})
