import { describe, expect, it, vi } from "vitest"
import { API_MESSAGES, ApiError, createApiClient, parseApiBaseUrl, type UploadTransport } from "./client"

const json = (status: number, body: unknown, headers: Record<string, string> = {}) =>
  new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "content-type": "application/json", ...headers } })

function setup(responses: (Response | Error)[], session: { csrf?: string | null; refreshed?: boolean } = {}) {
  const fetch = vi.fn(async () => {
    const next = responses.shift()
    if (!next) throw new Error("no more responses")
    if (next instanceof Error) throw next
    return next
  })
  let csrf = session.csrf === undefined ? "csrf-1" : session.csrf
  const auth = {
    getCsrfToken: vi.fn(async () => csrf),
    refreshSession: vi.fn(async () => {
      const ok = session.refreshed ?? true
      if (ok) csrf = "csrf-2"
      return ok
    }),
    signOutLocally: vi.fn(async () => undefined),
  }
  let online = true
  const client = createApiClient({ baseUrl: "https://api.test", auth, fetch: fetch as unknown as typeof globalThis.fetch, isOnline: () => online })
  return { client, fetch, auth, setOnline: (v: boolean) => (online = v) }
}

const headerOf = (fetch: ReturnType<typeof vi.fn>, call: number) => (fetch.mock.calls[call] as unknown as [string, RequestInit])[1].headers as Record<string, string>

describe("parseApiBaseUrl", () => {
  it("accepts http(s) URLs and trims trailing slashes", () => {
    expect(parseApiBaseUrl(" https://api.example.com/ ")).toBe("https://api.example.com")
    expect(parseApiBaseUrl("http://127.0.0.1:8000")).toBe("http://127.0.0.1:8000")
  })
  it("rejects empty or invalid values", () => {
    expect(parseApiBaseUrl(undefined)).toBeNull()
    expect(parseApiBaseUrl("")).toBeNull()
    expect(parseApiBaseUrl("not a url")).toBeNull()
    expect(parseApiBaseUrl("javascript:alert(1)")).toBeNull()
  })
})

describe("createApiClient", () => {
  it("sends cookies, JSON body and the CSRF token on writes; never an Authorization header", async () => {
    const { client, fetch } = setup([json(200, { ok: true })])
    await expect(client.request("/api/v1/me", { method: "PATCH", body: { display_name: "a" } })).resolves.toEqual({ ok: true })
    const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe("https://api.test/api/v1/me")
    expect(init.credentials).toBe("include")
    expect(init.body).toBe('{"display_name":"a"}')
    expect(headerOf(fetch, 0)["X-CSRF-Token"]).toBe("csrf-1")
    expect(headerOf(fetch, 0).Authorization).toBeUndefined()
    expect(init.signal).toBeInstanceOf(AbortSignal)
  })

  it("does not send the CSRF token on reads", async () => {
    const { client, fetch } = setup([json(200, { id: "me" })])
    await client.request("/api/v1/me")
    expect(headerOf(fetch, 0)["X-CSRF-Token"]).toBeUndefined()
  })

  it("fails clearly when the API is not configured", async () => {
    const client = createApiClient({ baseUrl: null, auth: { getCsrfToken: async () => "t", refreshSession: async () => true, signOutLocally: async () => {} } })
    expect(client.configured).toBe(false)
    await expect(client.request("/x")).rejects.toMatchObject({ code: "api_not_configured", message: API_MESSAGES.notConfigured })
  })

  it("requires a session for authenticated calls without hitting the network", async () => {
    const { client, fetch } = setup([], { csrf: null })
    await expect(client.request("/api/v1/me")).rejects.toMatchObject({ status: 401, code: "unauthorized" })
    expect(fetch).not.toHaveBeenCalled()
  })

  it("refreshes once on 401 and retries with the new CSRF token", async () => {
    const { client, fetch, auth } = setup([json(401, { error: { code: "token_expired", message: "x" } }), json(200, { id: "me" })])
    await expect(client.request("/api/v1/me", { method: "PATCH", body: {} })).resolves.toEqual({ id: "me" })
    expect(auth.refreshSession).toHaveBeenCalledTimes(1)
    expect(headerOf(fetch, 1)["X-CSRF-Token"]).toBe("csrf-2")
    expect(auth.signOutLocally).not.toHaveBeenCalled()
  })

  it("retries once when the CSRF token is stale", async () => {
    const { client, auth } = setup([json(403, { error: { code: "csrf_failed", message: "x" } }), json(200, { ok: 1 })])
    await expect(client.request("/api/v1/me", { method: "PATCH", body: {} })).resolves.toEqual({ ok: 1 })
    expect(auth.refreshSession).toHaveBeenCalledTimes(1)
  })

  it("does not retry other 403s", async () => {
    const { client, auth } = setup([json(403, { error: { code: "forbidden", message: "권한 없음" } })])
    await expect(client.request("/x", { method: "POST", body: {} })).rejects.toMatchObject({ status: 403, code: "forbidden" })
    expect(auth.refreshSession).not.toHaveBeenCalled()
  })

  it("signs out locally when the session cannot be refreshed", async () => {
    const { client, auth } = setup([json(401, { error: { code: "token_expired", message: "x" } })], { refreshed: false })
    await expect(client.request("/api/v1/me")).rejects.toMatchObject({ status: 401, code: "session_expired", message: API_MESSAGES.expired })
    expect(auth.signOutLocally).toHaveBeenCalledTimes(1)
  })

  it("signs out locally when the retried request is still unauthorized", async () => {
    const unauthorized = () => json(401, { error: { code: "invalid_token", message: "x" } })
    const { client, auth } = setup([unauthorized(), unauthorized()])
    await expect(client.request("/api/v1/me")).rejects.toMatchObject({ code: "session_expired" })
    expect(auth.signOutLocally).toHaveBeenCalledTimes(1)
  })

  it("reports timeouts separately", async () => {
    const { client } = setup([new DOMException("timed out", "TimeoutError")])
    await expect(client.request("/x")).rejects.toMatchObject({ code: "timeout", message: API_MESSAGES.timeout })
  })

  it("keeps the server's error code, message and request id", async () => {
    const { client } = setup([json(422, { error: { code: "confirmation_mismatch", message: "이메일이 달라요.", request_id: "req-1" } })])
    const error = await client.request("/api/v1/me", { method: "DELETE", body: {} }).catch(e => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status: 422, code: "confirmation_mismatch", message: "이메일이 달라요.", requestId: "req-1" })
  })

  it("maps non-JSON server errors to a generic message", async () => {
    const { client } = setup([new Response("<html>bad gateway</html>", { status: 502, headers: { "x-request-id": "gw-1" } })])
    await expect(client.request("/x")).rejects.toMatchObject({ status: 502, code: "server_error", message: API_MESSAGES.server, requestId: "gw-1" })
  })

  it("distinguishes offline from network failures", async () => {
    const offline = setup([])
    offline.setOnline(false)
    await expect(offline.client.request("/x")).rejects.toMatchObject({ code: "offline" })
    expect(offline.fetch).not.toHaveBeenCalled()

    const down = setup([new TypeError("Failed to fetch")])
    await expect(down.client.request("/x")).rejects.toMatchObject({ code: "network", message: API_MESSAGES.network })
  })

  it("returns undefined for 204", async () => {
    const { client } = setup([json(204, null)])
    await expect(client.request("/api/v1/me", { method: "DELETE", body: { confirm_email: "a@b.c", password: "p" } })).resolves.toBeUndefined()
  })

  it("uploads raw file bytes with their own content type and the CSRF token", async () => {
    const { client, fetch } = setup([json(201, { id: "m1" })])
    const file = new Blob([new Uint8Array([0x49, 0x44, 0x33])], { type: "audio/mpeg" })
    await client.request("/api/v1/projects/p/media?kind=audio&filename=a.mp3", { method: "POST", file })
    const [, init] = fetch.mock.calls[0] as unknown as [string, RequestInit]
    expect(init.body).toBe(file)
    expect(headerOf(fetch, 0)["Content-Type"]).toBe("audio/mpeg")
    expect(headerOf(fetch, 0)["X-CSRF-Token"]).toBe("csrf-1")
  })

  it("skips the session for public endpoints", async () => {
    const { client, fetch, auth } = setup([json(200, { status: "ok" })], { csrf: null })
    await client.request("/api/v1/health", { authenticated: false })
    expect(auth.getCsrfToken).not.toHaveBeenCalled()
    expect(fetch).toHaveBeenCalledTimes(1)
  })
})

describe("createApiClient.upload", () => {
  type Answer = { status: number; body: unknown } | Error
  function uploadSetup(answers: Answer[], refreshed = true) {
    let csrf = "csrf-1"
    const auth = {
      getCsrfToken: vi.fn(async () => csrf),
      refreshSession: vi.fn(async () => { if (refreshed) csrf = "csrf-2"; return refreshed }),
      signOutLocally: vi.fn(async () => undefined),
    }
    const transport = vi.fn(async (req: Parameters<UploadTransport>[0]) => {
      req.onProgress?.(5, 10)
      req.onProgress?.(10, 10)
      const next = answers.shift()
      if (!next) throw new Error("no more answers")
      if (next instanceof Error) throw next
      return { status: next.status, body: JSON.stringify(next.body), requestId: "req-1" }
    })
    const client = createApiClient({ baseUrl: "https://api.test", auth, fetch: vi.fn() as unknown as typeof fetch, upload: transport, isOnline: () => true })
    return { client, auth, transport }
  }
  const file = new Blob([new Uint8Array(10)], { type: "video/mp4" })

  it("sends the file with the CSRF token and reports real progress", async () => {
    const { client, transport } = uploadSetup([{ status: 201, body: { id: "m1" } }])
    const progress: number[] = []
    await expect(client.upload("/api/v1/projects/p/media?kind=video&filename=a.mp4", file, { onProgress: loaded => progress.push(loaded) })).resolves.toEqual({ id: "m1" })
    const req = transport.mock.calls[0][0]
    expect(req.url).toBe("https://api.test/api/v1/projects/p/media?kind=video&filename=a.mp4")
    expect(req.headers["X-CSRF-Token"]).toBe("csrf-1")
    expect(req.headers["Content-Type"]).toBe("video/mp4")
    expect(req.file).toBe(file)
    expect(progress).toEqual([5, 10])
  })

  it("refreshes the session once on 401 and retries", async () => {
    const { client, auth, transport } = uploadSetup([{ status: 401, body: { error: { code: "unauthorized", message: "x" } } }, { status: 201, body: { id: "m1" } }])
    await expect(client.upload("/u", file)).resolves.toEqual({ id: "m1" })
    expect(auth.refreshSession).toHaveBeenCalledTimes(1)
    expect(transport.mock.calls[1][0].headers["X-CSRF-Token"]).toBe("csrf-2")
  })

  it("signs out when the refresh fails", async () => {
    const { client, auth } = uploadSetup([{ status: 401, body: {} }], false)
    await expect(client.upload("/u", file)).rejects.toMatchObject({ code: "session_expired" })
    expect(auth.signOutLocally).toHaveBeenCalled()
  })

  it("normalizes server errors (e.g. consent) to ApiError", async () => {
    const { client } = uploadSetup([{ status: 403, body: { error: { code: "consent_outdated", message: "다시 동의", request_id: "r9" } } }])
    await expect(client.upload("/u", file)).rejects.toMatchObject({ status: 403, code: "consent_outdated", requestId: "r9" })
  })

  it("passes cancellation through as AbortError and network failures as ApiError", async () => {
    const aborted = uploadSetup([new DOMException("Upload aborted", "AbortError")])
    await expect(aborted.client.upload("/u", file)).rejects.toMatchObject({ name: "AbortError" })
    const broken = uploadSetup([new TypeError("Network error")])
    await expect(broken.client.upload("/u", file)).rejects.toMatchObject({ code: "network" })
  })
})
