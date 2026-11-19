/**
 * Hands a just-picked local video file from the "new project" screen to the editor
 * within the same tab (files cannot be stored; they are only kept in memory).
 */
const pending = new Map<string, File>()

export const setPendingMedia = (projectId: string, file: File) => pending.set(projectId, file)

/** Reads without removing (safe under React StrictMode double-invocation). */
export const peekPendingMedia = (projectId: string) => pending.get(projectId)
export const clearPendingMedia = (projectId: string) => pending.delete(projectId)
