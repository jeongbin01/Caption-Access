/**
 * Scenarios A–C: full AI CC analysis in the studio, review/apply with undo/redo, then saving,
 * reload, sign-out/in and SRT/WebVTT export + re-import. Real models, real Celery, test DB.
 */
import { readFileSync } from "node:fs"
import path from "node:path"
import { expect, test, type BrowserContext, type Page } from "@playwright/test"
import { login, newProjectFromVideo, toast, openAiTab, requestFullCc, SHOTS, uploadConnected, users, waitForResult, watch } from "./helpers"

const API = process.env.E2E_API_URL ?? "http://localhost:8002"
type ApiCue = { id: string; start: number; end: number; kind: string; speaker: string | null; text: string }

test.describe.serial("AI CC in the studio", () => {
  let context: BrowserContext
  let page: Page
  let log: string[]
  let projectId = ""
  const user = () => users()[0]

  const savedCues = async (): Promise<ApiCue[]> => {
    const res = await page.request.get(`${API}/api/v1/projects/${projectId}`)
    expect(res.status()).toBe(200)
    return (await res.json()).primary_track?.cues ?? []
  }
  const panel = () => page.getByRole("region", { name: "AI 자막" })

  test.beforeAll(async ({ browser }) => {
    context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: "ko-KR" })
    page = await context.newPage()
    log = watch(page)
  })
  test.afterAll(async () => {
    console.log(`console/network log (${log.length}):\n${log.join("\n")}`)
    await context.close()
  })

  test("A. full AI analysis from the browser", async () => {
    await page.goto("/")
    await expect(page).toHaveTitle(/Caption Access/)
    await login(page, user().email)
    projectId = await newProjectFromVideo(page, "cc-mix.mp4")

    // A caption the user wrote before asking the AI: it must survive everything below.
    const chooser = page.waitForEvent("filechooser")
    await page.getByRole("button", { name: "가져오기, 내보내기와 더 보기" }).click()
    await page.getByRole("menuitem", { name: "SRT·VTT 가져오기" }).click()
    await (await chooser).setFiles({ name: "manual.srt", mimeType: "application/x-subrip", buffer: Buffer.from("1\n00:00:04,000 --> 00:00:06,000\n직접 쓴 대사\n") })
    await expect(toast(page, /자막 1개를 가져왔어요/)).toBeVisible()

    await uploadConnected(page, "cc-mix.mp4")
    await requestFullCc(page, "ko")
    const run = await waitForResult(page)
    console.log(`stages shown: ${run.seen.join(" → ")}\nprogress shown: ${run.percents.join(", ")}`)
    expect(run.final).toContain("검토 필요")
    expect(run.percents.length).toBeGreaterThan(1)
    expect(run.percents).toEqual([...run.percents].sort((a, b) => a - b))
    expect(run.seen.some(s => /음성 인식 중|화자 분리 중|효과음 분석 중|음악 분석 중|오디오 추출 중/.test(s))).toBe(true)

    const summary = panel().getByLabel("AI 결과 요약")
    await expect(summary).toBeVisible()
    const count = async (label: string) => Number((await summary.locator("div", { has: page.locator("dt", { hasText: new RegExp(`^${label}$`) }) }).locator("dd").textContent()) ?? "0")
    const counts = { 음성: await count("음성"), 화자: await count("화자"), 효과음: await count("효과음"), 음악: await count("음악") }
    console.log(`summary: ${JSON.stringify(counts)}`)
    expect(counts.음성).toBeGreaterThan(0)
    expect(counts.화자).toBeGreaterThanOrEqual(1)
    expect(counts.효과음).toBeGreaterThan(0)
    expect(counts.음악).toBeGreaterThan(0)
    await expect(panel().getByText("[박수 소리]").first()).toBeVisible()
    await expect(panel().getByText(/♪ 음악 (시작|이 흐름) ♪/).first()).toBeVisible()
    await page.screenshot({ path: path.join(SHOTS, "a-ai-result.png"), fullPage: false })
    // Nothing was applied by the analysis itself.
    expect((await savedCues()).map(c => c.text)).toEqual(["직접 쓴 대사"])
  })

  test("B. review, edit, apply, duplicate guard, undo/redo", async () => {
    const p = panel()
    // Filter: speech only.
    await p.getByLabel("보기").click()
    await page.getByRole("option", { name: "음성", exact: true }).click()
    // Direct children only: each proposal also has a nested list of quality warnings.
    const items = p.getByRole("list", { name: "AI 제안 자막" }).locator(":scope > li")
    await expect(p.getByLabel("보기")).toHaveText(/음성/)
    await expect.poll(async () => {
      const texts = await items.evaluateAll(list => list.map(li => li.textContent ?? ""))
      return texts.length > 0 && texts.every(t => t.includes("대사"))
    }).toBe(true)
    await expect(p.getByText("기존 대사와 시간 겹침").first()).toBeVisible() // compared with the manual caption

    // Speaker name: the AI only says "화자 1".
    await p.getByLabel(/^화자 1/).fill("진행자")
    await p.getByLabel(/^화자 1/).press("Enter")
    await expect(p.getByText("진행자").first()).toBeVisible()

    // Edit a sound effect and a music caption, and a speech caption's time.
    await p.getByLabel("보기").click()
    await page.getByRole("option", { name: "효과음", exact: true }).click()
    await items.first().getByRole("button", { name: "수정" }).click()
    await items.first().getByLabel("내용").fill("큰 박수 소리")
    await items.first().getByLabel("내용").blur()
    await expect(items.first().getByText("[큰 박수 소리]")).toBeVisible()

    await p.getByLabel("보기").click()
    await page.getByRole("option", { name: "음악", exact: true }).click()
    await items.first().getByRole("button", { name: "수정" }).click()
    await items.first().getByLabel("내용").fill("음악 시작 (피아노)")
    await items.first().getByLabel("내용").blur()
    await expect(items.first().getByText("♪ 음악 시작 (피아노) ♪")).toBeVisible()

    await p.getByLabel("보기").click()
    await page.getByRole("option", { name: "음성", exact: true }).click()
    await items.first().getByRole("button", { name: "수정" }).click()
    await items.first().getByLabel("시작").fill("0:00.200")
    await items.first().getByLabel("시작").press("Enter")
    await expect(items.first().getByText(/00:00\.200–/)).toBeVisible()
    await page.screenshot({ path: path.join(SHOTS, "b-review-edit.png") })

    // Apply two selected proposals (merge with the manual caption).
    await p.getByLabel("보기").click()
    await page.getByRole("option", { name: "전체", exact: true }).click()
    const boxes = p.getByRole("checkbox", { name: /제안 선택/ })
    await boxes.nth(0).check()
    await boxes.nth(1).check()
    await p.getByRole("button", { name: "선택 적용" }).click()
    await expect(toast(page, /AI 자막 2개를 적용하고 저장했어요/)).toBeVisible()
    let saved = await savedCues()
    expect(saved).toHaveLength(3)
    expect(saved.map(c => c.text)).toContain("직접 쓴 대사")

    // Apply everything else.
    await p.getByRole("button", { name: "전체 적용" }).click()
    await expect(toast(page, /AI 자막 (?!2개)\d+개를 적용하고 저장했어요/)).toBeVisible()
    await expect(p.getByRole("button", { name: "전체 적용" })).toBeDisabled()
    saved = await savedCues()
    const afterAll = saved.length
    expect(saved.some(c => c.text === "큰 박수 소리" && c.kind === "effect")).toBe(true)
    expect(saved.some(c => c.text === "음악 시작 (피아노)" && c.kind === "music")).toBe(true)
    expect(saved.some(c => c.speaker === "진행자")).toBe(true)
    expect(saved.find(c => c.speaker === "진행자")!.start).toBeCloseTo(0.2, 3)
    expect(new Set(saved.map(c => c.id)).size).toBe(saved.length)

    // Nothing left to apply: no second copy can be created.
    await expect(p.getByRole("button", { name: "전체 적용" })).toBeDisabled()
    expect((await savedCues()).length).toBe(afterAll)

    // Undo removes the last apply as one step; redo brings it back. Both are saved.
    await page.locator('button[aria-label="실행 취소"]').click()
    await expect.poll(async () => (await savedCues()).length, { timeout: 20_000 }).toBe(3)
    await page.locator('button[aria-label="다시 실행"]').click()
    await expect.poll(async () => (await savedCues()).length, { timeout: 20_000 }).toBe(afterAll)
    expect((await savedCues()).map(c => c.text)).toContain("직접 쓴 대사")
    await page.screenshot({ path: path.join(SHOTS, "b-applied.png") })
  })

  test("C. save, reload, sign out/in, export and re-import", async () => {
    await page.keyboard.press("Control+s")
    await expect(toast(page, "저장했어요.")).toBeVisible()
    const before = await savedCues()

    await page.reload()
    await expect(page.getByLabel("계정에 저장")).toBeVisible()
    await expect(page.getByRole("option", { name: /직접 쓴 대사/ })).toBeVisible()
    const p = await openAiTab(page)
    await expect(p.getByText("적용된 자막은 편집기에서 고쳐요.").first()).toBeVisible() // applied state survives reload

    // Sign out, sign in again, reopen the project.
    await page.goto("/dashboard")
    await page.getByRole("button", { name: "로그아웃" }).first().click()
    await expect(page.getByRole("button", { name: "로그아웃" })).toHaveCount(0)
    expect((await page.request.get(`${API}/api/v1/projects/${projectId}`)).status()).toBe(401) // session really ended
    await login(page, user().email)
    await page.goto(`/studio/${projectId}`)
    await expect(page.getByRole("option", { name: /진행자/ }).first()).toBeVisible()
    expect(await savedCues()).toEqual(before)

    // Export SRT and WebVTT.
    const exported: Record<string, string> = {}
    for (const [label, ext] of [["SRT (.srt)", "srt"], ["WebVTT (.vtt)", "vtt"]] as const) {
      await page.getByRole("button", { name: "가져오기, 내보내기와 더 보기" }).click()
      const download = page.waitForEvent("download")
      await page.getByRole("menuitem", { name: label }).click()
      const file = await download
      const target = path.join(SHOTS, `export.${ext}`)
      await file.saveAs(target)
      exported[ext] = readFileSync(target, "utf8")
    }
    expect(exported.srt).toMatch(/^1\n\d\d:\d\d:\d\d,\d{3} --> /)
    expect(exported.srt).toContain("[진행자] ")
    expect(exported.srt).toContain("[큰 박수 소리]")
    expect(exported.srt).toContain("♪ 음악 시작 (피아노) ♪")
    expect(exported.srt).toContain("직접 쓴 대사")
    expect(exported.vtt.startsWith("WEBVTT\n")).toBe(true)
    expect(exported.vtt).toContain("<v 진행자>")
    expect(Buffer.from(exported.srt, "utf8").toString("utf8")).toBe(exported.srt) // valid UTF-8 (Korean)

    // Re-import the SRT over the project: same captions back, then undo.
    for (const ext of ["srt", "vtt"]) {
      const chooser = page.waitForEvent("filechooser")
      await page.getByRole("button", { name: "가져오기, 내보내기와 더 보기" }).click()
      await page.getByRole("menuitem", { name: "SRT·VTT 가져오기" }).click()
      await (await chooser).setFiles(path.join(SHOTS, `export.${ext}`))
      await page.getByRole("button", { name: "기존 자막 바꾸기" }).click()
      await expect(toast(page, new RegExp(`export\\.${ext}’에서 자막 ${before.length}개를 가져왔어요`))).toBeVisible()
      await expect.poll(async () => (await savedCues()).map(c => [c.start, c.end, c.kind, c.speaker, c.text]), { timeout: 20_000 })
        .toEqual(before.map(c => [c.start, c.end, c.kind, c.speaker, c.text]))
      await page.locator('button[aria-label="실행 취소"]').click()
      await expect.poll(async () => (await savedCues()).map(c => c.id).sort(), { timeout: 20_000 }).toEqual(before.map(c => c.id).sort())
    }
    await page.screenshot({ path: path.join(SHOTS, "c-after-reload.png") })
  })
})
