/**
 * Scenario E: self-hosted accounts from the browser (STEP 09). Sign-up with validation, the
 * verification and reset emails as written by the isolated API (outbox in the E2E container),
 * session restore and token rotation, logout, password reset ending other sessions, profile
 * edit and account deletion. The addresses use the e2e-ai-pw- prefix, so teardown removes them.
 */
import { execFileSync } from "node:child_process"
import { expect, test, type Browser, type BrowserContext, type Page } from "@playwright/test"
import { toast, watch } from "./helpers"

type Mail = { subject: string; text: string; html: string }

const OUTBOX = `
import email, json, pathlib, sys
from email import policy
out = []
for p in sorted(pathlib.Path("/tmp/e2e-outbox").glob("*.eml"), key=lambda p: p.stat().st_mtime_ns):
    m = email.message_from_bytes(p.read_bytes(), policy=policy.default)
    if m["To"] and m["To"].strip().lower() == sys.argv[1]:
        out.append({"subject": str(m["Subject"]), "text": m.get_body(("plain",)).get_content(),
                    "html": m.get_body(("html",)).get_content()})
print(json.dumps(out))
`
const mails = (to: string): Mail[] =>
  JSON.parse(execFileSync("docker", ["exec", "ca-pw", "python", "-c", OUTBOX, to.toLowerCase()], { encoding: "utf8" }))

/** Waits for the n-th email to an address and returns it with its token link checked. */
async function mailAt(to: string, n: number, subject: string, path: string) {
  await expect.poll(() => mails(to).length, { timeout: 20_000 }).toBeGreaterThan(n)
  const mail = mails(to)[n]
  expect(mail.subject).toBe(subject)
  const link = new RegExp(`https?://[^\\s"<>]+${path}#token=[A-Za-z0-9_-]+`).exec(mail.text)?.[0] ?? ""
  // The link uses APP_BASE_URL (the test frontend), never the request's host, and both bodies carry it.
  expect(link.startsWith("http://localhost:3100" + path + "#token=")).toBe(true)
  expect(mail.html).toContain(link)
  return { ...mail, link }
}

const SUBJECT = {
  verify: "[Caption Access] 이메일 주소를 인증해 주세요",
  resend: "[Caption Access] 인증 메일을 다시 보내 드려요",
  already: "[Caption Access] 이미 가입된 이메일이에요",
  reset: "[Caption Access] 비밀번호 재설정 안내",
  changed: "[Caption Access] 비밀번호가 변경되었어요",
  deleted: "[Caption Access] 회원 탈퇴가 완료되었어요",
}
const EMAIL = `e2e-ai-pw-auth-${Date.now().toString(36)}@example.com`
const FIRST = "first-pass-2468"
const SECOND = "second-pass-1357"
const WRONG_LOGIN = "이메일 또는 비밀번호가 올바르지 않아요."
const API = `${process.env.E2E_API_URL ?? "http://localhost:8002"}/api/v1`

async function signIn(page: Page, email: string, password: string) {
  await page.goto("/login")
  await page.getByLabel("이메일").fill(email)
  await page.getByLabel("비밀번호", { exact: true }).fill(password)
  await page.getByRole("button", { name: "로그인", exact: true }).click()
}

async function freshPage(browser: Browser) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 860 }, locale: "ko-KR" })
  return { context, page: await context.newPage() }
}

test.describe.serial("accounts and email", () => {
  let context: BrowserContext
  let page: Page
  let log: string[]

  test.beforeAll(async ({ browser }) => {
    ;({ context, page } = await freshPage(browser))
    log = watch(page)
  })
  test.afterAll(async () => {
    console.log(`console/network log (${log.length}):\n${log.join("\n")}`)
    await context.close()
  })

  test("sign-up validation, verification email, resend and link reuse", async () => {
    await page.goto("/signup")
    const submit = page.getByRole("button", { name: "가입하기" })
    await submit.click()
    await expect(page.getByLabel("이메일")).toHaveAttribute("aria-invalid", "true")
    await expect(page.getByRole("checkbox")).toHaveAttribute("aria-invalid", "true")
    await page.getByLabel("이름").fill("인증 점검")
    await page.getByLabel("이메일").fill("not-an-email")
    await page.getByLabel("비밀번호", { exact: true }).fill("short")
    await page.getByLabel("비밀번호 확인", { exact: true }).fill("different")
    await submit.click()
    for (const field of ["이메일", "비밀번호 확인"]) await expect(page.getByLabel(field, { exact: true })).toHaveAttribute("aria-invalid", "true")
    await expect(page.getByLabel("비밀번호", { exact: true })).toHaveAttribute("aria-invalid", "true")
    expect(mails(EMAIL)).toHaveLength(0)

    await page.getByLabel("이메일").fill(EMAIL)
    await page.getByLabel("비밀번호", { exact: true }).fill(FIRST)
    await page.getByLabel("비밀번호 확인", { exact: true }).fill(FIRST)
    await page.getByRole("checkbox").check()
    await submit.click()
    await expect(page.getByRole("status").filter({ hasText: "인증 메일을 보냈어요" })).toBeVisible()
    const first = await mailAt(EMAIL, 0, SUBJECT.verify, "/auth/verify-email")
    expect(first.text).toContain("24시간")
    expect(first.text).toContain("직접 가입하지 않았다면")

    // Not verified yet: login is refused with a resend button.
    await signIn(page, EMAIL, FIRST)
    await expect(page.getByText("이메일 인증을 마친 뒤 로그인해 주세요.")).toBeVisible()
    await page.getByRole("button", { name: "인증 메일 다시 받기" }).click()
    await expect(page.getByText("인증 메일을 다시 보냈어요. 이전에 받은 링크는 더 이상 쓸 수 없어요.")).toBeVisible()
    const second = await mailAt(EMAIL, 1, SUBJECT.resend, "/auth/verify-email")

    const expired = page.getByRole("alert").filter({ hasText: "만료되었거나 이미 사용되었어요" })
    await page.goto(first.link)
    await expect(expired).toBeVisible()
    // The newer link opened in the same tab (only the #hash changes) is read and confirmed.
    await page.goto(second.link)
    await expect(page.getByRole("status").filter({ hasText: "이메일 인증을 마쳤어요" })).toBeVisible()
    await expect(expired).toBeHidden()
    expect(new URL(page.url()).hash).toBe("") // the token is wiped from the address bar
    // Opening it again from the email (a new page load) is refused by the server.
    await page.goto("about:blank")
    await page.goto(second.link)
    await expect(page.getByRole("alert").filter({ hasText: "만료되었거나 이미 사용되었어요" })).toBeVisible()
    await page.goto("/auth/verify-email#token=not-a-real-token")
    await expect(page.getByRole("alert").filter({ hasText: "만료되었거나 이미 사용되었어요" })).toBeVisible()

    // Signing up again with the same address looks the same; the owner gets a notice instead.
    await page.goto("/signup")
    await page.getByLabel("이름").fill("중복")
    await page.getByLabel("이메일").fill(EMAIL)
    await page.getByLabel("비밀번호", { exact: true }).fill("another-pass-99")
    await page.getByLabel("비밀번호 확인", { exact: true }).fill("another-pass-99")
    await page.getByRole("checkbox").check()
    await page.getByRole("button", { name: "가입하기" }).click()
    await expect(page.getByRole("status").filter({ hasText: "인증 메일을 보냈어요" })).toBeVisible()
    await expect.poll(() => mails(EMAIL).map(m => m.subject)).toContain(SUBJECT.already)
  })

  test("login errors, session restore with token rotation, logout", async ({ browser }) => {
    await signIn(page, EMAIL, "wrong-pass-000")
    await expect(page.getByText(WRONG_LOGIN)).toBeVisible()
    await signIn(page, `e2e-ai-pw-nobody-${Date.now()}@example.com`, FIRST)
    await expect(page.getByText(WRONG_LOGIN)).toBeVisible() // same message: no account enumeration

    await signIn(page, EMAIL, FIRST)
    await page.waitForURL("**/dashboard")
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("반가워요, 인증 점검님") // not "게스트"
    const cookies = await context.cookies()
    const access = cookies.find(c => c.name === "ca_access")
    const refresh = cookies.find(c => c.name === "ca_refresh")
    expect(access?.httpOnly && refresh?.httpOnly).toBe(true)
    expect(refresh?.path).toBe("/api/v1/auth")

    await page.reload()
    await page.goto("/account")
    await expect(page.getByText("로그인됨")).toBeVisible()

    // An expired access token (cookie gone) is renewed from the refresh token, which rotates.
    await context.clearCookies({ name: "ca_access" })
    await page.reload()
    await expect(page.getByText("로그인됨")).toBeVisible()
    const rotated = (await context.cookies()).find(c => c.name === "ca_refresh")
    expect(rotated?.value && rotated.value !== refresh?.value).toBe(true)

    const signedInCookies = await context.cookies()
    // Wait for the server's answer: navigating at once would abort the request in the browser.
    await Promise.all([
      page.waitForResponse(r => r.url().endsWith("/api/v1/auth/logout") && r.status() === 204),
      page.getByRole("main").getByRole("button", { name: "로그아웃" }).click(),
    ])
    await page.goto("/account")
    await expect(page.getByText("게스트로 이용 중이에요.", { exact: false })).toBeVisible()
    expect((await context.cookies()).some(c => c.name === "ca_access" || c.name === "ca_refresh")).toBe(false)
    // The server ended the session: copies of the old cookies no longer work.
    const replay = await browser.newContext()
    await replay.addCookies(signedInCookies)
    expect((await replay.request.get(`${API}/auth/session`)).status()).toBe(401)
    await replay.close()
  })

  test("password reset ends every session and the link works once", async ({ browser }) => {
    const other = await freshPage(browser)
    await signIn(other.page, EMAIL, FIRST)
    await other.page.waitForURL("**/dashboard")

    const before = mails(EMAIL).length
    await page.goto("/reset-password")
    await page.getByLabel("가입한 이메일").fill(EMAIL)
    await page.getByRole("button", { name: "재설정 링크 받기" }).click()
    await expect(page.getByRole("status").filter({ hasText: "재설정 링크를 보냈어요" })).toBeVisible()
    const reset = await mailAt(EMAIL, before, SUBJECT.reset, "/reset-password/update")
    expect(reset.text).toContain("30분")

    await page.goto(reset.link)
    await page.getByLabel("새 비밀번호", { exact: true }).fill(SECOND)
    await page.getByLabel("새 비밀번호 확인", { exact: true }).fill(SECOND)
    await page.getByRole("button", { name: "비밀번호 바꾸기" }).click()
    await expect(page.getByText("비밀번호를 바꿨어요")).toBeVisible()
    await expect.poll(() => mails(EMAIL).map(m => m.subject)).toContain(SUBJECT.changed)

    // The used link opened again from the email: the server refuses the token.
    await page.goto("about:blank")
    await page.goto(reset.link)
    await page.getByLabel("새 비밀번호", { exact: true }).fill("third-pass-8080")
    await page.getByLabel("새 비밀번호 확인", { exact: true }).fill("third-pass-8080")
    await page.getByRole("button", { name: "비밀번호 바꾸기" }).click()
    await expect(page.getByText("링크가 만료되었거나 이미 사용되었어요. 다시 요청해 주세요.")).toBeVisible()
    await page.goto("/reset-password/update")
    await expect(page.getByText("재설정 링크가 만료되었거나 이미 사용되었어요.")).toBeVisible()

    // The session opened before the reset is gone.
    await other.page.goto("/account")
    await expect(other.page.getByText("게스트로 이용 중이에요.", { exact: false })).toBeVisible()
    await other.context.close()

    await signIn(page, EMAIL, FIRST)
    await expect(page.getByText(WRONG_LOGIN)).toBeVisible()
    await signIn(page, EMAIL, SECOND)
    await page.waitForURL("**/dashboard")
  })

  test("profile name is saved; account deletion needs the email and password", async () => {
    await page.goto("/account")
    const name = page.getByLabel("표시 이름")
    await name.fill("바뀐 이름")
    await page.getByRole("button", { name: "저장", exact: true }).click()
    await expect(toast(page, "이름을 저장했어요.")).toBeVisible()
    await page.reload()
    await expect(page.getByLabel("표시 이름")).toHaveValue("바뀐 이름")

    await page.getByRole("button", { name: "계정 삭제" }).click()
    const dialog = page.getByRole("dialog", { name: "계정을 삭제할까요?" })
    const confirm = dialog.getByRole("button", { name: "영구 삭제" })
    await dialog.getByLabel(/확인을 위해 이메일/).fill("someone-else@example.com")
    await dialog.getByLabel("비밀번호").fill(SECOND)
    await expect(confirm).toBeDisabled()
    await dialog.getByLabel(/확인을 위해 이메일/).fill(EMAIL)
    await dialog.getByLabel("비밀번호").fill("wrong-pass-000")
    await confirm.click()
    await expect(dialog.getByRole("alert")).toBeVisible()
    await dialog.getByLabel("비밀번호").fill(SECOND)
    await confirm.click()
    await expect(toast(page, "계정과 서버에 저장된 데이터를 삭제했어요.")).toBeVisible()
    await expect.poll(() => mails(EMAIL).map(m => m.subject)).toContain(SUBJECT.deleted)

    await signIn(page, EMAIL, SECOND)
    await expect(page.getByText(WRONG_LOGIN)).toBeVisible()
  })
})
