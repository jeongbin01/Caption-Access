/**
 * Library = sample titles (DEMO) + caption projects saved in this browser.
 * Local video files are never stored, so they only appear through the project that uses them.
 */
import type { DemoMedia } from "@/lib/demo/media"
import type { ProjectSummary } from "@/lib/studio/projects"

export type DemoLibraryItem = {
  kind: "demo"
  id: string
  title: string
  subtitle: string
  image: string
  languages: string[]
  /** 0–1 share of the demo timeline watched. */
  progress: number
  lastWatchedAt: number
  runtimeLabel: string
}
export type ProjectLibraryItem = { kind: "project"; id: string; title: string; subtitle: string; cueCount: number; updatedAt: number }
export type LibraryItem = DemoLibraryItem | ProjectLibraryItem

export type LibraryFilter = "all" | "demo" | "project"
export type LibrarySort = "recent" | "title"

/** Watch position (seconds) and when it was saved, per demo id. */
export type WatchState = { time: number; updatedAt: number }

export function watchProgress(time: number, duration: number) {
  if (!duration || time <= 0) return 0
  return Math.min(1, time / duration)
}

export function buildLibrary(demos: DemoMedia[], projects: ProjectSummary[], watch: (id: string) => WatchState): LibraryItem[] {
  const demoItems: LibraryItem[] = demos.map(media => {
    const state = watch(media.id)
    return {
      kind: "demo",
      id: media.id,
      title: media.title,
      subtitle: `${media.category} · ${media.year}`,
      image: media.image,
      languages: media.tracks.map(t => t.label.replace(" (CC)", "")),
      progress: watchProgress(state.time, media.demoDuration),
      lastWatchedAt: state.time > 0 ? state.updatedAt : 0,
      runtimeLabel: media.runtimeLabel,
    }
  })
  const projectItems: LibraryItem[] = projects.map(p => ({ kind: "project", id: p.id, title: p.title, subtitle: p.mediaLabel, cueCount: p.cueCount, updatedAt: p.updatedAt }))
  return [...projectItems, ...demoItems]
}

export const itemTime = (item: LibraryItem) => (item.kind === "demo" ? item.lastWatchedAt : item.updatedAt)

export function queryLibrary(items: LibraryItem[], { filter, search, sort }: { filter: LibraryFilter; search: string; sort: LibrarySort }) {
  const needle = search.trim().toLocaleLowerCase("ko")
  return items
    .filter(item => filter === "all" || item.kind === filter)
    .filter(item => !needle || `${item.title} ${item.subtitle}`.toLocaleLowerCase("ko").includes(needle))
    .sort((a, b) => (sort === "title" ? a.title.localeCompare(b.title, "ko") : itemTime(b) - itemTime(a)))
}

/** Demo titles that were started but not finished, most recent first. */
export function continueWatching(items: LibraryItem[], limit = 3): DemoLibraryItem[] {
  return items
    .filter((item): item is DemoLibraryItem => item.kind === "demo" && item.progress > 0 && item.progress < 0.98)
    .sort((a, b) => b.lastWatchedAt - a.lastWatchedAt)
    .slice(0, limit)
}
