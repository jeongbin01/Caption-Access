/* eslint-disable @typescript-eslint/no-require-imports -- standalone Node probe script (STEP 09 evidence), run with NODE_PATH=node_modules */
// STEP 09-10: pages x viewports, signed out and signed in (isolated :3100 + test DB account).
// Records console errors, failed/4xx-5xx same-site requests, horizontal overflow, unnamed controls,
// unlabeled inputs, images without alt, landmarks/headings, lang, focus visibility and broken links.
const { chromium } = require("@playwright/test")
const fs = require("node:fs")
const path = require("node:path")
const [, , email, password, outDir] = process.argv
const BASE = "http://localhost:3100"
const PAGES = ["/", "/pricing", "/login", "/signup", "/reset-password", "/dashboard", "/library", "/studio", "/watch", "/jobs", "/account", "/settings/appearance", "/settings/captions"]
const VIEWPORTS = { mobile: { width: 390, height: 844 }, tablet: { width: 820, height: 1180 }, desktop: { width: 1440, height: 900 } }
const IGNORE = /_vercel\/insights|net::ERR_ABORTED/

async function audit(page) {
  return page.evaluate(() => {
    const name = el => (el.getAttribute("aria-label") || el.getAttribute("title") || el.textContent || "").trim() ||
      (el.getAttribute("aria-labelledby") || "").split(" ").map(id => document.getElementById(id)?.textContent ?? "").join("").trim()
    const visible = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none" }
    const unnamed = [...document.querySelectorAll("button, a[href], [role=button], [role=tab], [role=switch]")].filter(el => visible(el) && !name(el) && !el.querySelector("img[alt]:not([alt=''])")).map(el => el.outerHTML.slice(0, 90))
    const unlabeled = [...document.querySelectorAll("input:not([type=hidden]), select, textarea")].filter(el => {
      if (!visible(el) && !(el.type === "checkbox" || el.type === "radio")) return false
      if (el.getAttribute("aria-label") || el.getAttribute("aria-labelledby") || el.closest("label")) return false
      return !(el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`))
    }).filter(el => el.getAttribute("aria-hidden") !== "true" && el.tabIndex !== -1).map(el => el.outerHTML.slice(0, 90))
    const noAlt = [...document.querySelectorAll("img")].filter(i => !i.hasAttribute("alt")).length
    const sw = document.scrollingElement.scrollWidth
    return {
      lang: document.documentElement.lang, title: document.title, h1: document.querySelectorAll("h1").length,
      main: document.querySelectorAll("main").length, overflowX: sw > window.innerWidth + 1 ? sw - window.innerWidth : 0,
      unnamed, unlabeled, noAlt,
      links: [...document.querySelectorAll("a[href]")].map(a => a.getAttribute("href")).filter(h => h.startsWith("/") && !h.startsWith("//")),
    }
  })
}

async function focusCheck(page) {
  const out = []
  for (let i = 0; i < 6; i++) {
    await page.keyboard.press("Tab")
    out.push(await page.evaluate(() => {
      const el = document.activeElement
      if (!el || el === document.body) return "body"
      const s = getComputedStyle(el)
      const ring = (s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0) || (s.boxShadow && s.boxShadow !== "none")
      return `${el.tagName.toLowerCase()}:${ring ? "ring" : "NO-RING"}`
    }))
  }
  return out
}

;(async () => {
  const browser = await chromium.launch()
  const report = { runs: [], links: {} }
  const links = new Set()
  for (const signedIn of [false, true]) {
    for (const [vp, size] of Object.entries(VIEWPORTS)) {
      const context = await browser.newContext({ viewport: size, locale: "ko-KR", isMobile: vp === "mobile", hasTouch: vp !== "desktop" })
      const page = await context.newPage()
      if (signedIn) {
        await page.goto(BASE + "/login")
        await page.getByLabel("이메일").fill(email)
        await page.getByLabel("비밀번호", { exact: true }).fill(password)
        await page.getByRole("button", { name: "로그인", exact: true }).click()
        await page.waitForURL("**/dashboard")
      }
      for (const p of PAGES) {
        const errors = []
        const onConsole = m => { if (m.type() === "error" && !IGNORE.test(m.text())) errors.push(`console: ${m.text().slice(0, 140)}`) }
        const onPageError = e => errors.push(`pageerror: ${e.message.slice(0, 140)}`)
        const onResponse = r => { const u = new URL(r.url()); if (r.status() >= 400 && !IGNORE.test(u.pathname)) errors.push(`HTTP ${r.status()} ${r.request().method()} ${u.host}${u.pathname}`) }
        const onFailed = r => { const t = `${r.url()} ${r.failure()?.errorText}`; if (!IGNORE.test(t)) errors.push(`failed: ${t.slice(0, 140)}`) }
        page.on("console", onConsole); page.on("pageerror", onPageError); page.on("response", onResponse); page.on("requestfailed", onFailed)
        const t0 = Date.now()
        await page.goto(BASE + p, { waitUntil: "networkidle", timeout: 60_000 }).catch(e => errors.push(`goto: ${e.message.slice(0, 100)}`))
        const ms = Date.now() - t0
        const a = await audit(page)
        a.links.forEach(l => links.add(l.split("#")[0].split("?")[0] || "/"))
        delete a.links
        const focus = vp === "desktop" ? await focusCheck(page) : undefined
        if (["/studio", "/dashboard", "/", "/watch", "/account"].includes(p)) await page.screenshot({ path: path.join(outDir, `${signedIn ? "in" : "out"}-${vp}${p.replace(/\//g, "_") || "_root"}.png`) })
        report.runs.push({ signedIn, vp, page: p, ms, ...a, focus, errors })
        page.off("console", onConsole); page.off("pageerror", onPageError); page.off("response", onResponse); page.off("requestfailed", onFailed)
      }
      await context.close()
    }
  }
  const ctx = await browser.newContext()
  for (const l of [...links].sort()) {
    const r = await ctx.request.get(BASE + l, { maxRedirects: 5 }).catch(e => ({ status: () => `ERR ${e.message.slice(0, 60)}` }))
    report.links[l] = r.status()
  }
  await browser.close()
  fs.writeFileSync(path.join(outDir, "ui-probe.json"), JSON.stringify(report, null, 1))
  const bad = report.runs.filter(r => r.errors.length || r.overflowX || r.unnamed.length || r.unlabeled.length || r.noAlt || r.main !== 1 || r.h1 < 1 || r.lang !== "ko" || (r.focus && r.focus.some(f => f.endsWith("NO-RING"))))
  console.log(`runs ${report.runs.length}, with findings ${bad.length}`)
  for (const r of bad) console.log(JSON.stringify({ in: r.signedIn, vp: r.vp, page: r.page, h1: r.h1, main: r.main, lang: r.lang, overflowX: r.overflowX, unnamed: r.unnamed, unlabeled: r.unlabeled, noAlt: r.noAlt, focus: r.focus?.filter(f => f.endsWith("NO-RING")), errors: r.errors }))
  console.log("links:", Object.entries(report.links).map(([k, v]) => `${k}=${v}`).join(" "))
  console.log("slowest:", report.runs.sort((a, b) => b.ms - a.ms).slice(0, 3).map(r => `${r.vp}${r.page}:${r.ms}ms`).join(" "))
})().catch(e => { console.error(e); process.exit(1) })
