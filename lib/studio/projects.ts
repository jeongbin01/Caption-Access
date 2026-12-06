/**
 * Caption projects stored in this browser (MVP). Media files are never stored:
 * a project only remembers *which* file it belongs to (name + size) so the user
 * can reconnect it later.
 */
import { z } from "zod"
import { readStored, removeStored, writeStored } from "@/lib/storage/local"
import type { Cue } from "@/lib/captions/types"

export const cueSchema = z.object({
  id: z.string().min(1).max(64),
  start: z.number().min(0),
  end: z.number().min(0),
  kind: z.enum(["dialogue", "effect", "music"]),
  speaker: z.string().max(20).optional(),
  text: z.string().max(2000),
})

const mediaSchema = z.discriminatedUnion("kind", [
  z.object({ kind: z.literal("demo"), id: z.string() }),
  z.object({ kind: z.literal("local"), name: z.string().max(255), size: z.number() }),
  z.object({ kind: z.literal("none") }),
])
export type ProjectMedia = z.infer<typeof mediaSchema>

export const projectSchema = z.object({
  version: z.literal(1),
  id: z.string().min(1).max(64),
  title: z.string().trim().min(1).max(60),
  language: z.string().max(16).catch("ko"),
  media: mediaSchema.catch({ kind: "none" }),
  cues: z.array(z.unknown()).transform(list => list.flatMap(item => { const parsed = cueSchema.safeParse(item); return parsed.success && parsed.data.end > parsed.data.start ? [parsed.data as Cue] : [] })),
  createdAt: z.number().catch(() => Date.now()),
  updatedAt: z.number().catch(() => Date.now()),
})
export type StudioProject = z.infer<typeof projectSchema>

const summarySchema = z.object({ id: z.string(), title: z.string(), updatedAt: z.number(), cueCount: z.number(), mediaLabel: z.string() })
/** `location` is set by the hybrid repository (signed in); it is never stored. */
export type ProjectSummary = z.infer<typeof summarySchema> & { location?: "local" | "cloud" }
const indexSchema = z.object({
  version: z.literal(1),
  projects: z.array(z.unknown()).transform(list => list.flatMap(item => { const parsed = summarySchema.safeParse(item); return parsed.success ? [parsed.data] : [] })),
})

const INDEX_KEY = "ca:v1:projects"
const projectKey = (id: string) => `ca:v1:project:${id}`

export function mediaLabel(media: ProjectMedia, demoTitle?: string) {
  if (media.kind === "demo") return `샘플 영상 · ${demoTitle ?? media.id}`
  if (media.kind === "local") return `내 영상 · ${media.name}`
  return "영상 없음 (자막만)"
}

export function listProjects(): ProjectSummary[] {
  return readStored(INDEX_KEY, indexSchema, { version: 1, projects: [] }).value.projects.sort((a, b) => b.updatedAt - a.updatedAt)
}

export function loadProject(id: string): { project: StudioProject | null; corrupt: boolean } {
  const result = readStored<StudioProject | null>(projectKey(id), projectSchema, null)
  return { project: result.value, corrupt: result.status === "corrupt" }
}

/** Returns false when storage is full or unavailable. */
export function saveProject(project: StudioProject, demoTitle?: string): boolean {
  const saved = { ...project, updatedAt: Date.now() }
  if (!writeStored(projectKey(project.id), saved)) return false
  const summary: ProjectSummary = { id: project.id, title: project.title, updatedAt: saved.updatedAt, cueCount: project.cues.length, mediaLabel: mediaLabel(project.media, demoTitle) }
  const others = listProjects().filter(p => p.id !== project.id)
  return writeStored(INDEX_KEY, { version: 1, projects: [summary, ...others] })
}

export function deleteProject(id: string) {
  removeStored(projectKey(id))
  writeStored(INDEX_KEY, { version: 1, projects: listProjects().filter(p => p.id !== id) })
}

export function createProject(input: { title: string; media: ProjectMedia; cues?: Cue[]; language?: string }): StudioProject {
  const now = Date.now()
  const id = typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `p-${now}-${Math.random().toString(36).slice(2)}`
  return { version: 1, id, title: input.title.trim().slice(0, 60) || "제목 없는 프로젝트", language: input.language ?? "ko", media: input.media, cues: input.cues ?? [], createdAt: now, updatedAt: now }
}
