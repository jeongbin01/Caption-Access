"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useEffect, useId, useState } from "react"
import { CircleAlert, CircleOff, CloudUpload, Loader2, LockKeyhole, ShieldCheck, Sparkles } from "lucide-react"
import { toast } from "sonner"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { formatSeconds } from "@/lib/ai/jobs"
import { AI_FEATURES, type AiFeature } from "@/lib/ai/types"
import { ai } from "@/lib/ai/use-caption-jobs"
import { ApiError } from "@/lib/api"
import type { AiServiceStatus, AiUsage } from "@/lib/api/ai"
import { MEDIA_RETENTION_DAYS } from "@/lib/api/media"
import { cloudFileName, useCloudMedia } from "@/lib/studio/cloud-media"
import { usePlayhead, useStudio } from "@/lib/studio/store"
import { OPEN_CLOUD_MEDIA_EVENT } from "./cloud-media-dialog"

const PLAN_LABEL = { free: "무료 체험", starter: "Starter", "creator-pro": "Creator Pro" } as const
/** Whisper (STEP 01) recognizes these and more; sound/music captions are written in Korean or English. */
const LANGUAGES = [
  { value: "auto", label: "자동 감지" }, { value: "ko", label: "한국어" }, { value: "en", label: "영어" },
  { value: "ja", label: "일본어" }, { value: "zh", label: "중국어" }, { value: "es", label: "스페인어" }, { value: "fr", label: "프랑스어" }, { value: "de", label: "독일어" },
]
/** Fired after a job is created, so the studio's AI panel refreshes right away. */
export const AI_REQUESTED_EVENT = "caption-access:ai-requested"
const CC_FEATURES: AiFeature[] = ["transcription", "diarization", "sound-description", "music-description"]

type ServiceState = { status: "loading" } | { status: "unavailable"; reason: string } | { status: "ready"; service: AiServiceStatus }

/**
 * AI caption request. The server decides what can run: while no speech-recognition model is
 * installed every feature is "준비 중" and the request button stays disabled — nothing is
 * simulated. A request uses the newest file uploaded to this project (클라우드 파일).
 */
export function AiRequestDialog({ trigger, open, onOpenChange, onRequested, busy = false }: {
  trigger?: React.ReactElement; open?: boolean; onOpenChange?: (open: boolean) => void
  /** Called with the new (or, for a repeated key, existing) job id. */
  onRequested?: (jobId: string) => void
  /** A job for this project is still running: a second request would be refused. */
  busy?: boolean
}) {
  const [internalOpen, setInternalOpen] = useState(false)
  const isOpen = open ?? internalOpen
  const setOpen = (value: boolean) => (onOpenChange ?? setInternalOpen)(value)
  const [features, setFeatures] = useState<AiFeature[]>(["transcription"])
  const [fetched, setService] = useState<ServiceState>({ status: "loading" })
  const [sending, setSending] = useState(false)
  const [usage, setUsage] = useState<AiUsage | null>(null)
  const [sourceLanguage, setSourceLanguage] = useState<string | null>(null)
  const playingSeconds = usePlayhead(s => s.duration)
  const projectId = useStudio(s => s.project?.id ?? "")
  const projectLanguage = useStudio(s => s.project?.language ?? "ko")
  const language = sourceLanguage ?? (LANGUAGES.some(l => l.value === projectLanguage) ? projectLanguage : "auto")
  const location = useStudio(s => s.location)
  const media = useCloudMedia(s => s.items?.[0] ?? null)
  const groupId = useId()

  const router = useRouter()

  useEffect(() => {
    if (!isOpen || location === undefined) return
    const controller = new AbortController()
    ai.status(controller.signal).then(
      s => setService({ status: "ready", service: s }),
      error => !controller.signal.aborted && setService({ status: "unavailable", reason: error instanceof ApiError ? error.message : "AI 서비스 상태를 확인하지 못했어요." }),
    )
    ai.usage(controller.signal).then(setUsage, () => setUsage(null))
    return () => controller.abort()
  }, [isOpen, location])

  const service: ServiceState = location === undefined ? { status: "unavailable", reason: "로그인하면 AI 자막을 요청할 수 있어요." } : fetched
  const ready = (id: AiFeature) => service.status === "ready" && service.service.features.some(f => f.id === id && f.ready)
  const available = service.status === "ready" && service.service.available
  const toggle = (feature: AiFeature) => setFeatures(list => (list.includes(feature) ? list.filter(f => f !== feature) : [...list, feature]))

  const blocker =
    service.status === "loading" ? "AI 서비스 상태를 확인하는 중이에요."
    : service.status === "unavailable" ? service.reason
    : !available ? "음성 인식 모델이 아직 준비 중이에요."
    : location !== "cloud" ? "계정에 저장된 프로젝트에서만 요청할 수 있어요."
    : !media ? "먼저 ‘클라우드 파일’에서 영상이나 음성을 올려 주세요."
    : features.length === 0 ? "작업을 하나 이상 골라 주세요."
    : features.some(f => !ready(f)) ? "준비 중인 작업은 빼고 요청해 주세요."
    : features.includes("diarization") && !features.includes("transcription") ? "화자 분리는 음성 인식과 함께 골라 주세요."
    : busy ? "이 프로젝트에서 진행 중인 AI 작업이 끝난 뒤 요청할 수 있어요."
    : usage?.limit_seconds != null && usage.limit_seconds - usage.settled_seconds - usage.reserved_seconds <= 0 ? "이번 달 AI 사용 가능 시간을 모두 썼어요."
    : null

  const request = async () => {
    if (blocker || !media) return
    setSending(true)
    try {
      const job = await ai.create(projectId, { media_id: media.id, features, source_language: language, idempotency_key: crypto.randomUUID() })
      toast.success("AI 분석을 요청했어요.", { description: "진행 상황은 스튜디오의 AI 탭과 AI 작업 화면에서 볼 수 있어요.", action: { label: "작업 화면", onClick: () => router.push("/jobs") } })
      onRequested?.(job.id)
      window.dispatchEvent(new CustomEvent(AI_REQUESTED_EVENT, { detail: job.id }))
      setOpen(false)
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : "AI 작업을 요청하지 못했어요.")
    } finally {
      setSending(false)
    }
  }

  return (
    <Dialog open={isOpen} onOpenChange={setOpen}>
      {trigger && <DialogTrigger render={trigger} />}
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><Sparkles className="size-4 text-link" aria-hidden /> AI 자막 생성 요청</DialogTitle>
          <DialogDescription>AI 결과는 직접 검토한 뒤에만 반영돼요.</DialogDescription>
        </DialogHeader>

        {!available && (
          <div role="status" className="flex items-start gap-2.5 rounded-lg border border-border bg-surface p-3 text-sm">
            {service.status === "loading" ? <Loader2 className="mt-0.5 size-4 shrink-0 animate-spin text-muted-foreground" aria-hidden /> : <CircleOff className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />}
            <div>
              <p className="font-medium">{service.status === "loading" ? "확인 중" : "AI 자막 서비스 준비 중"}</p>
              <p className="mt-0.5 text-xs text-muted-foreground">{service.status === "unavailable" ? service.reason : "음성 인식 모델이 아직 연결되지 않았어요. 지금은 직접 입력하거나 자막 파일을 가져와 주세요."}</p>
            </div>
          </div>
        )}

        <div className="flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-1 text-sm font-medium" htmlFor={`${groupId}-lang`}>
            음성 언어
            <select id={`${groupId}-lang`} className="h-8 rounded-md border border-input bg-background px-2 text-sm" value={language} onChange={e => setSourceLanguage(e.target.value)}>
              {LANGUAGES.map(l => <option key={l.value} value={l.value}>{l.label}</option>)}
            </select>
          </label>
          <Button variant="outline" size="sm" disabled={!CC_FEATURES.every(ready)} onClick={() => setFeatures(CC_FEATURES)}>
            <Sparkles aria-hidden /> 전체 CC 자막 분석 선택
          </Button>
        </div>
        <p className="-mt-2 text-xs text-muted-foreground">효과음·음악 자막 문구는 한국어(한국어 음성일 때)나 영어로 만들어져요.</p>

        <fieldset className="flex flex-col gap-2" aria-describedby={`${groupId}-hint`}>
          <legend className="mb-1 text-sm font-medium">요청할 작업</legend>
          <p id={`${groupId}-hint`} className="-mt-1 mb-1 text-xs text-muted-foreground">준비된 작업만 요청할 수 있어요.</p>
          {AI_FEATURES.map(feature => {
            const id = `${groupId}-${feature.id}`
            const isReady = ready(feature.id)
            return (
              <label key={feature.id} htmlFor={id} className="flex cursor-pointer items-start gap-2.5 rounded-lg border border-border p-2.5 has-checked:border-ring has-checked:bg-accent/40 has-disabled:cursor-not-allowed has-disabled:opacity-70">
                <input id={id} type="checkbox" className="mt-0.5 size-4 accent-(--primary)" checked={isReady && features.includes(feature.id)} disabled={!isReady} onChange={() => toggle(feature.id)} />
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-1.5 text-sm font-medium">
                    {feature.label}
                    <Badge variant="outline" className="text-[10px]">{PLAN_LABEL[feature.minimumPlan]}</Badge>
                    {!isReady && <Badge variant="secondary" className="text-[10px]">준비 중</Badge>}
                  </span>
                  <span className="block text-xs text-muted-foreground">{feature.description}</span>
                </span>
              </label>
            )
          })}
        </fieldset>

        <div className="flex flex-col gap-2 rounded-lg border border-border p-3 text-xs text-muted-foreground">
          <p className="flex items-center gap-1.5 font-medium text-foreground"><LockKeyhole className="size-3.5" aria-hidden /> 처리할 파일</p>
          <p>{media ? <>클라우드 파일 ‘{cloudFileName(media)}’의 <strong className="text-foreground">음성</strong>만 추출해 처리해요.</> : "클라우드에 올린 파일이 없어요. 영상 아래 ‘클라우드 파일’에서 먼저 올려 주세요."}</p>
          <ul className="list-disc space-y-1 pl-5">
            <li>원본 파일은 올린 날부터 {MEDIA_RETENTION_DAYS}일 뒤 자동 삭제되고, AI 작업 중에는 지워지지 않게 보호돼요.</li>
            <li>사용량은 서버가 실제 길이로 계산해요. 실패하거나 취소한 작업은 사용량에 포함되지 않아요.</li>
            {service.status === "ready" && <li>한 번에 최대 {formatSeconds(service.service.max_media_seconds)} 길이까지 분석해요.</li>}
          </ul>
          <p className="flex items-center gap-1.5"><ShieldCheck className="size-3.5" aria-hidden /> 업로드 동의 없이는 어떤 파일도 처리되지 않아요.</p>
        </div>

        <div className="rounded-lg border border-border p-3 text-xs" aria-label="AI 사용량">
          <p className="font-medium text-foreground">이번 달 AI 사용량</p>
          {usage ? (
            <p className="mt-1 text-muted-foreground">
              정산 {formatSeconds(usage.settled_seconds)} · 처리 중 예약 {formatSeconds(usage.reserved_seconds)}
              {usage.limit_seconds == null ? " · 월 한도는 아직 정해지지 않았어요" : ` · 남은 시간 ${formatSeconds(Math.max(0, usage.limit_seconds - usage.settled_seconds - usage.reserved_seconds))}`}
            </p>
          ) : <p className="mt-1 text-muted-foreground">사용량을 불러오지 못했어요.</p>}
          {playingSeconds > 0 && <p className="mt-1 text-muted-foreground">지금 재생 중인 파일 길이: {formatSeconds(playingSeconds)} (실제 사용량은 서버가 올린 파일로 계산해요)</p>}
        </div>

        <DialogFooter>
          <DialogClose render={<Button variant="outline" />}>닫기</DialogClose>
          {available && location === "cloud" && <Button variant="ghost" nativeButton={false} render={<Link href="/jobs" />}>작업 상태</Button>}
          <Button disabled={blocker !== null || sending} aria-describedby={`${groupId}-why`} onClick={() => void request()}>
            {sending ? <Loader2 className="animate-spin" aria-hidden /> : <Sparkles aria-hidden />} 요청하기
          </Button>
        </DialogFooter>
        {blocker && (
          <div id={`${groupId}-why`} role="status" className="-mt-1 flex flex-wrap items-center gap-2 rounded-lg border border-ring/60 bg-accent/40 p-3 text-sm">
            <CircleAlert className="size-4 shrink-0 text-link" aria-hidden />
            <span className="min-w-0 flex-1 font-medium">{blocker}</span>
            {!media && location === "cloud" && available && (
              <Button size="sm" onClick={() => { setOpen(false); window.dispatchEvent(new Event(OPEN_CLOUD_MEDIA_EVENT)) }}>
                <CloudUpload aria-hidden /> 클라우드 파일 열기
              </Button>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}
