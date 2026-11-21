/**
 * Subscription plans — PROVISIONAL prices for launch validation.
 * No payment system is connected: `billing` rejects every call and the UI
 * must never show a purchase or subscription as successful.
 * Usage quotas (AI minutes) are not decided yet and are shown as "확정 전".
 */
import { AI_FEATURES } from "@/lib/ai/types"

export type PlanId = "free" | "starter" | "creator-pro" | "team"

export type Plan = {
  id: PlanId
  name: string
  /** Monthly price in KRW. Tax handling is not decided yet. */
  monthlyKrw: number
  tagline: string
  highlights: string[]
  recommended?: boolean
}

export const PLANS: Plan[] = [
  {
    id: "free",
    name: "Free",
    monthlyKrw: 0,
    tagline: "자막 감상과 편집을 무료로.",
    highlights: ["자막 스타일·테마 무제한 설정", "내 영상 재생 (업로드 없음)", "자막 편집과 SRT·VTT 내보내기", "AI 음성 인식 체험"],
  },
  {
    id: "starter",
    name: "Starter",
    monthlyKrw: 9900,
    tagline: "개인 영상에 CC 자막이 필요할 때.",
    highlights: ["Free의 모든 기능", "화자 분리", "효과음·배경음악 설명"],
    recommended: true,
  },
  {
    id: "creator-pro",
    name: "Creator Pro",
    monthlyKrw: 24900,
    tagline: "꾸준히 영상을 만드는 크리에이터를 위해.",
    highlights: ["Starter의 모든 기능", "다국어 번역", "AI 교정과 싱크 보정"],
  },
  {
    id: "team",
    name: "Team",
    monthlyKrw: 59900,
    tagline: "여러 사람이 함께 자막을 만들 때.",
    highlights: ["Creator Pro의 모든 기능", "팀 작업 공간 (준비 중)", "구성원 관리 (준비 중)"],
  },
]

export const PLAN_ORDER: PlanId[] = PLANS.map(p => p.id)

export const findPlan = (id: PlanId) => PLANS.find(p => p.id === id)!

/** True when `plan` includes everything from `minimum`. */
export const planIncludes = (plan: PlanId, minimum: PlanId) => PLAN_ORDER.indexOf(plan) >= PLAN_ORDER.indexOf(minimum)

export const formatKrw = (amount: number) => (amount === 0 ? "₩0" : `₩${amount.toLocaleString("ko-KR")}`)

export type ComparisonValue = boolean | "soon" | "undecided"
export type ComparisonRow = { label: string; group: string; values: Record<PlanId, ComparisonValue> }

const all = (value: ComparisonValue): Record<PlanId, ComparisonValue> => ({ free: value, starter: value, "creator-pro": value, team: value })
const from = (minimum: PlanId, below: ComparisonValue = false): Record<PlanId, ComparisonValue> =>
  Object.fromEntries(PLAN_ORDER.map(id => [id, planIncludes(id, minimum) ? true : below])) as Record<PlanId, ComparisonValue>

/** Feature comparison. AI rows are derived from AI_FEATURES so plans and the AI dialog never disagree. */
export const COMPARISON: ComparisonRow[] = [
  { group: "감상", label: "자막 스타일·UI 테마 무제한", values: all(true) },
  { group: "감상", label: "내 영상 재생 (업로드 없음)", values: all(true) },
  { group: "편집", label: "자막 편집, SRT·VTT 가져오기·내보내기", values: all(true) },
  { group: "편집", label: "품질 검사 (겹침, 읽기 속도)", values: all(true) },
  ...AI_FEATURES.map(feature => ({ group: "AI (서버 연결 후)", label: feature.label, values: from(feature.minimumPlan) })),
  { group: "AI (서버 연결 후)", label: "월 AI 처리 시간", values: all("undecided") },
  { group: "협업", label: "팀 작업 공간·구성원 관리", values: { ...from("team"), team: "soon" } },
]

export type BillingError = { code: "not-connected"; message: string }

export interface BillingProvider {
  readonly connected: boolean
  startCheckout(plan: PlanId): Promise<{ url: string }>
}

export const notConnectedBilling: BillingProvider = {
  connected: false,
  startCheckout: () => Promise.reject({ code: "not-connected", message: "결제 서비스가 아직 연결되지 않았어요." } satisfies BillingError),
}

export const billing: BillingProvider = notConnectedBilling
