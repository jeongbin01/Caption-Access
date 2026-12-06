/**
 * Where caption projects are stored. Screens talk only to `getProjectRepository()`.
 *
 * - Guest (or server not configured): this browser's localStorage, exactly as before.
 * - Signed in with the API configured: cloud projects plus the projects still kept only in
 *   this browser. Each project is saved where it lives; nothing local is uploaded until
 *   the user chooses "계정에 저장" (`migrateToCloud`). New projects go to the account.
 */
import { api } from "@/lib/api"
import { projectsApi } from "@/lib/api/projects"
import { currentUserId, onUserChange } from "@/lib/auth/session"
import { findDemoMedia } from "@/lib/demo/media"
import { deleteProject, listProjects, loadProject, saveProject, type ProjectSummary, type StudioProject } from "./projects"
import { createRemoteRepository } from "./remote-repository"
import { fail, ok, type ProjectRepository, type RepoResult } from "./repository-types"

export * from "./repository-types"

/** This browser's localStorage (guest mode). Wraps `projects.ts` without changing its format. */
export const localProjectRepository: ProjectRepository = {
  kind: "local",

  async list() {
    return ok(listProjects())
  },

  async load(id) {
    const { project, corrupt } = loadProject(id)
    if (project) return ok(project)
    return corrupt ? fail("corrupt") : fail("not-found")
  },

  async save(project, options) {
    if (!saveProject(project, options?.demoTitle)) return fail("storage-full")
    const saved = listProjects().find(p => p.id === project.id)
    return ok({ updatedAt: saved?.updatedAt ?? Date.now() })
  },

  async remove(id) {
    deleteProject(id)
    return ok(undefined)
  },
}

export type Location = "local" | "cloud"

export type HybridRepository = ProjectRepository & {
  /** Where a project lives, once it has been listed or opened. */
  locationOf(id: string): Location | undefined
  /** Whether new projects and cloud features are available right now. */
  cloudEnabled(): Promise<boolean>
  /** Copies a browser project to the account. The browser copy is kept (the user may delete it). */
  migrateToCloud(id: string): Promise<RepoResult<{ updatedAt: number }>>
  /** Conflict resolution: write this version over the newer server one. */
  overwriteCloud(project: StudioProject): Promise<RepoResult<{ updatedAt: number }>>
  /** Forgets locations and cached revisions (another account signed in). */
  reset(): void
}

export function createHybridRepository(deps: {
  local: ProjectRepository
  remote: ReturnType<typeof createRemoteRepository>
  cloudEnabled: () => Promise<boolean>
}): HybridRepository {
  const { local, remote } = deps
  const origin = new Map<string, Location>()

  return {
    kind: "hybrid",
    locationOf: id => origin.get(id),
    cloudEnabled: deps.cloudEnabled,

    async list() {
      if (!(await deps.cloudEnabled())) return local.list()
      const [cloud, browser] = await Promise.all([remote.list(), local.list()])
      const browserItems: ProjectSummary[] = browser.ok ? browser.value : []
      if (!cloud.ok) {
        // Server unreachable: still show what this browser has, and say why the rest is missing.
        browserItems.forEach(p => origin.set(p.id, "local"))
        return ok(browserItems.map(p => ({ ...p, location: "local" as const })), cloud.error)
      }
      const cloudIds = new Set(cloud.value.map(p => p.id))
      cloud.value.forEach(p => origin.set(p.id, "cloud"))
      const onlyHere = browserItems.filter(p => !cloudIds.has(p.id)).map(p => ({ ...p, location: "local" as const }))
      onlyHere.forEach(p => origin.set(p.id, "local"))
      return ok([...cloud.value, ...onlyHere].sort((a, b) => b.updatedAt - a.updatedAt))
    },

    async load(id) {
      if (!(await deps.cloudEnabled())) return local.load(id)
      if (origin.get(id) !== "local") {
        const result = await remote.load(id)
        if (result.ok) origin.set(id, "cloud")
        if (result.ok || result.error.code !== "not-found") return result
      }
      const result = await local.load(id)
      if (result.ok) origin.set(id, "local")
      return result
    },

    async save(project, options) {
      if (!(await deps.cloudEnabled()) || origin.get(project.id) === "local") return local.save(project, options)
      const result = await remote.save(project)
      if (result.ok) origin.set(project.id, "cloud")
      return result
    },

    async remove(id) {
      if (!(await deps.cloudEnabled()) || origin.get(id) === "local") return local.remove(id)
      const result = await remote.remove(id)
      if (result.ok) origin.delete(id)
      return result
    },

    async migrateToCloud(id) {
      if (!(await deps.cloudEnabled())) return fail("unauthorized")
      const loaded = await local.load(id)
      if (!loaded.ok) return loaded
      const result = await remote.migrate(loaded.value)
      if (result.ok) origin.set(id, "cloud")
      return result
    },

    async overwriteCloud(project) {
      return remote.overwrite(project)
    },

    reset() {
      origin.clear()
      remote.reset()
    },
  }
}

const remote = createRemoteRepository(projectsApi(api), id => findDemoMedia(id)?.title)

export const projectRepository = createHybridRepository({
  local: localProjectRepository,
  remote,
  cloudEnabled: async () => api.configured && (await currentUserId()) !== null,
})

// A different account must never reuse cached revisions or locations.
if (typeof window !== "undefined") onUserChange(() => projectRepository.reset())

export function getProjectRepository(): HybridRepository {
  return projectRepository
}
