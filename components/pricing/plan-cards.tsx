import Link from "next/link"
import { Check, Clock3 } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { PLANS, formatKrw, type PlanId } from "@/lib/billing/plans"
import { cn } from "@/lib/utils"

/** Plan cards. Paid plans cannot be bought yet: their button is disabled and says why. */
export function PlanCards({ currentPlan, headingLevel = 3 }: { currentPlan?: PlanId; headingLevel?: 2 | 3 }) {
  const Heading = headingLevel === 2 ? "h2" : "h3"
  return (
    <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {PLANS.map(plan => {
        const current = plan.id === currentPlan
        const hintId = `plan-${plan.id}-hint`
        return (
          <li key={plan.id} className={cn("relative flex flex-col gap-4 rounded-2xl border bg-card p-5", plan.recommended ? "border-ring shadow-lift" : "border-border")}>
            <div className="flex flex-wrap items-center gap-2">
              <Heading className="text-lg font-semibold">{plan.name}</Heading>
              {plan.recommended && <Badge>추천</Badge>}
              {current && <Badge variant="secondary">현재 이용 중</Badge>}
            </div>
            <p className="-mt-2 text-sm text-muted-foreground">{plan.tagline}</p>
            <p className="flex items-baseline gap-1">
              <span className="text-3xl font-semibold tracking-tight tabular-nums">{formatKrw(plan.monthlyKrw)}</span>
              <span className="text-sm text-muted-foreground">{plan.monthlyKrw ? "/ 월" : "계속 무료"}</span>
            </p>
            <ul className="flex flex-1 flex-col gap-2 text-sm">
              {plan.highlights.map(item => (
                <li key={item} className="flex items-start gap-2">
                  {item.includes("준비 중") ? <Clock3 className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden /> : <Check className="mt-0.5 size-4 shrink-0 text-link" aria-hidden />}
                  {item}
                </li>
              ))}
            </ul>
            {plan.monthlyKrw === 0 ? (
              current ? (
                <Button variant="outline" disabled>이용 중</Button>
              ) : (
                <Button variant={plan.recommended ? "default" : "outline"} nativeButton={false} render={<Link href="/dashboard" />}>무료로 시작하기</Button>
              )
            ) : (
              <div className="flex flex-col gap-1.5">
                <Button variant={plan.recommended ? "default" : "outline"} disabled aria-describedby={hintId}>결제 준비 중</Button>
                <p id={hintId} className="text-center text-xs text-muted-foreground">결제 연결 후 구독할 수 있어요.</p>
              </div>
            )}
          </li>
        )
      })}
    </ul>
  )
}

export function PricingNotice({ className }: { className?: string }) {
  return (
    <p className={cn("rounded-xl border border-border bg-surface px-4 py-3 text-sm text-muted-foreground", className)}>
      <strong className="font-medium text-foreground">출시 전 임시 가격이에요.</strong> AI 기능은 서버 연결 후 제공되며, 제공량은 확정 후 안내해요.
    </p>
  )
}
