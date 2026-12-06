/**
 * Client for the Caption Access backend (`NEXT_PUBLIC_API_URL`).
 *
 * - The session is in HttpOnly cookies (`credentials: "include"`); no token is read or stored here.
 * - POST/PUT/PATCH/DELETE carry the session's CSRF token as `X-CSRF-Token`.
 * - On 401 (or a stale CSRF token) it refreshes the session once and retries; if that fails
 *   the local session is ended so the UI shows the signed-out state instead of failing silently.
 * - Requests time out after 15 seconds.
 * - Errors are normalized to `ApiError` with the server's code, message and request ID.
 */
import type { AuthProvider } from "@/lib/auth/schema"

export type ApiErrorBody = { error?: { code?: string; message?: string; request_id?: string | null; details?: unknown } }

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly requestId: string | null = null,
    readonly details?: unknown,
  ) {
    super(message)
    this.name = "ApiError"
  }
}

export const API_MESSAGES = {
  notConfigured: "서버가 아직 연결되지 않았어요.",
  offline: "오프라인 상태예요. 인터넷에 연결한 뒤 다시 시도해 주세요.",
  network: "서버에 연결할 수 없어요. 잠시 후 다시 시도해 주세요.",
  unauthorized: "로그인이 필요해요.",
  expired: "로그인이 만료되었어요. 다시 로그인해 주세요.",
  server: "일시적인 오류가 발생했어요. 잠시 후 다시 시도해 주세요.",
  timeout: "서버 응답이 늦어요. 잠시 후 다시 시도해 주세요.",
} as const

type SessionSource = Pick<AuthProvider, "getCsrfToken" | "refreshSession" | "signOutLocally">

/** One raw upload attempt. Resolves with whatever the server answered; rejects only on transport failure. */
export type UploadTransport = (request: {
  url: string
  file: Blob
  headers: Record<string, string>
  signal?: AbortSignal
  timeoutMs: number
  onProgress?: (loaded: number, total: number) => void
}) => Promise<{ status: number; body: string; requestId: string | null }>

export type ApiClientOptions = {
  baseUrl: string | null
  auth: SessionSource
  fetch?: typeof fetch
  /** File uploads with progress events; defaults to XMLHttpRequest (fetch has no upload progress). */
  upload?: UploadTransport
  isOnline?: () => boolean
  timeoutMs?: number
}

export type UploadOptions = {
  contentType?: string
  signal?: AbortSignal
  timeoutMs?: number
  /** Bytes actually sent so far, from the browser's upload progress events. */
  onProgress?: (loaded: number, total: number) => void
}

/** XMLHttpRequest transport: real upload progress, abort and timeout, cookies included. */
export const xhrUpload: UploadTransport = ({ url, file, headers, signal, timeoutMs, onProgress }) =>
  new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new DOMException("Upload aborted", "AbortError"))
    const xhr = new XMLHttpRequest()
    xhr.open("POST", url)
    xhr.withCredentials = true
    xhr.timeout = timeoutMs
    Object.entries(headers).forEach(([name, value]) => xhr.setRequestHeader(name, value))
    const onAbort = () => xhr.abort()
    signal?.addEventListener("abort", onAbort, { once: true })
    const done = () => signal?.removeEventListener("abort", onAbort)
    if (onProgress) xhr.upload.onprogress = event => onProgress(event.loaded, event.lengthComputable ? event.total : file.size)
    xhr.onload = () => {
      done()
      resolve({ status: xhr.status, body: xhr.responseText, requestId: xhr.getResponseHeader("x-request-id") })
    }
    xhr.onerror = () => { done(); reject(new TypeError("Network error")) }
    xhr.ontimeout = () => { done(); reject(new DOMException("Upload timed out", "TimeoutError")) }
    xhr.onabort = () => { done(); reject(new DOMException("Upload aborted", "AbortError")) }
    xhr.send(file)
  })

const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"])

export type RequestOptions = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE"
  body?: unknown
  /** Raw bytes (file upload) sent as-is with `contentType`, instead of a JSON body. */
  file?: Blob
  contentType?: string
  signal?: AbortSignal
  authenticated?: boolean
  timeoutMs?: number
}

export function parseApiBaseUrl(raw: string | undefined): string | null {
  const value = raw?.trim().replace(/\/+$/, "")
  if (!value) return null
  try {
    const url = new URL(value)
    return url.protocol === "https:" || url.protocol === "http:" ? value : null
  } catch {
    return null
  }
}

function errorFrom(status: number, body: ApiErrorBody | null, headerRequestId: string | null): ApiError {
  const error = body?.error
  const requestId = error?.request_id ?? headerRequestId
  if (error?.code && error.message) return new ApiError(status, error.code, error.message, requestId, error.details)
  return new ApiError(status, status >= 500 ? "server_error" : "http_error", API_MESSAGES.server, requestId)
}

function parseJson<T>(text: string): T | null {
  try {
    return JSON.parse(text) as T
  } catch {
    return null // non-JSON error (proxy, gateway)
  }
}

async function toApiError(res: Response): Promise<ApiError> {
  let body: ApiErrorBody | null = null
  try {
    body = (await res.json()) as ApiErrorBody
  } catch {
    // non-JSON error (proxy, gateway)
  }
  return errorFrom(res.status, body, res.headers.get("x-request-id"))
}

async function errorCode(res: Response): Promise<string | undefined> {
  try {
    return ((await res.clone().json()) as ApiErrorBody).error?.code
  } catch {
    return undefined
  }
}

export function createApiClient({
  baseUrl,
  auth,
  fetch: fetchImpl = globalThis.fetch.bind(globalThis),
  upload: uploadImpl = xhrUpload,
  isOnline = () => typeof navigator === "undefined" || navigator.onLine !== false,
  timeoutMs = 15_000,
}: ApiClientOptions) {
  const send = (path: string, init: RequestOptions, csrf: string | null) => {
    const method = init.method ?? "GET"
    const headers: Record<string, string> = { Accept: "application/json" }
    if (init.file) headers["Content-Type"] = init.contentType || init.file.type || "application/octet-stream"
    else if (init.body !== undefined) headers["Content-Type"] = "application/json"
    if (csrf && UNSAFE.has(method)) headers["X-CSRF-Token"] = csrf
    const timeout = AbortSignal.timeout(init.timeoutMs ?? timeoutMs)
    return fetchImpl(`${baseUrl}${path}`, {
      method,
      headers,
      body: init.file ?? (init.body === undefined ? undefined : JSON.stringify(init.body)),
      signal: init.signal ? AbortSignal.any([init.signal, timeout]) : timeout,
      credentials: "include", // the session is the HttpOnly cookie
      cache: "no-store",
    })
  }

  const needsRetry = async (res: Response) => res.status === 401 || (res.status === 403 && (await errorCode(res)) === "csrf_failed")

  const transportError = (error: unknown): never => {
    if (error instanceof ApiError) throw error
    if (error instanceof DOMException && error.name === "TimeoutError") throw new ApiError(0, "timeout", API_MESSAGES.timeout)
    if (error instanceof DOMException && error.name === "AbortError") throw error
    throw new ApiError(0, isOnline() ? "network" : "offline", isOnline() ? API_MESSAGES.network : API_MESSAGES.offline)
  }

  return {
    configured: baseUrl !== null,

    async request<T>(path: string, init: RequestOptions = {}): Promise<T> {
      if (!baseUrl) throw new ApiError(0, "api_not_configured", API_MESSAGES.notConfigured)
      if (!isOnline()) throw new ApiError(0, "offline", API_MESSAGES.offline)
      const authenticated = init.authenticated ?? true

      let csrf: string | null = null
      if (authenticated) {
        csrf = await auth.getCsrfToken()
        if (!csrf) throw new ApiError(401, "unauthorized", API_MESSAGES.unauthorized)
      }

      let res: Response
      try {
        res = await send(path, init, csrf)
        if (authenticated && (await needsRetry(res))) {
          const refreshed = await auth.refreshSession()
          if (!refreshed) {
            await auth.signOutLocally()
            throw new ApiError(401, "session_expired", API_MESSAGES.expired)
          }
          res = await send(path, init, await auth.getCsrfToken())
          if (res.status === 401) {
            await auth.signOutLocally()
            throw new ApiError(401, "session_expired", API_MESSAGES.expired, res.headers.get("x-request-id"))
          }
        }
      } catch (error) {
        return transportError(error)
      }

      if (!res.ok) throw await toApiError(res)
      if (res.status === 204) return undefined as T
      return (await res.json()) as T
    },

    /**
     * Sends a file as the raw request body (POST) with real progress. Same session rules as
     * `request`: CSRF header, one refresh-and-retry on 401 / stale CSRF, sign-out if that fails.
     * Cancel with `signal` (rejects with an AbortError DOMException).
     */
    async upload<T>(path: string, file: Blob, init: UploadOptions = {}): Promise<T> {
      if (!baseUrl) throw new ApiError(0, "api_not_configured", API_MESSAGES.notConfigured)
      if (!isOnline()) throw new ApiError(0, "offline", API_MESSAGES.offline)
      const attempt = (csrf: string) =>
        uploadImpl({
          url: `${baseUrl}${path}`,
          file,
          headers: { Accept: "application/json", "Content-Type": init.contentType || file.type || "application/octet-stream", "X-CSRF-Token": csrf },
          signal: init.signal,
          timeoutMs: init.timeoutMs ?? 30 * 60 * 1000,
          onProgress: init.onProgress,
        })
      const csrf = await auth.getCsrfToken()
      if (!csrf) throw new ApiError(401, "unauthorized", API_MESSAGES.unauthorized)

      let res: Awaited<ReturnType<UploadTransport>>
      try {
        res = await attempt(csrf)
        const stale = res.status === 401 || (res.status === 403 && parseJson<ApiErrorBody>(res.body)?.error?.code === "csrf_failed")
        if (stale) {
          const next = (await auth.refreshSession()) ? await auth.getCsrfToken() : null
          if (!next) {
            await auth.signOutLocally()
            throw new ApiError(401, "session_expired", API_MESSAGES.expired)
          }
          init.onProgress?.(0, file.size)
          res = await attempt(next)
          if (res.status === 401) {
            await auth.signOutLocally()
            throw new ApiError(401, "session_expired", API_MESSAGES.expired, res.requestId)
          }
        }
      } catch (error) {
        return transportError(error)
      }
      if (res.status < 200 || res.status >= 300) throw errorFrom(res.status, parseJson<ApiErrorBody>(res.body), res.requestId)
      return parseJson<T>(res.body) as T
    },
  }
}

export type ApiClient = ReturnType<typeof createApiClient>

export const isUnauthorized = (error: unknown) => error instanceof ApiError && error.status === 401
