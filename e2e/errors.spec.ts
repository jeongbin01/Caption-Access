/**
 * Scenario D: failures and recovery. The AI runs for real; the browser's network is only
 * intercepted to simulate an expired signed link, a dropped connection and a failing save.
 */
import path from "node:path"
import { execFileSync } from "node:child_process"
import { expect, test, type BrowserContext, type Page } from "@playwright/test"
import { FIXTURES, login, newProjectFromVideo, openAiTab, requestFullCc, SHOTS, toast, uploadConnected, users, waitForResult, watch } from "./helpers"

const API = process.env.E2E_API_URL ?? "http://localhost:8002"

test.describe.serial("errors and recovery", () => {
  let context: BrowserContext
  let page: Page
  let log: string[]
  let projectId = ""

  test.beforeAll(async ({ browser }) => {
    context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: "ko-KR" })
    page = await context.newPage()
    log = watch(page)
    await login(page, users()[1].email)
    projectId = await newProjectFromVideo(page, "cc-mix.mp4")
    await uploadConnected(page, "cc-mix.mp4")
  })
  test.afterAll(async () => {
    console.log(`console/network log (${log.length}):\n${log.join("\n")}`)
    await context.close()
  })

  test("duplicate request, dropped connection, cancel and retry", async () => {
    const panel = await requestFullCc(page)
    // While the job runs the panel refuses a second request, and the server refuses one from the toolbar.
    await expect(panel.getByRole("button", { name: "AI 분석" })).toBeDisabled()
    await page.getByRole("button", { name: "AI 생성" }).click()
    const dialog = page.getByRole("dialog", { name: "AI 자막 생성 요청" })
    await dialog.getByRole("button", { name: "요청하기" }).click()
    await expect(toast(page, /이미 진행 중인 AI 작업이 있어요/)).toBeVisible()
    await page.keyboard.press("Escape")

    // Connection drops while the job runs: last known state + notice, then it recovers by itself.
    await context.setOffline(true)
    await expect(panel.getByText(/연결이 끊겨 마지막으로 확인한 상태/)).toBeVisible({ timeout: 20_000 })
    await page.screenshot({ path: path.join(SHOTS, "d-offline.png") })
    await context.setOffline(false)
    await expect(panel.getByText(/연결이 끊겨/)).toBeHidden({ timeout: 30_000 })

    // Cancel, then retry the same job.
    const card = panel.getByLabel("최근 AI 분석 작업")
    if (await card.getByRole("button", { name: "취소" }).isVisible()) {
      await card.getByRole("button", { name: "취소" }).click()
      await expect(card).toContainText("취소됨")
      await card.getByRole("button", { name: "다시 시도" }).click()
      await expect(card).not.toContainText("취소됨")
    }
    const run = await waitForResult(page)
    expect(run.final).toContain("검토 필요")
  })

  test("a failing save keeps the existing captions", async () => {
    const panel = await openAiTab(page)
    await page.route("**/api/v1/tracks/*/cues", route => route.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ error: { code: "internal_error", message: "저장 서버 오류(테스트)" } }) }))
    await panel.getByRole("button", { name: "전체 적용" }).click()
    await expect(toast(page, /적용하지 못했어요. 기존 자막은 그대로예요/)).toBeVisible({ timeout: 30_000 })
    await page.unroute("**/api/v1/tracks/*/cues")
    const res = await page.request.get(`${API}/api/v1/projects/${projectId}`)
    expect((await res.json()).primary_track?.cues ?? []).toEqual([])
    await expect(page.getByRole("listbox", { name: /자막 목록/ }).getByRole("option")).toHaveCount(0)
    await expect(panel.getByText("적용된 자막은 편집기에서 고쳐요.")).toHaveCount(0)
  })

  test("an expired signed link is renewed", async () => {
    let fileHits = 0
    let linkRequests = 0
    page.on("request", r => { if (/\/media\/[^/]+\/download-url/.test(r.url())) linkRequests++ })
    // The first file request behaves like an expired link (the server answers 403 for those).
    await page.route("**/api/v1/media/*/file?**", route => (fileHits++ === 0 ? route.fulfill({ status: 403, body: "expired" }) : route.continue()))
    await page.getByRole("button", { name: "클라우드 파일" }).click()
    await page.getByRole("button", { name: /cc-mix.mp4 재생/ }).click()
    await expect.poll(() => linkRequests, { timeout: 20_000 }).toBeGreaterThanOrEqual(2)
    await expect.poll(() => page.locator("video").evaluate(v => (v as HTMLVideoElement).readyState), { timeout: 20_000 }).toBeGreaterThan(0)
    expect(fileHits).toBeGreaterThanOrEqual(2)
    await page.unroute("**/api/v1/media/*/file?**")
  })

  test("another user cannot open the project or its AI result", async ({ browser }) => {
    const other = await browser.newContext({ locale: "ko-KR" })
    const page2 = await other.newPage()
    await login(page2, users()[3].email)
    await page2.goto(`/studio/${projectId}`)
    await expect(page2.getByRole("heading", { name: "프로젝트를 찾을 수 없어요" })).toBeVisible()
    const jobs = await page.request.get(`${API}/api/v1/ai/jobs?project_id=${projectId}`)
    const jobId = (await jobs.json()).items[0].id
    expect((await page2.request.get(`${API}/api/v1/ai/jobs/${jobId}/result`)).status()).toBe(404)
    expect((await page2.request.get(`${API}/api/v1/projects/${projectId}`)).status()).toBe(404)
    await other.close()
  })

  test("an expired session shows the signed-out state", async () => {
    await context.clearCookies()
    await page.reload()
    await expect(page.getByRole("heading", { name: "프로젝트를 찾을 수 없어요" })).toBeVisible()
    expect((await page.request.get(`${API}/api/v1/projects/${projectId}`)).status()).toBe(401)
  })
})

test("damaged media fails clearly", async ({ page }) => {
  const log = watch(page)
  await login(page, users()[2].email)
  await newProjectFromVideo(page, "broken.mp4")
  await page.getByRole("button", { name: "클라우드 파일" }).click()
  await page.getByRole("button", { name: "연결된 ‘broken.mp4’ 올리기" }).click()
  const consent = page.getByRole("button", { name: "동의하고 올리기" })
  const outcome = consent.or(page.getByRole("dialog").getByText(/실패|읽지 못|올바르지|손상/)).first()
  await outcome.waitFor({ timeout: 30_000 })
  if (await consent.isVisible()) await consent.click()
  const uploaded = toast(page, /계정에 저장했어요/)
  const refused = page.getByRole("dialog").getByText(/실패|읽지 못|올바르지|손상|확인할 수 없/)
  await expect(uploaded.or(refused).first()).toBeVisible({ timeout: 60_000 })
  if (await uploaded.isVisible()) {
    // Accepted by the upload: the AI job must fail with a readable message (not an empty result).
    await page.keyboard.press("Escape")
    await requestFullCc(page)
    const run = await waitForResult(page)
    expect(run.final).toContain("실패")
    await expect(page.getByRole("region", { name: "AI 자막" }).getByRole("button", { name: "다시 시도" })).toBeVisible()
  }
  await page.screenshot({ path: path.join(SHOTS, "d-damaged.png") })
  console.log(`damaged media log: ${log.join(" | ")}`)
})

test("monthly limit reached: the request is blocked", async ({ page }) => {
  const user = users()[4]
  execFileSync("sh", ["e2e/backend.sh", "users", "quota", user.id], { env: { ...process.env, MSYS_NO_PATHCONV: "1" } })
  await login(page, user.email)
  await newProjectFromVideo(page, "cc-mix.mp4")
  await uploadConnected(page, "cc-mix.mp4")
  const panel = await openAiTab(page)
  await panel.getByRole("button", { name: "AI 분석" }).click()
  const dialog = page.getByRole("dialog", { name: "AI 자막 생성 요청" })
  await expect(dialog.getByText("이번 달 AI 사용 가능 시간을 모두 썼어요.")).toBeVisible()
  await expect(dialog.getByRole("button", { name: "요청하기" })).toBeDisabled()
  await expect(dialog.getByText(/남은 시간 0초/)).toBeVisible()
  // The server-side limit (job fails with quota_exceeded, nothing charged) is covered by backend/tests/db/test_ai_jobs.py.
})

test.afterAll(() => console.log(`fixtures: ${FIXTURES}`))
