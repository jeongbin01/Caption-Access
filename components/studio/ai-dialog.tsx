"use client"

import { useId, useState } from "react"
import { CircleOff, LockKeyhole, ShieldCheck, Sparkles } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { AI_FEATURES, captionAi, type AiFeature } from "@/lib/ai/types"

const PLAN_LABEL = { free: "무료 체험", starter: "Starter", "creator-pro": "Creator Pro" } as const

/**
 * AI caption request. No AI service is connected yet, so this dialog explains
 * exactly what would happen and keeps the request button disabled — it never
 * simulates processing.
 */
export function AiRequestDialog({ trigger, open, onOpenChange }: { trigger?: React.ReactElement; open?: boolean; onOpenChange?: (open: boolean) => void }) {
  const [features, setFeatures] = useState<AiFeature[]>(["transcription", "diarization", "sound-description", "music-description"])
  const groupId = useId()
  const toggle = (feature: AiFeature) => setFeatures(list => (list.includes(feature) ? list.filter(f => f !== feature) : [...list, feature]))

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {trigger && <DialogTrigger render={trigger} />}
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><Sparkles className="size-4 text-link" aria-hidden /> AI 자막 생성 요청</DialogTitle>
          <DialogDescription>AI가 만든 결과는 바로 적용되지 않고, 검토 화면에서 직접 확인·수정한 뒤에만 프로젝트에 반영돼요.</DialogDescription>
        </DialogHeader>

        <div role="status" className="flex items-start gap-2.5 rounded-lg border border-border bg-surface p-3 text-sm">
          <CircleOff className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
          <div>
            <p className="font-medium">AI 서비스 미연결 · {captionAi.name}</p>
            <p className="mt-0.5 text-xs text-muted-foreground">이 미리보기에는 음성 인식 서버가 연결되어 있지 않아 요청을 보낼 수 없어요. 처리된 것처럼 보이는 결과도 만들지 않아요. 지금은 직접 입력하거나 SRT·VTT 파일을 가져와 편집할 수 있어요.</p>
          </div>
        </div>

        <fieldset className="flex flex-col gap-2" aria-describedby={`${groupId}-hint`}>
          <legend className="mb-1 text-sm font-medium">요청할 작업</legend>
          <p id={`${groupId}-hint`} className="-mt-1 mb-1 text-xs text-muted-foreground">연결 후 사용할 작업을 미리 골라 둘 수 있어요. 일부 기능은 유료 요금제에서 제공될 예정이에요.</p>
          {AI_FEATURES.map(feature => {
            const id = `${groupId}-${feature.id}`
            return (
              <label key={feature.id} htmlFor={id} className="flex cursor-pointer items-start gap-2.5 rounded-lg border border-border p-2.5 has-checked:border-ring has-checked:bg-accent/40">
                <input id={id} type="checkbox" className="mt-0.5 size-4 accent-(--primary)" checked={features.includes(feature.id)} onChange={() => toggle(feature.id)} />
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1.5 text-sm font-medium">{feature.label}<Badge variant="outline" className="text-[10px]">{PLAN_LABEL[feature.minimumPlan]}</Badge></span>
                  <span className="block text-xs text-muted-foreground">{feature.description}</span>
                </span>
              </label>
            )
          })}
        </fieldset>

        <div className="flex flex-col gap-2 rounded-lg border border-border p-3 text-xs text-muted-foreground">
          <p className="flex items-center gap-1.5 font-medium text-foreground"><LockKeyhole className="size-3.5" aria-hidden /> 연결 후 업로드 전 동의 절차</p>
          <ul className="list-disc space-y-1 pl-5">
            <li>영상의 <strong className="text-foreground">음성 트랙</strong>만 암호화해 전송하고, 화면은 보내지 않는 것을 기본으로 해요.</li>
            <li>원본 파일은 처리 후 7일 이내 자동 삭제하고, 자막 텍스트는 구독이 끝나도 계속 보고 내보낼 수 있어요.</li>
            <li>사용량(분)은 서버에서 계산·검증하며, 요청 전에 예상 사용량을 보여 드려요.</li>
          </ul>
          <p className="flex items-center gap-1.5"><ShieldCheck className="size-3.5" aria-hidden /> 동의하기 전에는 어떤 파일도 업로드되지 않아요.</p>
        </div>

        <DialogFooter>
          <DialogClose render={<Button variant="outline" />}>닫기</DialogClose>
          <Button disabled={!captionAi.connected || features.length === 0} aria-describedby={`${groupId}-why`}>
            <Sparkles aria-hidden /> 요청하기
          </Button>
        </DialogFooter>
        <p id={`${groupId}-why`} className="-mt-2 text-right text-xs text-muted-foreground">서버 연결 후 사용할 수 있어요.</p>
      </DialogContent>
    </Dialog>
  )
}
