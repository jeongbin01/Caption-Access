"use client"

import { useId, useMemo, useRef, useState } from "react"
import { CircleAlert, CircleCheck, Loader2, PlayCircle, RotateCcw, Sparkles, Trash2, Undo2, UserRound, WifiOff, X } from "lucide-react"
import { toast } from "sonner"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Progress } from "@/components/ui/progress"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { isActiveJob } from "@/lib/ai/jobs"
import {
  aiSpeakers, buildProposals, COMPARE_LABEL, FAILED_STAGE_LABEL, filterProposals, isApplied, planApply, REVIEW_REASON_LABEL,
  scoreLabel, STAGE_LABEL, type ApplyMode, type Proposal, type ReviewFilter,
} from "@/lib/ai/review"
import { JOB_STATUS_LABEL } from "@/lib/ai/types"
import { useAiReview } from "@/lib/ai/use-ai-review"
import { formatClock } from "@/lib/captions/format"
import type { CueKind } from "@/lib/captions/types"
import { formatTimeInput, parseTimeInput } from "@/lib/studio/quality"
import { player, playheadStore, selectCues, studioActions, studioStore, useStudio } from "@/lib/studio/store"
import { cn } from "@/lib/utils"
import { AiRequestDialog } from "./ai-dialog"
import { KIND_META } from "./segment-list"

const PAGE = 80
const MODE_ITEMS = [{ value: "merge", label: "기존 자막과 병합" }, { value: "replace", label: "기존 자막 교체" }]
const KIND_ITEMS = (Object.keys(KIND_META) as CueKind[]).map(k => ({ value: k, label: KIND_META[k].label }))
const SOURCE_LABEL: Record<string, string> = { speech: "음성 인식", "sound-event": "효과음 인식", "music-detection": "음악 인식" }

type FilterKey = "all" | CueKind | "review" | "warnings" | "applied" | "unapplied" | "discarded" | `speaker:${string}`
const toFilter = (key: FilterKey): ReviewFilter =>
  key.startsWith("speaker:") ? { type: "speaker", speaker: key.slice(8) }
  : key === "dialogue" || key === "effect" || key === "music" ? { type: "kind", kind: key }
  : { type: key as Exclude<ReviewFilter["type"], "kind" | "speaker"> } as ReviewFilter

/**
 * AI caption review inside the studio: the running job's real stage and progress, then the fused
 * CC proposal to filter, compare with the project's captions, edit, apply (one undo step, saved to
 * the server before it is shown as applied) or discard. Nothing is applied automatically.
 */
export function AiReviewPanel({ className }: { className?: string }) {
  const projectId = useStudio(s => s.project?.id)
  const location = useStudio(s => s.location)
  const cues = useStudio(selectCues)
  const review = useAiReview(location === "cloud" ? projectId : undefined)
  const { latest, result } = review
  const [requestOpen, setRequestOpen] = useState(false)
  const [filterKey, setFilterKey] = useState<FilterKey>("all")
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [mode, setMode] = useState<ApplyMode>("merge")
  const [busy, setBusy] = useState(false)
  const [confirm, setConfirm] = useState<{ kind: "replace" | "discard-all"; ids: string[] } | null>(null)
  const [limit, setLimit] = useState(PAGE)
  /** Last action, read out with the job stage by the live region below. */
  const [announce, setAnnounce] = useState("")
  const ids = { mode: useId(), filter: useId() }

  const ready = result.status === "ready" ? result.result : null
  const duration = ready?.summary?.media_seconds ?? null
  const proposals = useMemo(() => (ready ? buildProposals(ready.captions, cues, review.edits, review.names, duration) : []), [ready, cues, review.edits, review.names, duration])
  const visible = useMemo(() => filterProposals(proposals, toFilter(filterKey), review.discarded), [proposals, filterKey, review.discarded])
  const speakers = useMemo(() => (ready ? aiSpeakers(ready.captions) : []), [ready])
  const counts = useMemo(() => {
    const c = { applied: 0, new: 0, duplicate: 0, conflict: 0, blocked: 0 }
    for (const p of proposals) {
      if (review.discarded.has(p.id)) continue
      if (isApplied(p)) c.applied++
      else if (p.status === "duplicate") c.duplicate++
      else if (p.status === "conflict") c.conflict++
      else c.new++
      if (p.blocking.length) c.blocked++
    }
    return c
  }, [proposals, review.discarded])

  // Screen readers hear stage changes (the text changes per stage, not per progress tick).
  const stageText = latest ? (latest.status === "processing" && latest.stage ? STAGE_LABEL[latest.stage] : JOB_STATUS_LABEL[latest.status]) : ""

  if (location !== "cloud") {
    return (
      <section aria-label="AI 자막" className={cn("flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-border p-6 text-center", className)}>
        <Sparkles className="size-6 text-muted-foreground" aria-hidden />
        <p className="text-sm font-medium">계정에 저장된 프로젝트에서 AI 자막을 쓸 수 있어요</p>
        <p className="text-xs text-muted-foreground">로그인하면 이 프로젝트를 계정에 저장하고 AI 분석을 요청할 수 있어요.</p>
      </section>
    )
  }

  const chosen = (list: Proposal[]) => list.filter(p => !review.discarded.has(p.id))

  const apply = async (list: Proposal[], how: ApplyMode) => {
    const existing = selectCues(studioStore.getState())
    const plan = planApply(existing, chosen(list), how)
    const skippedText = [plan.skipped.duplicate && `중복 ${plan.skipped.duplicate}개`, plan.skipped.already && `이미 적용 ${plan.skipped.already}개`, plan.skipped.blocked && `수정 필요 ${plan.skipped.blocked}개`].filter(Boolean).join(", ")
    if (!plan.applied.length) return void toast.info("적용할 새 자막이 없어요.", { description: skippedText || undefined })
    setBusy(true)
    const saved = await studioActions.applyAndSave(plan.cues)
    if (!saved.ok) {
      setBusy(false)
      return void toast.error("적용하지 못했어요. 기존 자막은 그대로예요.", { description: saved.error })
    }
    const recordError = await review.decide({ applied: plan.applied })
    setBusy(false)
    setSelected(new Set())
    const message = `AI 자막 ${plan.applied.length}개를 ${how === "replace" ? "기존 자막 대신 " : ""}적용하고 저장했어요.`
    setAnnounce(message)
    toast.success(message, { description: skippedText ? `건너뜀: ${skippedText}` : undefined, action: { label: "실행 취소", onClick: () => studioActions.undo() } })
    if (recordError) toast.warning("자막은 저장했지만 적용 기록을 남기지 못했어요.", { description: recordError })
  }

  const discard = async (list: string[]) => {
    setBusy(true)
    const error = await review.decide({ discarded: list })
    setBusy(false)
    setSelected(new Set())
    if (error) return void toast.error(error)
    toast.success(`제안 ${list.length}개를 폐기했어요.`, { description: "폐기됨 필터에서 다시 되살릴 수 있어요." })
  }

  const restore = async (id: string) => {
    const error = await review.decide({ reset: [id] })
    if (error) toast.error(error)
  }

  const renameSpeaker = (from: string, to: string) => {
    const current = review.names[from]?.trim() || from
    const next = to.trim().slice(0, 20)
    if (!next || next === current) return
    review.renameSpeaker(from, next)
    // Captions already applied with the old name follow in the editor (one undo step).
    if (selectCues(studioStore.getState()).some(c => c.speaker === current && c.id.startsWith("ai-"))) {
      const error = studioActions.edit({ type: "renameSpeaker", from: current, to: next })
      if (error) toast.error(error)
    }
  }

  const filterItems = [
    { value: "all", label: "전체" }, { value: "dialogue", label: "음성" }, { value: "effect", label: "효과음" }, { value: "music", label: "음악" },
    ...speakers.map(s => ({ value: `speaker:${s.name}`, label: review.names[s.name] || s.name })),
    { value: "review", label: "검토 필요" }, { value: "warnings", label: "품질 경고" }, { value: "applied", label: "적용된 자막" },
    { value: "unapplied", label: "미적용 자막" }, { value: "discarded", label: "폐기됨" },
  ]
  const unapplied = chosen(proposals).filter(p => !isApplied(p))
  const selectedList = proposals.filter(p => selected.has(p.id))
  const allVisibleSelected = visible.length > 0 && visible.slice(0, limit).every(p => selected.has(p.id))
  const failedStages = ready?.summary?.failed_stages ?? []

  return (
    <section aria-label="AI 자막" className={cn("flex min-h-0 flex-col gap-2 overflow-y-auto rounded-xl border border-border bg-card p-3", className)}>
      <p className="sr-only" role="status" aria-live="polite">{stageText ? `AI 분석: ${stageText}. ` : ""}{announce}</p>
      <div className="flex items-center gap-2">
        <h2 className="flex items-center gap-1.5 text-sm font-semibold"><Sparkles className="size-4 text-link" aria-hidden /> AI 자막</h2>
        <Button size="sm" className="ml-auto" disabled={review.running} onClick={() => setRequestOpen(true)}>
          <Sparkles aria-hidden /> AI 분석
        </Button>
      </div>
      <AiRequestDialog open={requestOpen} onOpenChange={setRequestOpen} busy={review.running} onRequested={() => review.jobs.refresh()} />

      {review.jobs.state.status === "ready" && review.jobs.state.stale && (
        <p role="alert" className="flex items-center gap-1.5 rounded-lg border border-border bg-surface p-2 text-xs"><WifiOff className="size-3.5" aria-hidden /> 연결이 끊겨 마지막으로 확인한 상태를 보여 줘요. 다시 연결되면 자동으로 갱신돼요.</p>
      )}
      {review.jobs.state.status === "error" && (
        <div role="alert" className="flex items-center gap-2 rounded-lg border border-destructive/40 p-2 text-xs">
          <CircleAlert className="size-4 text-destructive" aria-hidden /> {review.jobs.state.message}
          <Button size="xs" variant="outline" className="ml-auto" onClick={review.jobs.retry}>다시 시도</Button>
        </div>
      )}

      {!latest && review.jobs.state.status === "ready" && (
        <p className="rounded-lg border border-dashed border-border p-4 text-center text-xs text-muted-foreground">아직 이 프로젝트에서 요청한 AI 분석이 없어요. ‘AI 분석’으로 시작하세요.</p>
      )}

      {latest && <JobCard job={latest} stageText={stageText} onCancel={review.jobs.cancelJob} onRetry={review.jobs.retryJob} partialStages={failedStages} />}

      {result.status === "loading" && <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><Loader2 className="size-3.5 animate-spin" aria-hidden /> 결과를 불러오는 중…</p>}
      {result.status === "error" && (
        <div role="alert" className="flex items-center gap-2 rounded-lg border border-destructive/40 p-2 text-xs">
          <CircleAlert className="size-4 text-destructive" aria-hidden /> {result.message}
          <Button size="xs" variant="outline" className="ml-auto" onClick={review.reloadResult}>다시 불러오기</Button>
        </div>
      )}

      {ready && !ready.summary && (
        <p role="alert" className="rounded-lg border border-border p-3 text-xs">이 결과는 통합 CC 자막이 없어요(통합 전 결과이거나 통합에 실패했어요). 단계별 원본은 서버에 보관돼 있어요.</p>
      )}

      {ready?.summary && (
        <>
          {ready.summary.total === 0 ? (
            <p className="rounded-lg border border-border bg-surface p-3 text-xs">분석은 끝났지만 감지된 음성·효과음·음악이 없어요. 무음이거나 모델이 인식할 수 없는 소리일 수 있어요.</p>
          ) : (
            <dl className="grid grid-cols-3 gap-1.5 text-center text-xs" aria-label="AI 결과 요약">
              {[
                ["전체", ready.summary.total], ["음성", ready.summary.dialogue], ["화자", ready.summary.speakers],
                ["효과음", ready.summary.effect], ["음악", ready.summary.music], ["검토 필요", ready.summary.needs_review],
                ["품질 경고", ready.summary.warnings + ready.summary.errors], ["적용됨", counts.applied], ["폐기됨", review.discarded.size],
              ].map(([label, value]) => (
                <div key={label} className="rounded-lg border border-border px-1 py-1.5">
                  <dt className="text-muted-foreground">{label}</dt>
                  <dd className="text-base font-semibold tabular-nums">{value}</dd>
                </div>
              ))}
            </dl>
          )}
          {ready.summary.total > 0 && (
            <p className="text-xs text-muted-foreground">
              기존 자막과 비교: 새 자막 {counts.new} · 중복 {counts.duplicate} · 대사 시간 겹침 {counts.conflict}{counts.blocked ? ` · 수정 필요 ${counts.blocked}` : ""}
            </p>
          )}

          {speakers.length > 0 && (
            <fieldset className="flex flex-col gap-1.5 rounded-lg border border-border p-2">
              <legend className="px-1 text-xs font-medium">화자 이름</legend>
              <p className="text-[11px] text-muted-foreground">AI는 목소리만 구분해요. 누구인지는 직접 정해 주세요.</p>
              {speakers.map(s => (
                <SpeakerRow key={s.name} name={s.name} label={s.label} count={s.count} value={review.names[s.name] ?? ""} onCommit={to => renameSpeaker(s.name, to)} />
              ))}
            </fieldset>
          )}

          {ready.summary.total > 0 && (
            <>
              <div className="flex flex-wrap items-end gap-2">
                <div className="flex flex-col gap-1">
                  <Label htmlFor={ids.filter} className="text-xs">보기</Label>
                  <Select items={filterItems} value={filterKey} onValueChange={value => { if (value) { setFilterKey(value as FilterKey); setLimit(PAGE) } }}>
                    <SelectTrigger id={ids.filter} size="sm" className="w-40"><SelectValue /></SelectTrigger>
                    <SelectContent>{filterItems.map(f => <SelectItem key={f.value} value={f.value}>{f.label}</SelectItem>)}</SelectContent>
                  </Select>
                </div>
                <div className="flex flex-col gap-1">
                  <Label htmlFor={ids.mode} className="text-xs">적용 방식</Label>
                  <Select items={MODE_ITEMS} value={mode} onValueChange={value => value && setMode(value as ApplyMode)}>
                    <SelectTrigger id={ids.mode} size="sm" className="w-40"><SelectValue /></SelectTrigger>
                    <SelectContent>{MODE_ITEMS.map(m => <SelectItem key={m.value} value={m.value}>{m.label}</SelectItem>)}</SelectContent>
                  </Select>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-1.5 rounded-lg bg-surface p-1.5">
                <label className="flex items-center gap-1.5 text-xs">
                  <input type="checkbox" className="size-4 accent-(--primary)" checked={allVisibleSelected} disabled={!visible.length}
                    onChange={e => setSelected(e.target.checked ? new Set([...selected, ...visible.slice(0, limit).map(p => p.id)]) : new Set())} />
                  보이는 항목 선택
                </label>
                <span className="text-xs text-muted-foreground tabular-nums" aria-live="polite">선택 {selected.size}개</span>
                <div className="ml-auto flex flex-wrap gap-1">
                  <Button size="xs" disabled={busy || !selected.size} onClick={() => (mode === "replace" ? setConfirm({ kind: "replace", ids: [...selected] }) : void apply(selectedList, "merge"))}>선택 적용</Button>
                  <Button size="xs" variant="outline" disabled={busy || !unapplied.length} onClick={() => (mode === "replace" ? setConfirm({ kind: "replace", ids: unapplied.map(p => p.id) }) : void apply(unapplied, "merge"))}>전체 적용</Button>
                  <Button size="xs" variant="ghost" disabled={busy || !selected.size} onClick={() => void discard([...selected])}>선택 폐기</Button>
                  <Button size="xs" variant="ghost" disabled={busy || !unapplied.length} onClick={() => setConfirm({ kind: "discard-all", ids: unapplied.map(p => p.id) })}>전체 폐기</Button>
                </div>
              </div>

              <p className="text-xs text-muted-foreground tabular-nums">{visible.length}개 표시</p>
              <ul className="flex flex-col gap-1.5" aria-label="AI 제안 자막">
                {visible.slice(0, limit).map(p => (
                  <ProposalItem
                    key={p.id} proposal={p} discarded={review.discarded.has(p.id)} selected={selected.has(p.id)} busy={busy}
                    speakers={speakers.map(s => s.name)} names={review.names}
                    onSelect={on => setSelected(prev => { const next = new Set(prev); if (on) next.add(p.id); else next.delete(p.id); return next })}
                    onApply={() => (mode === "replace" ? setConfirm({ kind: "replace", ids: [p.id] }) : void apply([p], "merge"))}
                    onDiscard={() => void discard([p.id])} onRestore={() => void restore(p.id)}
                    onEdit={patch => review.editProposal(p.id, patch)} onReset={() => review.resetProposal(p.id)}
                  />
                ))}
              </ul>
              {visible.length > limit && <Button size="sm" variant="outline" onClick={() => setLimit(n => n + PAGE)}>더 보기 ({visible.length - limit}개 남음)</Button>}
            </>
          )}
        </>
      )}

      <Dialog open={confirm !== null} onOpenChange={open => !open && setConfirm(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{confirm?.kind === "replace" ? "기존 자막을 AI 자막으로 바꿀까요?" : "AI 제안을 모두 폐기할까요?"}</DialogTitle>
            <DialogDescription>
              {confirm?.kind === "replace"
                ? `지금 프로젝트의 자막 ${cues.length}개가 선택한 AI 자막 ${confirm.ids.length}개로 바뀌어요. 실행 취소(Ctrl+Z)로 되돌릴 수 있어요.`
                : `적용하지 않은 제안 ${confirm?.ids.length ?? 0}개를 폐기해요. 프로젝트 자막은 바뀌지 않고, 폐기됨 필터에서 되살릴 수 있어요.`}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>취소</DialogClose>
            <Button variant={confirm?.kind === "replace" ? "destructive" : "default"} onClick={() => {
              const current = confirm
              setConfirm(null)
              if (!current) return
              if (current.kind === "replace") void apply(proposals.filter(p => current.ids.includes(p.id)), "replace")
              else void discard(current.ids)
            }}>{confirm?.kind === "replace" ? "교체하기" : "폐기하기"}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  )
}

function JobCard({ job, stageText, onCancel, onRetry, partialStages }: {
  job: NonNullable<ReturnType<typeof useAiReview>["latest"]>; stageText: string; partialStages: string[]
  onCancel: (id: string) => Promise<string | null>; onRetry: (id: string) => Promise<string | null>
}) {
  const active = isActiveJob(job)
  const percent = job.status === "processing" && typeof job.progress === "number" ? Math.round(job.progress * 100) : null
  const run = async (fn: (id: string) => Promise<string | null>, done: string) => {
    const error = await fn(job.id)
    if (error) toast.error(error)
    else toast.success(done)
  }
  return (
    <div className="flex flex-col gap-1.5 rounded-lg border border-border p-2.5 text-xs" aria-label="최근 AI 분석 작업">
      <div className="flex items-center gap-1.5">
        {active ? <Loader2 className="size-4 animate-spin text-link" aria-hidden /> : job.status === "failed" ? <CircleAlert className="size-4 text-destructive" aria-hidden /> : <CircleCheck className="size-4 text-success" aria-hidden />}
        <span className="font-medium">{stageText}{job.status === "needs-review" && partialStages.length ? " · 부분 성공" : ""}</span>
        {percent !== null && <span className="ml-auto tabular-nums">{percent}%</span>}
      </div>
      {percent !== null ? <Progress value={percent} aria-label={`AI 분석 진행률 ${percent}%`} />
        : job.status === "queued" ? <p className="text-muted-foreground">처리 순서를 기다리고 있어요.</p> : null}
      {job.error && <p className="text-destructive">{job.error.message}</p>}
      {partialStages.length > 0 && (
        <p>실패한 단계: {partialStages.map(s => FAILED_STAGE_LABEL[s] ?? s).join(", ")}. 나머지 결과는 그대로 쓸 수 있어요. 실패한 단계까지 다시 하려면 새로 분석해 주세요.</p>
      )}
      <div className="flex gap-1.5">
        {active && <Button size="xs" variant="outline" onClick={() => void run(onCancel, "작업을 취소했어요.")}><X aria-hidden /> 취소</Button>}
        {(job.status === "failed" || job.status === "canceled") && <Button size="xs" variant="outline" onClick={() => void run(onRetry, "다시 시도해요.")}><RotateCcw aria-hidden /> 다시 시도</Button>}
      </div>
    </div>
  )
}

function SpeakerRow({ name, label, count, value, onCommit }: { name: string; label: string | null; count: number; value: string; onCommit: (to: string) => void }) {
  const id = useId()
  const [draft, setDraft] = useState(value)
  return (
    <div className="flex items-center gap-2">
      <UserRound className="size-3.5 shrink-0 text-muted-foreground" aria-hidden />
      <Label htmlFor={id} className="w-28 shrink-0 text-xs">{name}{label ? <span className="block text-[10px] text-muted-foreground">{label} · {count}개</span> : null}</Label>
      <Input id={id} value={draft} maxLength={20} placeholder="이름 입력" className="h-7 text-xs" onChange={e => setDraft(e.target.value)}
        onBlur={() => onCommit(draft)} onKeyDown={e => { if (e.key === "Enter") onCommit(draft) }} />
    </div>
  )
}

function ProposalItem({ proposal: p, discarded, selected, busy, speakers, names, onSelect, onApply, onDiscard, onRestore, onEdit, onReset }: {
  proposal: Proposal; discarded: boolean; selected: boolean; busy: boolean; speakers: string[]; names: Record<string, string>
  onSelect: (on: boolean) => void; onApply: () => void; onDiscard: () => void; onRestore: () => void
  onEdit: (patch: Parameters<ReturnType<typeof useAiReview>["editProposal"]>[1]) => void; onReset: () => void
}) {
  const [editing, setEditing] = useState(false)
  const meta = KIND_META[p.cue.kind]
  const Icon = meta.icon
  const applied = isApplied(p)
  const score = scoreLabel(p.caption)
  const warnings = p.caption.issues.filter(i => i.severity === "warning" || i.severity === "error")
  const headingId = useId()
  const textRef = useRef<HTMLTextAreaElement>(null)
  const speakerShown = p.cue.speaker
  return (
    <li aria-labelledby={headingId} className={cn("rounded-lg border p-2 text-xs", applied ? "border-success/50" : "border-border", discarded && "opacity-75")}>
      <div className="flex items-start gap-2">
        {!discarded && !applied && <input type="checkbox" aria-label={`${formatClock(p.cue.start)} ${meta.label} 제안 선택`} className="mt-0.5 size-4 accent-(--primary)" checked={selected} onChange={e => onSelect(e.target.checked)} />}
        <div className="min-w-0 flex-1">
          <p id={headingId} className="flex flex-wrap items-center gap-1">
            <button type="button" className="rounded font-mono tabular-nums underline-offset-2 hover:underline focus-visible:outline-2" aria-label={`${formatClock(p.cue.start)}로 이동해 재생`}
              onClick={() => { player.seek(p.cue.start); player.play() }}>
              <PlayCircle className="mr-0.5 inline size-3.5" aria-hidden />{formatTimeInput(p.cue.start)}–{formatTimeInput(p.cue.end)}
            </button>
            <Badge variant="outline" className="gap-1 text-[10px]"><Icon className="size-3" aria-hidden />{meta.label}</Badge>
            {speakerShown && <Badge variant="secondary" className="text-[10px]">{speakerShown}</Badge>}
          </p>
          {/* Plain text only: AI output is never rendered as HTML. */}
          <p className="mt-1 text-sm break-words whitespace-pre-wrap">{p.cue.kind === "effect" ? `[${p.cue.text}]` : p.cue.kind === "music" ? `♪ ${p.cue.text} ♪` : p.cue.text}</p>
          <div className="mt-1 flex flex-wrap gap-1">
            <Badge variant={applied ? "default" : "outline"} className="text-[10px]">{discarded ? "폐기됨" : COMPARE_LABEL[p.status]}</Badge>
            {p.edited && <Badge variant="outline" className="text-[10px]">직접 수정함</Badge>}
            {p.caption.review_reasons.map(r => <Badge key={r} variant="secondary" className="text-[10px]">검토: {REVIEW_REASON_LABEL[r] ?? r}</Badge>)}
            {p.caption.background_candidate && <Badge variant="secondary" className="text-[10px]">배경음악 후보</Badge>}
          </div>
          {p.related && p.status !== "applied" && <p className="mt-1 text-muted-foreground">기존: {formatTimeInput(p.related.start)} {p.related.speaker ? `[${p.related.speaker}] ` : ""}{p.related.text}</p>}
          {(p.blocking.length > 0 || warnings.length > 0) && (
            <ul className="mt-1 list-disc pl-4 text-[11px]" aria-label="품질 경고">
              {p.blocking.map(m => <li key={m} className="text-destructive">{m} (적용 전 수정 필요)</li>)}
              {(p.edited ? [] : warnings).map(w => <li key={w.code}>{w.message}</li>)}
            </ul>
          )}
          <p className="mt-1 text-[11px] text-muted-foreground">
            {SOURCE_LABEL[p.caption.source] ?? p.caption.source}{p.caption.model ? ` · ${p.caption.model}` : ""}{score ? ` · ${score}` : ""}
          </p>
        </div>
      </div>

      <div className="mt-1.5 flex flex-wrap gap-1">
        {discarded ? <Button size="xs" variant="outline" disabled={busy} onClick={onRestore}><Undo2 aria-hidden /> 되살리기</Button> : (
          <>
            {!applied && <Button size="xs" disabled={busy || p.blocking.length > 0} onClick={onApply}>적용</Button>}
            {!applied && <Button size="xs" variant="outline" aria-expanded={editing} onClick={() => { setEditing(e => !e); setTimeout(() => textRef.current?.focus(), 0) }}>{editing ? "편집 닫기" : "수정"}</Button>}
            {!applied && <Button size="xs" variant="ghost" disabled={busy} onClick={onDiscard}><Trash2 aria-hidden /> 폐기</Button>}
            {applied && <span className="text-muted-foreground">적용된 자막은 편집기에서 고쳐요.</span>}
          </>
        )}
      </div>

      {editing && !applied && !discarded && (
        <div className="mt-2 grid gap-2 rounded-lg bg-surface p-2">
          <div className="grid grid-cols-2 gap-2">
            <TimeField key={`s${p.cue.start}`} label="시작" value={p.cue.start} onCommit={v => onEdit({ start: v })} />
            <TimeField key={`e${p.cue.end}`} label="종료" value={p.cue.end} onCommit={v => onEdit({ end: v })} />
            <button type="button" className="col-span-2 justify-self-start text-[11px] underline" onClick={() => { const t = playheadStore.getState().time; onEdit(t < p.cue.end ? { start: t } : { end: t }) }}>재생 위치로 맞추기 (구간 앞쪽이면 시작, 뒤쪽이면 종료)</button>
          </div>
          <div className="grid gap-1">
            <Label className="text-xs" htmlFor={`${headingId}-kind`}>종류</Label>
            <Select items={KIND_ITEMS} value={p.cue.kind} onValueChange={v => v && onEdit({ kind: v as CueKind })}>
              <SelectTrigger id={`${headingId}-kind`} size="sm"><SelectValue /></SelectTrigger>
              <SelectContent>{KIND_ITEMS.map(k => <SelectItem key={k.value} value={k.value}>{k.label}</SelectItem>)}</SelectContent>
            </Select>
          </div>
          {p.cue.kind === "dialogue" && speakers.length > 0 && (
            <div className="grid gap-1">
              <Label className="text-xs" htmlFor={`${headingId}-speaker`}>화자</Label>
              <Select items={[{ value: "none", label: "화자 없음" }, ...speakers.map(s => ({ value: s, label: names[s] || s }))]} value={speakers.find(s => (names[s]?.trim() || s) === p.cue.speaker) ?? "none"} onValueChange={v => v && onEdit({ speaker: v === "none" ? null : String(v) })}>
                <SelectTrigger id={`${headingId}-speaker`} size="sm"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="none">화자 없음</SelectItem>
                  {speakers.map(s => <SelectItem key={s} value={s}>{names[s] || s}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
          )}
          <div className="grid gap-1">
            <Label className="text-xs" htmlFor={`${headingId}-text`}>내용</Label>
            <Textarea ref={textRef} id={`${headingId}-text`} defaultValue={p.cue.text} maxLength={2000} rows={2} onBlur={e => e.target.value !== p.cue.text && onEdit({ text: e.target.value })} />
          </div>
          {p.edited && <Button size="xs" variant="ghost" className="justify-self-start" onClick={onReset}>AI 원본으로 되돌리기</Button>}
        </div>
      )}
    </li>
  )
}

function TimeField({ label, value, onCommit }: { label: string; value: number; onCommit: (seconds: number) => void }) {
  const id = useId()
  const [draft, setDraft] = useState(formatTimeInput(value))
  const [invalid, setInvalid] = useState(false)
  const commit = () => {
    const parsed = parseTimeInput(draft)
    setInvalid(parsed === null)
    if (parsed !== null && parsed !== value) onCommit(parsed)
  }
  return (
    <div className="grid gap-1">
      <Label htmlFor={id} className="text-xs">{label}</Label>
      <Input id={id} value={draft} inputMode="decimal" aria-invalid={invalid} className="h-7 font-mono text-xs" onChange={e => setDraft(e.target.value)} onBlur={commit} onKeyDown={e => e.key === "Enter" && commit()} />
      {invalid && <span className="text-[11px] text-destructive" role="alert">“1:02.5” 형식으로 입력해 주세요.</span>}
    </div>
  )
}
