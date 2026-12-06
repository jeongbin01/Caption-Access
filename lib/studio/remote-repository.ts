/**
 * Projects stored on the Caption Access server (signed-in users).
 *
 * The repository remembers, per open project, the server revisions and a snapshot of the
 * last saved cues. A save then sends only what changed (title/media via PATCH, cues via a
 * patch of changed ids) together with the revision it started from; if another tab or
 * device saved first the server answers 409 and nothing is overwritten.
 */
import { ApiError } from "@/lib/api/client"
import { toApiCue, toStudioProject, type ApiProject, type ApiProjectDetail, type ProjectsApi } from "@/lib/api/projects"
import { diffCues, snapshotCues, type CueSnapshot } from "./cue-diff"
import { mediaLabel, type ProjectSummary, type StudioProject } from "./projects"
import { REPO_MESSAGES, type ProjectRepository, type RepoErrorCode, type RepoResult } from "./repository-types"

type Synced = { projectRevision: number; trackId: string | null; trackRevision: number; cues: CueSnapshot; meta: string }

const metaKey = (p: Pick<StudioProject, "title" | "language" | "media">) => JSON.stringify([p.title, p.language, p.media])

export function toRepoError<T>(error: unknown): RepoResult<T> {
  const fail = (code: RepoErrorCode, message = REPO_MESSAGES[code]): RepoResult<T> => ({ ok: false, error: { code, message } })
  if (!(error instanceof ApiError)) return fail("unknown")
  if (error.status === 401) return fail("unauthorized", error.message)
  if (error.status === 404) return fail("not-found")
  if (error.status === 409) return fail("conflict", error.code === "revision_conflict" ? REPO_MESSAGES.conflict : error.message)
  if (error.code === "network" || error.code === "offline") return fail("network", error.message)
  if (error.status === 422) return fail("unknown", error.message)
  return fail("unknown", error.message)
}

export function summaryFromApi(p: ApiProject, demoTitle?: (id: string) => string | undefined): ProjectSummary {
  return {
    id: p.id,
    title: p.title,
    updatedAt: Date.parse(p.updated_at),
    cueCount: p.cue_count,
    mediaLabel: mediaLabel(p.media, p.media.kind === "demo" ? demoTitle?.(p.media.id) : undefined),
    location: "cloud",
  }
}

export type RemoteProjectRepository = ProjectRepository & {
  /** Uploads a browser project to the account (idempotent: same id → same server project). */
  migrate(project: StudioProject): Promise<RepoResult<{ updatedAt: number }>>
  /** "Keep my version": re-reads the server revisions, then writes this project over them. */
  overwrite(project: StudioProject): Promise<RepoResult<{ updatedAt: number }>>
  /** Forgets cached revisions (after sign-out). */
  reset(): void
}

export function createRemoteRepository(api: ProjectsApi, demoTitle?: (id: string) => string | undefined): RemoteProjectRepository {
  const synced = new Map<string, Synced>()

  const remember = (detail: ApiProjectDetail) => {
    const project = toStudioProject(detail)
    synced.set(detail.id, {
      projectRevision: detail.revision,
      trackId: detail.primary_track?.id ?? null,
      trackRevision: detail.primary_track?.revision ?? 0,
      cues: snapshotCues(project.cues),
      meta: metaKey(project),
    })
    return project
  }

  const create = async (project: StudioProject, localId?: string) => {
    const detail = await api.create({
      id: project.id,
      title: project.title,
      language: project.language,
      media: project.media,
      cues: project.cues.map(toApiCue),
      ...(localId ? { local_id: localId } : {}),
    })
    remember(detail)
    return detail
  }

  /** Writes the difference between the last synced state and `project`; null when nothing changed. */
  const push = async (project: StudioProject): Promise<number | null> => {
    const state = synced.get(project.id)!
    let updatedAt: number | null = null
    const meta = metaKey(project)
    if (meta !== state.meta) {
      const res = await api.update(project.id, { base_revision: state.projectRevision, title: project.title, language: project.language, media: project.media })
      state.projectRevision = res.revision
      state.meta = meta
      updatedAt = Date.parse(res.updated_at)
    }
    const diff = diffCues(state.cues, project.cues)
    if (diff.kind !== "none") {
      if (!state.trackId) throw new ApiError(404, "not_found", REPO_MESSAGES["not-found"])
      const res = await api.saveCues(
        state.trackId,
        diff.kind === "replace"
          ? { mode: "replace", base_revision: state.trackRevision, cues: diff.cues.map(toApiCue) }
          : { mode: "patch", base_revision: state.trackRevision, upsert: diff.upsert.map(toApiCue), delete: diff.remove },
      )
      state.trackRevision = res.revision
      state.cues = snapshotCues(project.cues)
      updatedAt = Date.parse(res.updated_at)
    }
    return updatedAt
  }

  /** New projects are created (same id → the existing one comes back), then any difference is pushed. */
  const createOrPush = async (project: StudioProject, localId?: string) => {
    let updatedAt = Date.now()
    if (!synced.has(project.id)) updatedAt = Date.parse((await create(project, localId)).updated_at)
    return { updatedAt: (await push(project)) ?? updatedAt }
  }

  const run = async <T>(fn: () => Promise<T>): Promise<RepoResult<T>> => {
    try {
      return { ok: true, value: await fn() }
    } catch (error) {
      return toRepoError<T>(error)
    }
  }

  return {
    kind: "remote",

    list: () => run(async () => (await api.list()).items.map(p => summaryFromApi(p, demoTitle))),

    load: id => run(async () => remember(await api.get(id))),

    save: project => run(() => createOrPush(project)),

    remove: id =>
      run(async () => {
        try {
          await api.remove(id)
        } catch (error) {
          if (!(error instanceof ApiError && error.status === 404)) throw error
        }
        synced.delete(id)
      }),

    migrate: project => run(() => createOrPush(project, project.id)),

    overwrite: project =>
      run(async () => {
        const detail = await api.get(project.id)
        remember(detail)
        return { updatedAt: (await push(project)) ?? Date.parse(detail.updated_at) }
      }),

    reset: () => synced.clear(),
  }
}
