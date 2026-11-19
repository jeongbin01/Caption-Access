"use client"

import type { Cue } from "@/lib/captions/types"
import { findDemoMedia } from "@/lib/demo/media"
import { createStore } from "@/lib/store"
import { applyEdit, createHistory, pushHistory, redo as redoHistory, undo as undoHistory, type EditAction, type History } from "./editor"
import { loadProject, saveProject, type StudioProject } from "./projects"

export type StudioSaveStatus = "saved" | "pending" | "error"

type StudioState = {
  project: Omit<StudioProject, "cues"> | null
  history: History
  selectedId: string | null
  status: StudioSaveStatus
  loadState: "idle" | "ready" | "missing" | "corrupt"
}

export const studioStore = createStore<StudioState>({
  project: null,
  history: createHistory([]),
  selectedId: null,
  status: "saved",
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
function scheduleSave(immediate = false) {
  clearTimeout(saveTimer)
  studioStore.setState({ status: "pending" })
  const write = () => {
    const { project, history } = studioStore.getState()
    if (!project) return
    const demoTitle = project.media.kind === "demo" ? findDemoMedia(project.media.id)?.title : undefined
    const ok = saveProject({ ...project, cues: history.present }, demoTitle)
    studioStore.setState({ status: ok ? "saved" : "error" })
  }
  if (immediate) write()
  else saveTimer = setTimeout(write, 600)
}

export const studioActions = {
  load(id: string) {
    const { project, corrupt } = loadProject(id)
    if (!project) {
      studioStore.setState({ project: null, loadState: corrupt ? "corrupt" : "missing" })
      return
    }
    const { cues, ...meta } = project
    studioStore.setState({ project: meta, history: createHistory(cues), selectedId: cues[0]?.id ?? null, status: "saved", loadState: "ready" })
    playheadStore.setState({ time: 0, playing: false })
  },

  unload() {
    if (studioStore.getState().status === "pending") scheduleSave(true)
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

  saveNow() {
    scheduleSave(true)
    return studioStore.getState().status === "saved"
  },
}

export const useStudio = studioStore.useStore
export const usePlayhead = playheadStore.useStore
export const selectCues = (s: StudioState): Cue[] => s.history.present
