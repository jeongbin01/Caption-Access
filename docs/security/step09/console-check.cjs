/* eslint-disable @typescript-eslint/no-require-imports */
// STEP 09 마무리: 개발 서버(:3000) 주요 화면의 브라우저 Console 오류와 실패한 요청을 기록합니다(로그인 없이).
//   node docs/security/step09/console-check.cjs
const { chromium } = require("@playwright/test");
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const logs = [];
  page.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") logs.push(`[${m.type()}] ${m.text().slice(0, 160)}`); });
  page.on("pageerror", (e) => logs.push(`[pageerror] ${String(e).slice(0, 160)}`));
  page.on("response", (r) => { if (r.status() >= 400) logs.push(`[http ${r.status()}] ${r.url().replace("http://localhost:3000", "")}`); });
  for (const path of ["/", "/login", "/dashboard", "/library", "/studio", "/pricing"]) {
    logs.length = 0;
    await page.goto(`http://localhost:3000${path}`, { waitUntil: "networkidle", timeout: 120000 });
    console.log(`${path}: ${logs.length ? "\n  " + [...new Set(logs)].join("\n  ") : "Console 오류·실패 요청 없음"}`);
  }
  await browser.close();
})();
