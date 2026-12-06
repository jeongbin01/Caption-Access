"use client"

import type { Cue } from "@/lib/captions/types"
import { findDemoMedia } from "@/lib/demo/media"
import { createStore } from "@/lib/store"
import { applyEdit, createHistory, pushHistory, redo as redoHistory, undo as undoHistory, type EditAction, type History } from "./editor"
import { createProject, type StudioProject } from "./projects"
import { getProjectRepository, type Location, type RepoError } from "./repository"

/** "conflict": the server has a newer version; autosave pauses until the user chooses. */
export type StudioSaveStatus = "saved" | "pending" | "error" | "conflict"

type StudioState = {
  project: Omit<StudioProject, "cues"> | null
  history: History
  selectedId: string | null
  status: StudioSaveStatus
  saveError: RepoError | null
  /** Where the open project is stored (undefined for guests: always this browser). */
  location: Location | undefined
  loadState: "idle" | "ready" | "missing" | "corrupt" | "unauthorized" | "offline"
}

export const studioStore = createStore<StudioState>({
  project: null,
  history: createHistory([]),
  selectedId: null,
  status: "saved",
  saveError: null,
  location: undefined,
  loadState: "idle",
})

/** Playback position, kept apart so 60fps updates don't re-render the editor. */
export const playheadStore = createStore<{ time: number; duration: number; playing: boolean }>({ time: 0, duration: 0, playing: false })
type PlayerControls = { seek: (t: number) => void; toggle: () => void; play: () => void; pause: () => void }
let controls: PlayerControls | null = null
export const registerPlayerControls = (next: PlayerControls | null) => { controls = next }
export const player = {
  seek: (t: number) => controls?.seek(t),
  toggle: () => controls?.toggle(),
  play: () => controls?.play(),
  pause: () => controls?.pause(),
}

let saveTimer: ReturnType<typeof setTimeout> | undefined
/** Saves run one after another so an older write never lands after a newer one. */
let saveChain: Promise<boolean> = Promise.resolve(true)
let saveSeq = 0
let loadSeq = 0
let retryTimer: ReturnType<typeof setTimeout> | undefined
let retryAttempt = 0
/** Network failures retry automatically: 3s, 10s, 30s, then every 60s. */
const RETRY_DELAYS = [3000, 10_000, 30_000, 60_000]

function onSaveFailed(error: RepoError) {
  if (error.code === "conflict") {
    studioStore.setState({ status: "conflict", saveError: error })
    return
  }
  studioStore.setState({ status: "error", saveError: error })
  if (error.code === "network") {
    clearTimeout(retryTimer)
    retryTimer = setTimeout(() => void write(), RETRY_DELAYS[Math.min(retryAttempt++, RETRY_DELAYS.length - 1)])
  }
}

function write(): Promise<boolean> {
  clearTimeout(saveTimer)
  // Snapshot now: the editor may be unloaded before the save runs.
  const { project, history } = studioStore.getState()
  if (!project) return saveChain
  const demoTitle = project.media.kind === "demo" ? findDemoMedia(project.media.id)?.title : undefined
  const snapshot: StudioProject = { ...project, cues: history.present }
  const seq = ++saveSeq
  saveChain = saveChain.then(async () => {
    const result = await getProjectRepository().save(snapshot, { demoTitle })
    // Only the latest save for the open project decides the visible status.
    if (seq === saveSeq && studioStore.getState().project?.id === snapshot.id) {
      if (result.ok) {
        retryAttempt = 0
        clearTimeout(retryTimer)
        studioStore.setState({ status: "saved", saveError: null, location: getProjectRepository().locationOf(snapshot.id) })
      } else onSaveFailed(result.error)
    }
    return result.ok
  }, () => false)
  return saveChain
}

function scheduleSave(immediate = false) {
  clearTimeout(saveTimer)
  // Keep editing during a conflict, but don't save over the newer server copy until the user decides.
  if (studioStore.getState().status === "conflict") return
  studioStore.setState({ status: "pending" })
  if (immediate) void write()
  else saveTimer = setTimeout(() => void write(), 600)
}

export const studioActions = {
  async load(id: string) {
    const seq = ++loadSeq
    studioStore.setState({ project: null, loadState: "idle" })
    const result = await getProjectRepository().load(id)
    if (seq !== loadSeq) return // a newer load (or unload) took over
    if (!result.ok) {
      const code = result.error.code
      const loadState = code === "corrupt" ? "corrupt" : code === "unauthorized" ? "unauthorized" : code === "network" ? "offline" : "missing"
      studioStore.setState({ project: null, loadState })
      return
    }
    const { cues, ...meta } = result.value
    retryAttempt = 0
    clearTimeout(retryTimer)
    studioStore.setState({
      project: meta,
      history: createHistory(cues),
      selectedId: cues[0]?.id ?? null,
      status: "saved",
      saveError: null,
      location: getProjectRepository().locationOf(id),
      loadState: "ready",
    })
    playheadStore.setState({ time: 0, playing: false })
  },

  unload() {
    loadSeq++
    clearTimeout(retryTimer)
    const { status } = studioStore.getState()
    if (status === "pending" || status === "error") void write()
    studioStore.setState({ project: null, loadState: "idle" })
  },

  /** Applies an edit. Returns an error message when the edit is not allowed. */
  edit(action: EditAction, coalesceKey: string | null = null): string | null {
    const { history } = studioStore.getState()
    const result = applyEdit(history.present, action)
    if (!result.ok) return result.error
    studioStore.setState(s => ({ history: pushHistory(s.history, result.cues, coalesceKey), selectedId: result.select === undefined ? s.selectedId : result.select }))
    scheduleSave()
    return null
  },

  /**
   * Replaces the cues as ONE undo step (AI apply), then saves right away. Resolves only after the
   * save: on failure the cues go back to what they were (unless the user edited meanwhile) and the
   * error is returned, so nothing unsaved is ever reported as applied.
   */
  async applyAndSave(cues: Cue[]): Promise<{ ok: true } | { ok: false; error: string }> {
    const before = studioStore.getState().history
    const result = applyEdit(before.present, { type: "replaceAll", cues })
    if (!result.ok) return { ok: false, error: result.error }
    studioStore.setState(s => ({ history: pushHistory(s.history, result.cues, null) }))
    if (studioStore.getState().status === "conflict") {
      studioStore.setState({ history: before })
      return { ok: false, error: "다른 곳에서 먼저 수정된 프로젝트예요. 저장 충돌을 먼저 해결해 주세요." }
    }
    clearTimeout(saveTimer)
    studioStore.setState({ status: "pending" })
    const saved = await write()
    if (saved) return { ok: true }
    const error = studioStore.getState().saveError?.message ?? "자막을 저장하지 못했어요."
    if (studioStore.getState().history.present === result.cues) {
      studioStore.setState({ history: before })
      // Nothing changed on the server: let a retry settle the status again.
      if (studioStore.getState().status === "error") void write()
    }
    return { ok: false, error }
  },

  undo() {
    const { history } = studioStore.getState()
    if (!history.past.length) return false
    studioStore.setState(s => {
      const next = undoHistory(s.history)
      return { history: next, selectedId: next.present.some(c => c.id === s.selectedId) ? s.selectedId : next.present[0]?.id ?? null }
    })
    scheduleSave()
    return true
  },

  redo() {
    const { history } = studioStore.getState()
    if (!history.future.length) return false
    studioStore.setState(s => {
      const next = redoHistory(s.history)
      return { history: next, selectedId: next.present.some(c => c.id === s.selectedId) ? s.selectedId : next.present[0]?.id ?? null }
    })
    scheduleSave()
    return true
  },

  select(id: string | null) {
    studioStore.setState({ selectedId: id })
  },

  selectRelative(step: 1 | -1) {
    const { history, selectedId } = studioStore.getState()
    const cues = history.present
    if (!cues.length) return null
    const index = cues.findIndex(c => c.id === selectedId)
    const next = cues[Math.min(cues.length - 1, Math.max(0, index === -1 ? 0 : index + step))]
    studioStore.setState({ selectedId: next.id })
    return next
  },

  rename(title: string) {
    const trimmed = title.trim().slice(0, 60)
    if (!trimmed) return false
    studioStore.setState(s => (s.project ? { project: { ...s.project, title: trimmed } } : {}))
    scheduleSave()
    return true
  },

  setMedia(media: StudioProject["media"]) {
    studioStore.setState(s => (s.project ? { project: { ...s.project, media } } : {}))
    scheduleSave()
  },

  /** Resolves to whether the save succeeded. */
  saveNow(): Promise<boolean> {
    if (studioStore.getState().status === "conflict") return Promise.resolve(false)
    studioStore.setState({ status: "pending" })
    return write()
  },

  /** Conflict: discard this tab's changes and open the server version. */
  async reloadFromServer() {
    const id = studioStore.getState().project?.id
    if (id) await studioActions.load(id)
  },

  /** Conflict: write this tab's version over the newer server one. */
  async keepMine(): Promise<boolean> {
    const { project, history } = studioStore.getState()
    if (!project) return false
    studioStore.setState({ status: "pending" })
    const result = await getProjectRepository().overwriteCloud({ ...project, cues: history.present })
    if (result.ok) studioStore.setState({ status: "saved", saveError: null })
    else onSaveFailed(result.error)
    return result.ok
  },

  /** Conflict: keep both — save this tab's version as a new project. Returns its id. */
  async saveAsCopy(): Promise<string | null> {
    const { project, history } = studioStore.getState()
    if (!project) return null
    const copy = createProject({ title: `${project.title.slice(0, 54)} (사본)`, media: project.media, cues: history.present, language: project.language })
    const demoTitle = copy.media.kind === "demo" ? findDemoMedia(copy.media.id)?.title : undefined
    const result = await getProjectRepository().save(copy, { demoTitle })
    return result.ok ? copy.id : null
  },
}

export const useStudio = studioStore.useStore
export const usePlayhead = playheadStore.useStore
export const selectCues = (s: StudioState): Cue[] => s.history.present
