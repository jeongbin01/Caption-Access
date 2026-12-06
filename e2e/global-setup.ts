import { execFileSync } from "node:child_process"
import { mkdirSync, writeFileSync } from "node:fs"
import path from "node:path"

/** Test accounts in the TEST database (e2e/users.py refuses any other database). */
export default function globalSetup() {
  const out = execFileSync("sh", ["e2e/backend.sh", "users", "create", "5"], { encoding: "utf8", env: { ...process.env, MSYS_NO_PATHCONV: "1" } })
  const users = JSON.parse(out.trim().split("\n").at(-1) ?? "[]") as { id: string; email: string }[]
  if (users.length !== 5) throw new Error("could not create E2E accounts")
  mkdirSync(path.join("e2e", ".auth"), { recursive: true })
  writeFileSync(path.join("e2e", ".auth", "users.json"), JSON.stringify(users))
}
