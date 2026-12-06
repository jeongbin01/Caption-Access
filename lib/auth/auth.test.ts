import { afterEach, describe, expect, it, vi } from "vitest"
import { AuthServiceError, authErrorFromResponse, formatWait, safeNextPath, takeTokenFromHash, toAuthServiceError } from "./errors"
import { notConnectedAuth } from "./schema"

const res = (status: number, body?: unknown) => new Response(body === undefined ? "oops" : JSON.stringify(body), { status })

describe("authErrorFromResponse", () => {
  it("maps known API codes to fixed Korean messages", async () => {
    const error = await authErrorFromResponse(res(401, { error: { code: "invalid_credentials", message: "x" } }), "fallback")
    expect(error).toBeInstanceOf(AuthServiceError)
    expect(error.code).toBe("invalid_credentials")
    expect(error.message).toContain("올바르지 않아요")
    expect((await authErrorFromResponse(res(403, { error: { code: "email_not_verified" } }), "f")).message).toContain("이메일 인증")
  })

  it("uses the server message for other client errors, the fallback for server errors", async () => {
    expect((await authErrorFromResponse(res(422, { error: { code: "validation_error", message: "입력값을 확인해 주세요." } }), "f")).message).toBe("입력값을 확인해 주세요.")
    expect((await authErrorFromResponse(res(500, { error: { code: "internal_error", message: "내부" } }), "기본")).message).toBe("기본")
    expect((await authErrorFromResponse(res(502), "기본")).code).toBe("server_error")
    expect((await authErrorFromResponse(res(429), "기본")).message).toContain("요청이 너무 많아요")
  })
})

describe("toAuthServiceError", () => {
  it("treats fetch failures and timeouts as network problems", () => {
    expect(toAuthServiceError(new TypeError("Failed to fetch"), "f").code).toBe("network")
    expect(toAuthServiceError(new DOMException("t", "TimeoutError"), "f").code).toBe("timeout")
  })

  it("passes AuthServiceError through and falls back otherwise", () => {
    const known = new AuthServiceError("rate_limited", "많아요")
    expect(toAuthServiceError(known, "f")).toBe(known)
    expect(toAuthServiceError("weird", "기본 메시지")).toMatchObject({ code: "unknown", message: "기본 메시지" })
  })
})

describe("takeTokenFromHash", () => {
  afterEach(() => vi.unstubAllGlobals())

  function stubLocation(hash: string, search = "") {
    const replaceState = vi.fn()
    vi.stubGlobal("window", { location: { hash, pathname: "/auth/verify-email", search }, history: { replaceState } })
    return replaceState
  }

  const RID = "abcdefghijklmnopqrstuvwxyz_-0123456789"
  const CODE = "0b6f3c1e-2a4d-4c8e-9f10-1234567890ab"

  it("reads a Supabase redirect as rid.code and strips the query", () => {
    const replaceState = stubLocation("", `?rid=${RID}&code=${CODE}`)
    expect(takeTokenFromHash()).toBe(`${RID}.${CODE}`)
    expect(replaceState).toHaveBeenCalledWith(null, "", "/auth/verify-email")
  })

  it("treats a Supabase error redirect or a half link as no token", () => {
    const replaceState = stubLocation("#error=access_denied&error_code=otp_expired", `?rid=${RID}`)
    expect(takeTokenFromHash()).toBeNull()
    expect(replaceState).toHaveBeenCalledWith(null, "", "/auth/verify-email")
    stubLocation("", `?rid=${RID}&code=not-a-code`)
    expect(takeTokenFromHash()).toBeNull()
  })

  it("reads the token and strips it from the address bar", () => {
    const replaceState = stubLocation("#token=abcdefghijklmnopqrstuvwxyz_-0123456789")
    expect(takeTokenFromHash()).toBe("abcdefghijklmnopqrstuvwxyz_-0123456789")
    expect(replaceState).toHaveBeenCalledWith(null, "", "/auth/verify-email")
  })

  it("rejects missing or malformed tokens", () => {
    stubLocation("")
    expect(takeTokenFromHash()).toBeNull()
    stubLocation("#token=<script>")
    expect(takeTokenFromHash()).toBeNull()
  })
})

describe("safeNextPath", () => {
  it("allows only same-origin paths", () => {
    expect(safeNextPath("/studio/1")).toBe("/studio/1")
    expect(safeNextPath(null)).toBe("/dashboard")
    expect(safeNextPath("https://evil.example")).toBe("/dashboard")
    expect(safeNextPath("//evil.example")).toBe("/dashboard")
    expect(safeNextPath("/\\evil.example")).toBe("/dashboard")
  })
})

describe("notConnectedAuth", () => {
  it("never reports a successful sign-in", async () => {
    await expect(notConnectedAuth.signIn({ email: "a@b.co", password: "x" })).rejects.toMatchObject({ code: "not-connected" })
    await expect(notConnectedAuth.signUp({ name: "a", email: "a@b.co", password: "abc12345" })).rejects.toMatchObject({ code: "not-connected" })
    await expect(notConnectedAuth.getCsrfToken()).resolves.toBeNull()
    await expect(notConnectedAuth.refreshSession()).resolves.toBe(false)
  })
})

describe("rate-limit wait", () => {
  it("reads retry_after from the server and says how long to wait", async () => {
    const body = { error: { code: "rate_limited", message: "x", details: [{ retry_after: 42 }] } }
    const error = await authErrorFromResponse(new Response(JSON.stringify(body), { status: 429 }), "f")
    expect(error.retryAfter).toBe(42)
    expect(error.message).toBe("요청이 많아요. 42초 후에 다시 시도해 주세요.")
  })
  it("formats waits", () => {
    expect(formatWait(5)).toBe("5초")
    expect(formatWait(60)).toBe("1분")
    expect(formatWait(90)).toBe("1분 30초")
  })
})
