import type { Metadata } from "next"
import { PricingView } from "@/components/pricing/pricing-view"

export const metadata: Metadata = {
  title: "요금제",
  description: "감상과 편집은 무료, AI 자막은 필요한 만큼. 출시 전 임시 가격이에요.",
}

export default function PricingPage() {
  return <PricingView />
}
