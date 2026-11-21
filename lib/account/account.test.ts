import { describe, expect, it } from "vitest"
import { loginSchema, signupSchema } from "@/lib/auth/schema"
import { AI_FEATURES } from "@/lib/ai/types"
import { COMPARISON, PLANS, formatKrw, planIncludes } from "@/lib/billing/plans"
import { appKeys, clearAppData, exportAppData, formatBytes, summarizeAppData } from "./local-data"

function memoryStore(initial: Record<string, string>) {
  const map = new Map(Object.entries(initial))
  return {
    get length() { return map.size },
    key: (i: number) => [...map.keys()][i] ?? null,
    getItem: (k: string) => map.get(k) ?? null,
    removeItem: (k: string) => void map.delete(k),
    map,
  }
}

describe("plans", () => {
  it("keeps provisional prices in order", () => {
    expect(PLANS.map(p => [p.id, p.monthlyKrw])).toEqual([["free", 0], ["starter", 9900], ["creator-pro", 24900], ["team", 59900]])
    expect(formatKrw(24900)).toBe("₩24,900")
    expect(formatKrw(0)).toBe("₩0")
  })

  it("compares plans by tier", () => {
    expect(planIncludes("team", "starter")).toBe(true)
    expect(planIncludes("free", "starter")).toBe(false)
  })

  it("derives AI rows from AI features", () => {
    for (const feature of AI_FEATURES) {
      const row = COMPARISON.find(r => r.label === feature.label)!
      expect(row.values[feature.minimumPlan]).toBe(true)
      expect(row.values.team).toBe(true)
    }
    expect(COMPARISON.find(r => r.label === "화자 분리")!.values.free).toBe(false)
  })
})

describe("auth schema", () => {
  const valid = { name: "민지", email: "a@b.co", password: "abcd1234", confirm: "abcd1234", terms: true }

  it("accepts a valid sign-up", () => {
    expect(signupSchema.safeParse(valid).success).toBe(true)
  })

  it("rejects weak or mismatched passwords and missing consent", () => {
    const issues = (input: object) => signupSchema.safeParse({ ...valid, ...input }).error?.issues.map(i => i.path[0])
    expect(issues({ password: "abc", confirm: "abc" })).toContain("password")
    expect(issues({ password: "abcdefgh", confirm: "abcdefgh" })).toContain("password")
    expect(issues({ confirm: "different1" })).toEqual(["confirm"])
    expect(issues({ terms: false })).toEqual(["terms"])
  })

  it("validates login email", () => {
    expect(loginSchema.safeParse({ email: "nope", password: "x" }).success).toBe(false)
    expect(loginSchema.safeParse({ email: " a@b.co ", password: "x" }).data?.email).toBe("a@b.co")
  })
})

describe("local data", () => {
  const seed = { "ca:v1:ui": "{}", "ca:v1:project:1": "{\"a\":1}", "ca:v1:project:2": "{}", "other:key": "x" }

  it("only touches app keys", () => {
    const store = memoryStore(seed)
    expect(appKeys(store)).toEqual(["ca:v1:project:1", "ca:v1:project:2", "ca:v1:ui"])
    expect(summarizeAppData(store)).toMatchObject({ keys: 3, projects: 2 })
    expect(clearAppData(store)).toBe(3)
    expect([...store.map.keys()]).toEqual(["other:key"])
  })

  it("exports a JSON backup", () => {
    const parsed = JSON.parse(exportAppData(memoryStore(seed), new Date("2026-01-01T00:00:00Z")))
    expect(parsed).toMatchObject({ app: "caption-access", version: 1, exportedAt: "2026-01-01T00:00:00.000Z" })
    expect(Object.keys(parsed.data)).toHaveLength(3)
  })

  it("formats sizes", () => {
    expect(formatBytes(500)).toBe("500 B")
    expect(formatBytes(2048)).toBe("2.0 KB")
  })
})
