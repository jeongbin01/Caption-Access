"use client"

import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion"

const FAQ = [
  { q: "지금 결제할 수 있나요?", a: "아직은 안 돼요. 결제 서비스를 연결하기 전이라 유료 플랜 버튼이 꺼져 있어요. 연결 전에는 어떤 요금도 청구되지 않아요." },
  { q: "무료로 쓸 수 있는 기능은 무엇인가요?", a: "자막 스타일·UI 테마 설정, 내 영상 재생, 자막 편집과 SRT·VTT 내보내기는 지금 무료로 쓸 수 있어요." },
  { q: "AI 기능은 언제 쓸 수 있나요?", a: "음성 인식 서버를 연결한 뒤에 제공해요. 그전까지 AI 기능은 화면에 ‘미연결’로 표시돼요." },
  { q: "월 AI 처리 시간은 얼마나 되나요?", a: "처리 원가를 검증한 뒤 확정해요. 사용량은 서버에서 계산하고, 요청 전에 예상 사용량을 보여 드릴 예정이에요." },
  { q: "구독을 끝내면 자막은 어떻게 되나요?", a: "만든 자막은 계속 보고 내보낼 수 있도록 설계하고 있어요." },
]

export function PricingFaq() {
  return (
    <Accordion className="rounded-2xl border border-border bg-card px-5">
      {FAQ.map(item => (
        <AccordionItem key={item.q} value={item.q}>
          <AccordionTrigger className="min-h-12 py-3 text-base">{item.q}</AccordionTrigger>
          <AccordionContent className="text-muted-foreground">{item.a}</AccordionContent>
        </AccordionItem>
      ))}
    </Accordion>
  )
}
