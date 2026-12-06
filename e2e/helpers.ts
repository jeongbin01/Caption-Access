import { readFileSync } from "node:fs"
import path from "node:path"
import { expect, type Page } from "@playwright/test"

export const PASSWORD = "e2e-pass-12345" // backend/tests/e2e_ai.py
export const FIXTURES = path.join("e2e", ".fixtures")
export const SHOTS = path.join("test-results", "screens")

export type TestUser = { id: string; email: string }
export const users = (): TestUser[] => JSON.parse(readFileSync(path.join("e2e", ".auth", "users.json"), "utf8"))

/** Console errors and failed requests seen by a page (reported, and checked where it matters). */
export function watch(page: Page) {
  const log: string[] = []
  page.on("console", m => { if (m.type() === "error") log.push(`console: ${m.text().slice(0, 200)}`) })
  page.on("pageerror", e => log.push(`pageerror: ${e.message.slice(0, 200)}`))
  page.on("response", r => { if (r.status() >= 500) log.push(`HTTP ${r.status()} ${r.request().method()} ${new URL(r.url()).pathname}`) })
  page.on("requestfailed", r => log.push(`failed: ${r.method()} ${new URL(r.url()).pathname} ${r.failure()?.errorText ?? ""}`))
  return log
}

/** A toast notification (the same text may also be in the screen-reader live region). */
export const toast = (page: Page, text: string | RegExp) => page.locator("[data-sonner-toast]").filter({ hasText: text }).last()

export async function login(page: Page, email: string) {
  await page.goto("/login")
  await page.getByLabel("이메일").fill(email)
  await page.getByLabel("비밀번호", { exact: true }).fill(PASSWORD)
  await page.getByRole("button", { name: "로그인", exact: true }).click()
  await page.waitForURL("**/dashboard")
}

/** New project from a local video (the file stays in the browser until it is uploaded). */
export async function newProjectFromVideo(page: Page, file: string) {
  await page.goto("/studio")
  const chooser = page.waitForEvent("filechooser")
  await page.getByRole("button", { name: "영상 선택" }).click()
  await (await chooser).setFiles(path.join(FIXTURES, file))
  await page.waitForURL(/\/studio\/[^/]+$/)
  await expect(page.getByLabel("계정에 저장")).toBeVisible()
  return page.url().split("/").at(-1)!
}

/** Uploads the connected local file to the account, giving upload consent when asked. */
export async function uploadConnected(page: Page, name: string) {
  await page.getByRole("button", { name: "클라우드 파일" }).click()
  await page.getByRole("button", { name: `연결된 ‘${name}’ 올리기` }).click()
  const consent = page.getByRole("button", { name: "동의하고 올리기" })
  await consent.or(toast(page, /계정에 저장했어요/)).first().waitFor()
  if (await consent.isVisible()) await consent.click()
  await expect(toast(page, /계정에 저장했어요/)).toBeVisible({ timeout: 60_000 })
  await page.keyboard.press("Escape")
}

export async function openAiTab(page: Page) {
  await page.getByRole("tab", { name: "AI 자막" }).click()
  return page.getByRole("region", { name: "AI 자막" })
}

/** Requests the full CC analysis from the AI panel. */
export async function requestFullCc(page: Page, language = "ko") {
  const panel = await openAiTab(page)
  await panel.getByRole("button", { name: "AI 분석" }).click()
  const dialog = page.getByRole("dialog", { name: "AI 자막 생성 요청" })
  await dialog.getByLabel("음성 언어").selectOption(language)
  await dialog.getByRole("button", { name: "전체 CC 자막 분석 선택" }).click()
  await dialog.getByRole("button", { name: "요청하기" }).click()
  await expect(dialog).toBeHidden()
  return panel
}

/** Waits for the job to finish while recording the stage texts the panel showed. */
export async function waitForResult(page: Page, timeout = 6 * 60_000) {
  const panel = page.getByRole("region", { name: "AI 자막" })
  const card = panel.getByLabel("최근 AI 분석 작업")
  const seen: string[] = []
  const percents: number[] = []
  const end = Date.now() + timeout
  while (Date.now() < end) {
    const text = (await card.textContent().catch(() => "")) ?? ""
    const stage = text.replace(/\d+%.*$/, "").replace(/(취소|다시 시도).*$/, "").trim()
    if (stage && seen.at(-1) !== stage) seen.push(stage)
    const pct = /(\d+)%/.exec(text)
    if (pct && percents.at(-1) !== Number(pct[1])) percents.push(Number(pct[1]))
    if (/검토 필요|완료|실패|취소됨/.test(text)) return { seen, percents, final: text }
    await page.waitForTimeout(400)
  }
  throw new Error(`AI job did not finish; stages seen: ${seen.join(" → ")}`)
}

export async function segmentTexts(page: Page) {
  return page.getByRole("listbox", { name: /자막 목록/ }).getByRole("option").allTextContents()
}
