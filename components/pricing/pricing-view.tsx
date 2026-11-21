import { Check, Clock3, HelpCircle, Minus } from "lucide-react"
import { COMPARISON, PLANS, type ComparisonValue } from "@/lib/billing/plans"
import { PlanCards, PricingNotice } from "./plan-cards"
import { PricingFaq } from "./pricing-faq"

export function PricingView() {
  const groups = [...new Set(COMPARISON.map(row => row.group))]
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-12 px-4 pt-12 pb-20 sm:px-6 lg:px-8">
      <header className="flex max-w-2xl flex-col gap-3">
        <p className="text-xs font-semibold tracking-[0.14em] text-link uppercase">Pricing</p>
        <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">요금제</h1>
        <p className="text-muted-foreground">감상과 편집은 무료예요. AI 자막이 필요할 때 플랜을 골라 주세요.</p>
      </header>

      <section aria-label="플랜" className="flex flex-col gap-4">
        <PricingNotice />
        <PlanCards headingLevel={2} />
      </section>

      <section aria-labelledby="compare-heading" className="flex flex-col gap-4">
        <h2 id="compare-heading" className="text-2xl font-semibold tracking-tight">플랜 비교</h2>
        <div className="relative overflow-x-auto rounded-2xl border border-border" role="region" aria-label="플랜 비교표, 가로로 스크롤" tabIndex={0}>
          <table className="w-full min-w-[40rem] border-collapse text-sm">
            <caption className="sr-only">플랜별 기능 비교. 포함, 미포함, 준비 중, 확정 전으로 표시해요.</caption>
            <thead className="bg-surface">
              <tr>
                <th scope="col" className="px-4 py-3 text-left font-medium text-muted-foreground">기능</th>
                {PLANS.map(plan => <th key={plan.id} scope="col" className="px-3 py-3 text-center font-semibold">{plan.name}</th>)}
              </tr>
            </thead>
            {groups.map(group => (
              <tbody key={group}>
                <tr className="border-t border-border bg-surface/50">
                  <th scope="colgroup" colSpan={PLANS.length + 1} className="px-4 py-2 text-left text-xs font-semibold tracking-wide text-muted-foreground">{group}</th>
                </tr>
                {COMPARISON.filter(row => row.group === group).map(row => (
                  <tr key={row.label} className="border-t border-border">
                    <th scope="row" className="px-4 py-3 text-left font-normal">{row.label}</th>
                    {PLANS.map(plan => <td key={plan.id} className="px-3 py-3 text-center"><Cell value={row.values[plan.id]} /></td>)}
                  </tr>
                ))}
              </tbody>
            ))}
          </table>
        </div>
      </section>

      <section aria-labelledby="faq-heading" className="flex flex-col gap-4">
        <h2 id="faq-heading" className="text-2xl font-semibold tracking-tight">자주 묻는 질문</h2>
        <PricingFaq />
      </section>
    </div>
  )
}

function Cell({ value }: { value: ComparisonValue }) {
  if (value === true) return <span className="inline-flex items-center gap-1 text-link"><Check className="size-4" aria-hidden /><span className="sr-only">포함</span></span>
  if (value === "soon") return <span className="inline-flex items-center gap-1 text-xs text-muted-foreground"><Clock3 className="size-3.5" aria-hidden />준비 중</span>
  if (value === "undecided") return <span className="inline-flex items-center gap-1 text-xs text-muted-foreground"><HelpCircle className="size-3.5" aria-hidden />확정 전</span>
  return <span className="inline-flex text-muted-foreground"><Minus className="size-4" aria-hidden /><span className="sr-only">미포함</span></span>
}
