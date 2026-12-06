/** Turns API / network failures into short Korean messages for the auth forms. */

export class AuthServiceError extends Error {
  constructor(readonly code: string, message: string, readonly retryAfter: number | null = null) {
    super(message)
  }
}

const MESSAGES: Record<string, string> = {
  invalid_credentials: "이메일 또는 비밀번호가 올바르지 않아요.",
  email_not_verified: "이메일 인증을 마친 뒤 로그인해 주세요. 받은 편지함을 확인해 보세요.",
  invalid_or_expired_token: "링크가 만료되었거나 이미 사용되었어요. 다시 요청해 주세요.",
  rate_limited: "요청이 너무 많아요. 잠시 후 다시 시도해 주세요.",
  outdated_document: "약관이 새로 바뀌었어요. 화면을 새로 고친 뒤 다시 확인해 주세요.",
  auth_not_configured: "로그인 서비스가 아직 연결되지 않았어요.",
  forbidden_origin: "허용되지 않은 주소에서 접속했어요. 서비스 주소로 다시 접속해 주세요.",
}

const NETWORK = "네트워크에 연결할 수 없어요. 인터넷 연결을 확인하고 다시 시도해 주세요."
const TIMEOUT = "서버 응답이 늦어요. 잠시 후 다시 시도해 주세요."

type ErrorBody = { error?: { code?: string; message?: string; details?: { retry_after?: number }[] } }

/** "1분 30초" style wait for rate-limit messages. */
export function formatWait(seconds: number) {
  const s = Math.max(1, Math.ceil(seconds))
  const m = Math.floor(s / 60)
  return m ? `${m}분${s % 60 ? ` ${s % 60}초` : ""}` : `${s}초`
}

/** Builds the error for a failed auth response. The server's Korean message wins when present. */
export async function authErrorFromResponse(res: Response, fallback: string): Promise<AuthServiceError> {
  let body: ErrorBody | null = null
  try {
    body = (await res.json()) as ErrorBody
  } catch {
    // non-JSON (proxy / gateway)
  }
  const code = body?.error?.code ?? (res.status === 429 ? "rate_limited" : res.status >= 500 ? "server_error" : "unknown")
  const header = Number(res.headers.get("retry-after"))
  const retryAfter = body?.error?.details?.find(d => typeof d.retry_after === "number")?.retry_after ?? (header > 0 ? header : null)
  if (code === "rate_limited" && retryAfter) return new AuthServiceError(code, `요청이 많아요. ${formatWait(retryAfter)} 후에 다시 시도해 주세요.`, retryAfter)
  const message = MESSAGES[code] ?? (res.status < 500 ? body?.error?.message : undefined) ?? fallback
  return new AuthServiceError(code, message)
}

export function toAuthServiceError(error: unknown, fallback: string): AuthServiceError {
  if (error instanceof AuthServiceError) return error
  if (error instanceof DOMException && error.name === "TimeoutError") return new AuthServiceError("timeout", TIMEOUT)
  if (error instanceof TypeError) return new AuthServiceError("network", NETWORK)
  return new AuthServiceError("unknown", fallback)
}

/** Only same-origin paths are allowed after login / email confirmation (no open redirects). */
export function safeNextPath(next: string | null | undefined, fallback = "/dashboard") {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return fallback
  return next
}

const OUR_TOKEN = /^[A-Za-z0-9_-]{20,128}$/
const SUPABASE_CODE = /^[0-9a-fA-F-]{36}$/

/**
 * Reads the one-time token of an emailed link and removes it from the address bar, so it
 * doesn't stay in history, screenshots or bookmarks.
 * - our own email: `#token=…`
 * - Supabase email (AUTH_EMAIL_PROVIDER=supabase): Supabase redirects to `?rid=…&code=…`,
 *   returned as `rid.code` for the API to check with Supabase. An expired or used Supabase link
 *   comes back with `error_code` instead, and gives null.
 */
export function takeTokenFromHash(): string | null {
  if (typeof window === "undefined") return null
  const hash = new URLSearchParams(window.location.hash.slice(1))
  const query = new URLSearchParams(window.location.search)
  const token = hash.get("token")
  const rid = query.get("rid")
  const code = query.get("code")
  const supabase = query.has("rid") || query.has("code") || query.has("error_code") || hash.has("error_code")
  if (token || supabase) window.history.replaceState(null, "", window.location.pathname)
  if (token) return OUR_TOKEN.test(token) ? token : null
  if (rid && code && OUR_TOKEN.test(rid) && SUPABASE_CODE.test(code)) return `${rid}.${code}`
  return null
}
