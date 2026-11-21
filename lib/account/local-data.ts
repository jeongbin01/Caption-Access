/**
 * Everything Caption Access keeps in this browser lives under the `ca:v1:` prefix.
 * Used by the account page to export or erase local data.
 */
export const APP_KEY_PREFIX = "ca:v1:"

type KeyStore = Pick<Storage, "length" | "key" | "getItem" | "removeItem">

export function appKeys(store: KeyStore): string[] {
  const keys: string[] = []
  for (let i = 0; i < store.length; i++) {
    const key = store.key(i)
    if (key?.startsWith(APP_KEY_PREFIX)) keys.push(key)
  }
  return keys.sort()
}

export function summarizeAppData(store: KeyStore) {
  const keys = appKeys(store)
  const bytes = keys.reduce((sum, key) => sum + key.length + (store.getItem(key)?.length ?? 0), 0) * 2 // UTF-16
  const projects = keys.filter(key => key.startsWith(`${APP_KEY_PREFIX}project:`)).length
  return { keys: keys.length, bytes, projects }
}

/** JSON backup. Values stay as stored strings so a future import can validate them with the same schemas. */
export function exportAppData(store: KeyStore, now = new Date()) {
  const data = Object.fromEntries(appKeys(store).map(key => [key, store.getItem(key)]))
  return JSON.stringify({ app: "caption-access", version: 1, exportedAt: now.toISOString(), data }, null, 2)
}

export function clearAppData(store: KeyStore) {
  const keys = appKeys(store)
  keys.forEach(key => store.removeItem(key))
  return keys.length
}

export function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}
