"use client"

/**
 * Email + password auth backed by the Caption Access API (`/api/v1/auth/*`).
 *
 * - The API sets HttpOnly cookies (access + refresh); this file never sees or stores a token.
 * - Only the session's CSRF token is kept, in memory, and sent as `X-CSRF-Token` on writes.
 * - After a reload the session is restored with GET /auth/session (or a refresh).
 * - Sign-in / sign-out in one tab is announced to the others with a BroadcastChannel.
 */
import { parseApiBaseUrl } from "@/lib/api/client"
import { CONSENT_VERSIONS } from "./consent"
import { AuthServiceError, authErrorFromResponse, toAuthServiceError } from "./errors"
import type { AuthProvider } from "./schema"

export type SessionUser = { id: string; email: string; name: string }
export type AuthState = { status: "loading" } | { status: "guest" } | { status: "signed-in"; user: SessionUser }

type SessionBody = {
  user: { id: string; email: string; display_name: string; email_verified: boolean }
  csrf_token: string
}

const baseUrl = parseApiBaseUrl(process.env.NEXT_PUBLIC_API_URL)
const TIMEOUT_MS = 15_000

let state: AuthState = { status: "loading" }
let csrfToken: string | null = null
let loading: Promise<void> | null = null
let refreshing: Promise<boolean> | null = null
const listeners = new Set<(next: AuthState) => void>()
let channel: BroadcastChannel | null = null

function emit(next: AuthState) {
  state = next
  listeners.forEach(fn => fn(next))
}

function setSession(body: SessionBody) {
  csrfToken = body.csrf_token
  const { id, email, display_name } = body.user
  const same = state.status === "signed-in" && state.user.id === id && state.user.email === email && state.user.name === display_name
  if (!same) emit({ status: "signed-in", user: { id, email, name: display_name || email } })
}

function setGuest() {
  csrfToken = null
  if (state.status !== "guest") emit({ status: "guest" })
}

function announce() {
  channel?.postMessage("changed")
}

function call(path: string, init: { method?: string; body?: unknown; csrf?: boolean } = {}) {
  const headers: Record<string, string> = { Accept: "application/json" }
  if (init.body !== undefined) headers["Content-Type"] = "application/json"
  if (init.csrf && csrfToken) headers["X-CSRF-Token"] = csrfToken
  return fetch(`${baseUrl}${path}`, {
    method: init.method ?? "POST",
    headers,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
    credentials: "include",
    cache: "no-store",
    signal: AbortSignal.timeout(TIMEOUT_MS),
  })
}

async function expectOk(res: Response, fallback: string) {
  if (!res.ok) throw await authErrorFromResponse(res, fallback)
}

async function load(): Promise<void> {
  if (!baseUrl) return setGuest()
  try {
    const res = await call("/api/v1/auth/session", { method: "GET" })
    if (res.ok) return setSession((await res.json()) as SessionBody)
    if (res.status === 401 && (await refreshSession())) return
    setGuest()
  } catch {
    setGuest() // offline / API down: behave as a guest, nothing is written to the server
  }
}

function ensureLoaded(): Promise<void> {
  if (typeof window === "undefined") return Promise.resolve()
  if (!channel && typeof BroadcastChannel !== "undefined") {
    channel = new BroadcastChannel("caption-access-auth")
    channel.onmessage = () => {
      loading = load()
    }
  }
  loading ??= load()
  return loading
}

async function refreshOnce(): Promise<boolean> {
  const res = await call("/api/v1/auth/refresh")
  if (res.ok) {
    setSession((await res.json()) as SessionBody)
    return true
  }
  const code = ((await res.json().catch(() => null)) as { error?: { code?: string } } | null)?.error?.code
  if (code === "refresh_superseded") {
    // Another tab rotated the cookie a moment ago; the browser already holds the new one.
    const again = await call("/api/v1/auth/session", { method: "GET" })
    if (again.ok) {
      setSession((await again.json()) as SessionBody)
      return true
    }
  }
  setGuest()
  return false
}

function refreshSession(): Promise<boolean> {
  if (!baseUrl) return Promise.resolve(false)
  refreshing ??= refreshOnce().finally(() => {
    refreshing = null
  })
  return refreshing
}

/** Current auth state for React (`useAuthUser`) and plain code (`currentUserId`). */
export const authStore = {
  get: () => state,
  ready: ensureLoaded,
  subscribe(fn: (next: AuthState) => void) {
    void ensureLoaded()
    listeners.add(fn)
    return () => {
      listeners.delete(fn)
    }
  },
}

async function run<T>(fallback: string, task: () => Promise<T>): Promise<T> {
  try {
    return await task()
  } catch (error) {
    throw toAuthServiceError(error, fallback)
  }
}

export const apiAuth: AuthProvider = {
  connected: true,

  signIn: ({ email, password }) =>
    run("로그인하지 못했어요. 잠시 후 다시 시도해 주세요.", async () => {
      const res = await call("/api/v1/auth/login", { body: { email, password } })
      await expectOk(res, "로그인하지 못했어요. 잠시 후 다시 시도해 주세요.")
      setSession((await res.json()) as SessionBody)
      loading = Promise.resolve()
      announce()
    }),

  signUp: ({ name, email, password }) =>
    run("가입하지 못했어요. 잠시 후 다시 시도해 주세요.", async () => {
      const res = await call("/api/v1/auth/register", {
        body: { email, password, display_name: name, terms_version: CONSENT_VERSIONS.terms, privacy_version: CONSENT_VERSIONS.privacy },
      })
      await expectOk(res, "가입하지 못했어요. 잠시 후 다시 시도해 주세요.")
      // Same answer for new and already-registered addresses (no enumeration).
      return { status: "confirm-email" as const }
    }),

  signOut: () =>
    run("로그아웃하지 못했어요. 다시 시도해 주세요.", async () => {
      const res = await call("/api/v1/auth/logout")
      await expectOk(res, "로그아웃하지 못했어요. 다시 시도해 주세요.")
      setGuest()
      announce()
    }),

  requestPasswordReset: email =>
    run("재설정 메일을 보내지 못했어요. 잠시 후 다시 시도해 주세요.", async () => {
      const res = await call("/api/v1/auth/forgot-password", { body: { email } })
      await expectOk(res, "재설정 메일을 보내지 못했어요. 잠시 후 다시 시도해 주세요.")
    }),

  resetPassword: (token, password) =>
    run("비밀번호를 바꾸지 못했어요. 재설정 링크를 다시 받아 주세요.", async () => {
      const res = await call("/api/v1/auth/reset-password", { body: { token, password } })
      await expectOk(res, "비밀번호를 바꾸지 못했어요. 재설정 링크를 다시 받아 주세요.")
      setGuest() // every session was signed out on the server
      announce()
    }),

  verifyEmail: token =>
    run("이메일을 인증하지 못했어요. 잠시 후 다시 시도해 주세요.", async () => {
      const res = await call("/api/v1/auth/verify-email", { body: { token } })
      await expectOk(res, "이메일을 인증하지 못했어요. 잠시 후 다시 시도해 주세요.")
    }),

  resendVerification: email =>
    run("인증 메일을 보내지 못했어요. 잠시 후 다시 시도해 주세요.", async () => {
      const res = await call("/api/v1/auth/resend-verification", { body: { email } })
      await expectOk(res, "인증 메일을 보내지 못했어요. 잠시 후 다시 시도해 주세요.")
    }),

  async getCsrfToken() {
    await ensureLoaded()
    return csrfToken
  },

  refreshSession: () =>
    refreshSession().catch(error => {
      throw toAuthServiceError(error, "세션을 갱신하지 못했어요.")
    }),

  async signOutLocally() {
    setGuest()
    announce()
    // Best effort: also drop the (already rejected) cookies.
    if (baseUrl) await call("/api/v1/auth/logout").catch(() => undefined)
  },
}

export { AuthServiceError }
