/* eslint-disable @typescript-eslint/no-require-imports -- standalone Node probe script (STEP 09 evidence), run with NODE_PATH=node_modules */
// STEP 09-07: editor actions not covered by Playwright A-C (guest project on :3100, browser storage only).
const { chromium, expect } = require("@playwright/test")
const fs = require("node:fs")
const path = require("node:path")
const [, , scratch] = process.argv
const BASE = "http://localhost:3100"
const step = async (name, fn) => {
  const t0 = Date.now()
  let r
  try { r = { ok: true, detail: await fn() } } catch (e) { r = { ok: false, detail: e.message.split(String.fromCharCode(10)).slice(0, 2).join(" | ").slice(0, 260) } }
  console.log(`${r.ok ? "PASS" : "FAIL"} ${name} (${Date.now() - t0}ms) :: ${typeof r.detail === "string" ? r.detail : JSON.stringify(r.detail)}`)
}
;(async () => {
  const browser = await chromium.launch()
  const page = await (await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: "ko-KR" })).newPage()
  const errors = []
  page.on("pageerror", e => errors.push(e.message.slice(0, 120)))
  const list = page.getByRole("listbox", { name: /자막 목록/ })
  const count = () => list.getByRole("option").count()
  const more = () => page.getByRole("button", { name: "가져오기, 내보내기와 더 보기" }).click()
  const importFile = async file => {
    await more()
    const [chooser] = await Promise.all([page.waitForEvent("filechooser", { timeout: 10_000 }), page.getByRole("menuitem", { name: /SRT·VTT 가져오기/ }).click()])
    await chooser.setFiles(file)
  }

  await page.goto(BASE + "/studio")
  const [chooser] = await Promise.all([page.waitForEvent("filechooser"), page.getByRole("button", { name: "영상 선택" }).click()])
  await chooser.setFiles(path.join("e2e", ".fixtures", "cc-mix.mp4"))
  await page.waitForURL(/\/studio\/[^/]+$/)
  await expect(list).toBeVisible()

  await step("add a dialogue and an effect at the play position, edit their text", async () => {
    const before = await count()
    for (const [kind, text, field] of [["대사", "새로 추가한 대사", "대사 내용"], ["효과음", "문이 닫히는 소리", /효과음·환경음 설명/]]) {
      await page.getByRole("button", { name: /^추가/ }).first().click()
      await page.getByRole("menuitem", { name: new RegExp(kind) }).first().click()
      await page.getByLabel(field).fill(text)
      await page.getByLabel(field).press("Tab")
    }
    await expect(list).toContainText("새로 추가한 대사")
    await expect(list).toContainText("문이 닫히는 소리")
    return `cues ${before} -> ${await count()}`
  })

  await step("delete with the Delete key, then undo and redo", async () => {
    const n = await count()
    await list.getByRole("option").filter({ hasText: "새로 추가한 대사" }).click()
    await list.focus()
    await page.keyboard.press("Delete")
    await expect.poll(count).toBe(n - 1)
    await page.keyboard.press("Control+z")
    await expect.poll(count).toBe(n)
    await page.keyboard.press("Control+Shift+z")
    await expect.poll(count).toBe(n - 1)
    return `${n} -> ${n - 1} -> undo ${n} -> redo ${n - 1}`
  })

  await step("an invalid subtitle file is refused and nothing changes", async () => {
    const n = await count()
    const bad = path.join(scratch, "not-subtitles.srt")
    fs.writeFileSync(bad, "hello\nthis is not a subtitle file\n")
    await importFile(bad)
    const toast = page.locator("[data-sonner-toast]").filter({ hasText: "읽을 수 있는 자막이 없어요" })
    await expect(toast).toBeVisible()
    const msg = (await toast.textContent()).trim()
    await expect.poll(count).toBe(n)
    return msg.slice(0, 90)
  })

  await step("WebVTT import (Korean, speaker <v> tag, line break) appended", async () => {
    const n = await count()
    const vtt = path.join(scratch, "speaker.vtt")
    fs.writeFileSync(vtt, "WEBVTT\n\n00:00:21.000 --> 00:00:23.000\n<v 민지>첫 줄입니다\n둘째 줄입니다</v>\n\n00:00:23.500 --> 00:00:24.000\n[문 두드리는 소리]\n", "utf8")
    await importFile(vtt)
    await page.getByRole("button", { name: "기존 자막에 추가" }).click()
    await expect.poll(count).toBe(n + 2)
    const option = list.getByRole("option").filter({ hasText: "첫 줄입니다" })
    await expect(option).toContainText("민지")
    return `cues ${n} -> ${n + 2}; speaker kept`
  })

  await step("seek from the list (Enter) and the caption shows on the video in sync", async () => {
    const video = page.locator("video").first()
    await list.getByRole("option").filter({ hasText: "첫 줄입니다" }).click()
    await page.keyboard.press("Enter")
    await expect.poll(() => video.evaluate(v => v.currentTime), { timeout: 10_000 }).toBeGreaterThan(20.9)
    await page.waitForTimeout(400)
    await video.evaluate(v => v.pause())
    const t = await video.evaluate(v => v.currentTime)
    const overlay = await page.evaluate(() => [...document.querySelectorAll("[class*=caption], [data-caption], [aria-live]")].map(e => e.textContent).join(" | "))
    if (t < 21 || t > 23) throw new Error(`video at ${t}`)
    await expect(page.getByText("첫 줄입니다").nth(1)).toBeVisible()
    return `video ${t.toFixed(2)}s; caption on screen: ${overlay.includes("첫 줄입니다")}`
  })

  await step("reload keeps the edits (browser storage)", async () => {
    const n = await count()
    await page.waitForTimeout(1500)
    await page.reload()
    await expect(list).toBeVisible()
    await expect.poll(count).toBe(n)
    await expect(list).toContainText("문이 닫히는 소리")
    return `${n} cues after reload`
  })

  console.log("page errors:", errors.length ? errors : "none")
  await browser.close()
})().catch(e => { console.error(e); process.exit(1) })
