/* eslint-disable @typescript-eslint/no-require-imports -- standalone Node probe script (STEP 09 evidence), run with NODE_PATH=node_modules */
// STEP 09-05: projects and media in the browser against the isolated stack (:3100 / :8002, test DB).
const { chromium, expect } = require("@playwright/test")
const fs = require("node:fs")
const path = require("node:path")
const [, , email, scratch] = process.argv
const BASE = "http://localhost:3100", API = "http://localhost:8002/api/v1"
const FIX = path.join("e2e", ".fixtures")
const results = []
const step = async (name, fn) => {
  const t0 = Date.now()
  let r
  try { r = { name, ok: true, ms: 0, detail: await fn() } }
  catch (e) { r = { name, ok: false, ms: 0, detail: e.message.split(String.fromCharCode(10)).slice(0, 3).join(" | ").slice(0, 300) } }
  r.ms = Date.now() - t0; results.push(r)
  console.log(`${r.ok ? "PASS" : "FAIL"} ${r.name} (${r.ms}ms) :: ${typeof r.detail === "string" ? r.detail : JSON.stringify(r.detail)}`)
}
;(async () => {
  const browser = await chromium.launch()
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: "ko-KR" })
  const page = await context.newPage()
  const mediaResponses = []
  page.on("response", r => { if (/\/media\/[^/]+\/(file|content|raw)|\/files\//.test(r.url()) || r.status() === 206) mediaResponses.push(r.status()) })
  await page.goto(BASE + "/login")
  await page.getByLabel("이메일").fill(email)
  await page.getByLabel("비밀번호", { exact: true }).fill("e2e-pass-12345")
  await page.getByRole("button", { name: "로그인", exact: true }).click()
  await page.waitForURL("**/dashboard")
  const session = await (await page.request.get(API + "/auth/session")).json()
  const csrf = { "X-CSRF-Token": session.csrf_token, Origin: BASE }
  let projectId = ""

  await step("project created from a local video and saved to the account", async () => {
    await page.goto(BASE + "/studio")
    const [chooser] = await Promise.all([page.waitForEvent("filechooser", { timeout: 15_000 }), page.getByRole("button", { name: "영상 선택" }).click()])
    await chooser.setFiles(path.join(FIX, "cc-mix.mp4"))
    await page.waitForURL(/\/studio\/[^/]+$/)
    projectId = page.url().split("/").at(-1)
    await expect(page.getByLabel("계정에 저장")).toBeVisible()
    const list = await (await page.request.get(API + "/projects")).json()
    const found = JSON.stringify(list).includes(projectId)
    if (!found) throw new Error("project not in the account list")
    return `id in list: ${found}`
  })

  await step("audio upload (WAV) with consent and progress, then listed", async () => {
    await page.getByRole("button", { name: "클라우드 파일" }).click()
    const [chooser] = await Promise.all([page.waitForEvent("filechooser", { timeout: 15_000 }), page.getByRole("button", { name: "파일 선택" }).click()])
    await chooser.setFiles(path.join(FIX, "piano.wav"))
    await page.getByRole("button", { name: "동의하고 올리기" }).click()
    await expect(page.getByRole("button", { name: "piano.wav 재생" })).toBeVisible({ timeout: 60_000 })
    return "listed with play/delete controls"
  })

  await step("upload cancel while sending (upload throttled to 16 KB/s)", async () => {
    const cdp = await context.newCDPSession(page)
    await cdp.send("Network.enable")
    await cdp.send("Network.emulateNetworkConditions", { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: 16 * 1024 })
    await page.getByRole("button", { name: "연결된 ‘cc-mix.mp4’ 올리기" }).click()
    const consent = page.getByRole("button", { name: "동의하고 올리기" })
    await consent.or(page.getByLabel(/업로드 진행률/)).first().waitFor()
    if (await consent.isVisible()) await consent.click()
    await expect(page.getByLabel(/업로드 진행률/)).toBeVisible()
    await page.waitForTimeout(1500)
    await page.getByRole("button", { name: "업로드 취소" }).click()
    await expect(page.getByText("업로드를 취소했어요.")).toBeVisible()
    await cdp.send("Network.emulateNetworkConditions", { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 })
    await page.waitForTimeout(1500)
    const media = await (await page.request.get(`${API}/projects/${projectId}/media`)).json()
    const names = JSON.stringify(media)
    if (names.includes("cc-mix")) throw new Error("canceled upload was stored")
    await page.getByRole("dialog").locator("section").filter({ hasText: "업로드" }).first().getByRole("button", { name: "닫기", exact: true }).click()
    return "nothing stored after cancel"
  })

  await step("disguised file (text named .mp4) is refused with a message", async () => {
    const fake = path.join(scratch, "fake-video.mp4")
    fs.writeFileSync(fake, "this is not a video\n".repeat(200))
    const [chooser] = await Promise.all([page.waitForEvent("filechooser", { timeout: 15_000 }), page.getByRole("button", { name: "파일 선택" }).click()])
    await chooser.setFiles(fake)
    const alert = page.getByRole("dialog").getByRole("alert")
    await expect(alert).toBeVisible({ timeout: 30_000 })
    const msg = (await alert.textContent()).trim()
    await expect(page.getByRole("button", { name: "다시 시도" })).toHaveCount(0)
    await page.getByRole("dialog").locator("section").filter({ hasText: "업로드" }).first().getByRole("button", { name: "닫기", exact: true }).click()
    return msg
  })

  await step("audio playback and seek through the signed link (Range)", async () => {
    await page.getByRole("button", { name: "piano.wav 재생" }).click()
    await expect(page.getByText("재생 중")).toBeVisible()
    await page.keyboard.press("Escape")
    const video = page.locator("video").first()
    await expect.poll(() => video.evaluate(v => v.readyState), { timeout: 30_000 }).toBeGreaterThanOrEqual(1)
    const info = await video.evaluate(async v => {
      v.muted = true
      await v.play()
      await new Promise(r => setTimeout(r, 1500))
      const played = v.currentTime
      const target = Math.round(v.duration / 2 * 10) / 10
      await new Promise(r => { v.addEventListener("seeked", r, { once: true }); v.currentTime = target })
      return { src: new URL(v.currentSrc).pathname.split("/").slice(0, 4).join("/"), duration: v.duration, played, target, after: v.currentTime, error: v.error?.code ?? null }
    })
    if (!(info.played > 0.3 && Math.abs(info.after - info.target) < 0.5 && !info.error)) throw new Error(JSON.stringify(info))
    return { ...info, rangeResponses206: mediaResponses.filter(s => s === 206).length }
  })

  let mediaId = ""
  await step("signed link: headers, tampered signature refused", async () => {
    const media = await (await page.request.get(`${API}/projects/${projectId}/media`)).json()
    mediaId = (media.items ?? media)[0].id
    const { url } = await (await page.request.get(`${API}/media/${mediaId}/download-url`)).json()
    const ok = await page.request.get(url, { headers: { Range: "bytes=0-99" } })
    const h = ok.headers()
    const bad = await page.request.get(url.replace(/(sig(nature)?=)([^&]{4})/, (m, a, b, c) => a + c.split("").reverse().join("")))
    if (!(ok.status() === 206 && bad.status() === 403)) throw new Error(`ok ${ok.status()} bad ${bad.status()}`)
    return { range: ok.status(), tampered: bad.status(), nosniff: h["x-content-type-options"], csp: h["content-security-policy"], referrer: h["referrer-policy"] }
  })

  await step("project rename, detail and re-open after reload", async () => {
    const detail = await (await page.request.get(`${API}/projects/${projectId}`)).json()
    const r = await page.request.patch(`${API}/projects/${projectId}`, { headers: csrf, data: { base_revision: detail.revision, title: "STEP 09 이름 변경" } })
    if (r.status() !== 200) throw new Error(`rename ${r.status()} ${(await r.text()).slice(0, 100)}`)
    await page.goto(`${BASE}/library`)
    await expect(page.getByText("STEP 09 이름 변경").first()).toBeVisible({ timeout: 20_000 })
    await page.goto(`${BASE}/studio/${projectId}`)
    await expect(page.getByLabel("계정에 저장")).toBeVisible()
    return "renamed title visible in the library; studio re-opens"
  })

  await step("media delete from the dialog", async () => {
    await page.getByRole("button", { name: "클라우드 파일" }).click()
    await page.getByRole("button", { name: "piano.wav 삭제" }).click()
    await page.getByRole("alertdialog").or(page.getByRole("dialog", { name: "파일을 삭제할까요?" })).getByRole("button", { name: "삭제", exact: true }).click()
    await expect(page.locator("[data-sonner-toast]").filter({ hasText: "파일을 삭제했어요." })).toBeVisible()
    const gone = await page.request.get(`${API}/media/${mediaId}`)
    return `media after delete: ${gone.status()}`
  })

  await step("project delete; another request for it is 404", async () => {
    const detail = await (await page.request.get(`${API}/projects/${projectId}`)).json()
    const del = await page.request.delete(`${API}/projects/${projectId}`, { headers: csrf, params: { base_revision: detail.revision } })
    const after = await page.request.get(`${API}/projects/${projectId}`)
    if (after.status() !== 404) throw new Error(`delete ${del.status()} then ${after.status()}`)
    return `delete ${del.status()}, then ${after.status()}`
  })

  await browser.close()
})().catch(e => { console.error(e); process.exit(1) })
