"use client"

import { useId, useRef, useState } from "react"
import { ArrowDownToLine, ArrowUpToLine, Combine, PlayCircle, Scissors, Trash2, TriangleAlert } from "lucide-react"
import { toast } from "sonner"
import { SegmentedControl } from "@/components/common/segmented-control"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import type { Cue, CueKind } from "@/lib/captions/types"
import { speakersIn } from "@/lib/studio/editor"
import { analyzeCues, formatTimeInput, parseTimeInput, QUALITY_LIMITS, readingSpeed } from "@/lib/studio/quality"
import { player, playheadStore, selectCues, studioActions, useStudio } from "@/lib/studio/store"
import { cn } from "@/lib/utils"
import { AddCueButtons } from "./add-cue"
import { KIND_META } from "./segment-list"

const report = (error: string | null, success?: string) => {
  if (error) toast.error(error)
  else if (success) toast.success(success)
}

export function CueInspector({ className }: { className?: string }) {
  const cues = useStudio(selectCues)
  const selectedId = useStudio(s => s.selectedId)
  const index = cues.findIndex(c => c.id === selectedId)
  const cue = cues[index]

  if (!cue) {
    return (
      <section aria-label="자막 속성" className={cn("flex flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-border p-6 text-center", className)}>
        <p className="text-sm font-medium">편집할 자막을 선택하세요</p>
        <p className="text-xs text-muted-foreground">목록이나 타임라인에서 고르거나, 재생 위치에 새 자막을 추가할 수 있어요.</p>
        <AddCueButtons />
      </section>
    )
  }
  // Key by id so local field drafts reset when the selection changes.
  return <InspectorBody key={cue.id} cue={cue} number={index + 1} cues={cues} className={className} />
}

function InspectorBody({ cue, number, cues, className }: { cue: Cue; number: number; cues: Cue[]; className?: string }) {
  const textRef = useRef<HTMLTextAreaElement>(null)
  const ids = { text: useId(), speaker: useId(), list: useId() }
  const issues = analyzeCues(cues).get(cue.id) ?? []
  const speakers = speakersIn(cues)
  const duration = cue.end - cue.start
  const cps = readingSpeed(cue)
  const next = cues[number]

  const update = (patch: Partial<Omit<Cue, "id">>, coalesce?: string) => report(studioActions.edit({ type: "update", id: cue.id, patch }, coalesce ?? null))

  const split = () => {
    const at = playheadStore.getState().time
    const caret = document.activeElement === textRef.current ? textRef.current?.selectionStart ?? undefined : undefined
    report(studioActions.edit({ type: "split", id: cue.id, at, textIndex: caret }), "자막을 둘로 나눴어요.")
  }

  return (
    <section aria-label={`${number}번 자막 속성`} className={cn("flex min-h-0 flex-col gap-4 overflow-y-auto rounded-xl border border-border bg-card p-4", className)}>
      <header className="flex items-center gap-2">
        <h2 className="text-sm font-semibold">#{number} {KIND_META[cue.kind].label}</h2>
        <span className="font-mono text-xs text-muted-foreground tabular-nums">{duration.toFixed(2)}초 · 초당 {cps.toFixed(1)}자</span>
        <Button variant="ghost" size="icon-sm" className="ml-auto" aria-label="이 구간 재생" onClick={() => { player.seek(cue.start); player.play() }}><PlayCircle aria-hidden /></Button>
      </header>

      {issues.length > 0 && (
        <ul className="flex flex-col gap-1 rounded-lg border border-destructive/50 bg-destructive/10 p-2.5 text-xs" aria-label="검토가 필요한 항목">
          {issues.map(issue => <li key={issue.code} className="flex gap-1.5"><TriangleAlert className="mt-0.5 size-3.5 shrink-0 text-destructive" aria-hidden />{issue.message}</li>)}
        </ul>
      )}

      <SegmentedControl
        legend="자막 종류"
        size="sm"
        value={cue.kind}
        onChange={(kind: CueKind) => update({ kind })}
        options={(Object.keys(KIND_META) as CueKind[]).map(kind => {
          const Icon = KIND_META[kind].icon
          return { value: kind, label: KIND_META[kind].label, icon: <Icon className="size-3.5" aria-hidden /> }
        })}
      />

      {cue.kind === "dialogue" && (
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={ids.speaker}>화자</Label>
          <Input
            id={ids.speaker}
            list={ids.list}
            value={cue.speaker ?? ""}
            maxLength={20}
            placeholder="예: 지훈 (비워 두면 화자 없음)"
            className="h-9"
            onChange={event => update({ speaker: event.target.value }, `speaker:${cue.id}`)}
          />
          <datalist id={ids.list}>{speakers.map(s => <option key={s} value={s} />)}</datalist>
          {speakers.length > 0 && (
            <div className="flex flex-wrap gap-1" role="group" aria-label="이 프로젝트의 화자">
              {speakers.map(s => (
                <button key={s} type="button" aria-pressed={cue.speaker === s} onClick={() => update({ speaker: s })} className="rounded-full border border-border px-2 py-0.5 text-xs hover:bg-accent aria-pressed:border-ring aria-pressed:bg-accent">
                  {s}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="flex flex-col gap-1.5">
        <Label htmlFor={ids.text}>{cue.kind === "dialogue" ? "대사 내용" : cue.kind === "effect" ? "효과음·환경음 설명 (대괄호 없이)" : "음악 설명 (♪ 기호 없이)"}</Label>
        <Textarea
          ref={textRef}
          id={ids.text}
          value={cue.text}
          rows={3}
          maxLength={2000}
          aria-describedby={`${ids.text}-hint`}
          className="min-h-20 text-base leading-relaxed"
          onChange={event => update({ text: event.target.value }, `text:${cue.id}`)}
        />
        <p id={`${ids.text}-hint`} className="text-xs text-muted-foreground">
          줄바꿈은 Enter. 권장 읽기 속도는 초당 {QUALITY_LIMITS.maxCps}자 이하예요.
        </p>
      </div>

      <fieldset className="flex flex-col gap-3">
        <legend className="mb-1 text-sm font-medium">시간</legend>
        <TimeField label="시작" value={cue.start} onCommit={start => (start >= cue.end ? "시작 시간은 끝 시간보다 빨라야 해요." : (update({ start }), null))} />
        <TimeField label="끝" value={cue.end} onCommit={end => (end <= cue.start ? "끝 시간은 시작 시간보다 늦어야 해요." : (update({ end }), null))} />
        <div className="grid grid-cols-2 gap-2">
          <Button variant="outline" size="sm" onClick={() => { const t = playheadStore.getState().time; if (t >= cue.end) return toast.error("재생 위치가 자막 끝보다 뒤에 있어요."); update({ start: t }) }}>
            <ArrowUpToLine aria-hidden /> 재생 위치를 시작으로
          </Button>
          <Button variant="outline" size="sm" onClick={() => { const t = playheadStore.getState().time; if (t <= cue.start) return toast.error("재생 위치가 자막 시작보다 앞에 있어요."); update({ end: t }) }}>
            <ArrowDownToLine aria-hidden /> 재생 위치를 끝으로
          </Button>
        </div>
      </fieldset>

      <div className="grid grid-cols-2 gap-2">
        <Button variant="secondary" size="sm" onClick={split}><Scissors aria-hidden /> 재생 위치에서 나누기</Button>
        <Button variant="secondary" size="sm" disabled={!next} onClick={() => report(studioActions.edit({ type: "merge", id: cue.id }), "다음 자막과 합쳤어요.")}><Combine aria-hidden /> 다음과 합치기</Button>
        <Button
          variant="destructive"
          size="sm"
          className="col-span-2"
          onClick={() => {
            const error = studioActions.edit({ type: "delete", ids: [cue.id] })
            if (error) toast.error(error)
            else toast("자막을 삭제했어요.", { action: { label: "실행 취소", onClick: () => studioActions.undo() } })
          }}
        >
          <Trash2 aria-hidden /> 이 자막 삭제
        </Button>
      </div>

      <div className="border-t border-border pt-3">
        <p className="mb-2 text-xs font-medium text-muted-foreground">이 자막 뒤에 추가</p>
        <AddCueButtons after={cue.end} />
      </div>
    </section>
  )
}

/** Time input (mm:ss.mmm) with ±0.1s nudges. Commits on blur/Enter; returns an error to show. */
function TimeField({ label, value, onCommit }: { label: string; value: number; onCommit: (seconds: number) => string | null }) {
  const id = useId()
  const [draft, setDraft] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const commit = (text: string) => {
    setDraft(null)
    const seconds = parseTimeInput(text)
    if (seconds === null) return setError("시간 형식이 올바르지 않아요. 예: 01:02.500 또는 62.5")
    setError(onCommit(seconds))
  }
  const nudge = (delta: number) => setError(onCommit(Math.max(0, Math.round((value + delta) * 1000) / 1000)))
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center gap-1.5">
        <Label htmlFor={id} className="w-8 shrink-0 text-xs text-muted-foreground">{label}</Label>
        <Button variant="outline" size="icon-sm" aria-label={`${label} 0.1초 앞당기기`} onClick={() => nudge(-0.1)}>−</Button>
        <Input
          id={id}
          value={draft ?? formatTimeInput(value)}
          inputMode="decimal"
          className="h-8 flex-1 text-center font-mono tabular-nums"
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${id}-error` : undefined}
          onFocus={event => event.currentTarget.select()}
          onChange={event => { setDraft(event.target.value); setError(null) }}
          onBlur={event => draft !== null && commit(event.target.value)}
          onKeyDown={event => {
            if (event.key === "Enter") commit(event.currentTarget.value)
            if (event.key === "Escape") { setDraft(null); setError(null) }
            if (event.key === "ArrowUp") { event.preventDefault(); nudge(event.shiftKey ? 1 : 0.1) }
            if (event.key === "ArrowDown") { event.preventDefault(); nudge(event.shiftKey ? -1 : -0.1) }
          }}
        />
        <Button variant="outline" size="icon-sm" aria-label={`${label} 0.1초 늦추기`} onClick={() => nudge(0.1)}>+</Button>
      </div>
      {error && <p id={`${id}-error`} role="alert" className="pl-10 text-xs text-destructive">{error}</p>}
    </div>
  )
}
