import { execFileSync } from "node:child_process"

export default function globalTeardown() {
  if (process.env.E2E_KEEP_USERS) return
  execFileSync("sh", ["e2e/backend.sh", "users", "cleanup"], { stdio: "inherit", env: { ...process.env, MSYS_NO_PATHCONV: "1" } })
}
