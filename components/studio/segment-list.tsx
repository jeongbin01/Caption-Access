"use client"

import { memo, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react"
import { AudioLines, MessageSquareText, Music4, Search, TriangleAlert } from "lucide-react"
import { toast } from "sonner"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { activeCuesAt, formatClock } from "@/lib/captions/format"
import type { Cue, CueKind } from "@/lib/captions/types"
import { analyzeCues, type CueIssue } from "@/lib/studio/quality"
import { player, selectCues, studioActions, usePlayhead, useStudio } from "@/lib/studio/store"
import { cn } from "@/lib/utils"

const ROW_HEIGHT = 76
const OVERSCAN = 6
type Filter = "all" | CueKind | "issues"
const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "전체" },
  { value: "dialogue", label: "대사" },
  { value: "effect", label: "효과음" },
  { value: "music", label: "음악" },
  { value: "issues", label: "검토 필요" },
]

export const KIND_META: Record<CueKind, { label: string; icon: typeof MessageSquareText }> = {
  dialogue: { label: "대사", icon: MessageSquareText },
  effect: { label: "효과음", icon: AudioLines },
  music: { label: "음악", icon: Music4 },
}

/** Virtualized list of caption segments (listbox with aria-activedescendant). */
export function SegmentList({ className, onPick }: { className?: string; /** Called when a row is clicked (not on keyboard moves). */ onPick?: (cue: Cue) => void }) {
  const cues = useStudio(selectCues)
  const selectedId = useStudio(s => s.selectedId)
  const issues = useMemo(() => analyzeCues(cues), [cues])
  const [query, setQuery] = useState("")
  const [filter, setFilter] = useState<Filter>("all")
  const scrollRef = useRef<HTMLDivElement>(null)
  const [viewport, setViewport] = useState({ top: 0, height: 600 })
  const activeId = usePlayhead(s => activeCuesAt(cues, s.time)[0]?.id ?? null)

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return cues
      .map((cue, index) => ({ cue, index }))
      .filter(({ cue }) => (filter === "all" ? true : filter === "issues" ? issues.has(cue.id) : cue.kind === filter))
      .filter(({ cue }) => !q || cue.text.toLowerCase().includes(q) || (cue.speaker ?? "").toLowerCase().includes(q))
  }, [cues, issues, query, filter])

  useEffect(() => {
    const el = scrollRef.current
    if (!el) return
    let frame = 0
    const update = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(() => setViewport({ top: el.scrollTop, height: el.clientHeight })) }
    const observer = new ResizeObserver(update)
    observer.observe(el)
    el.addEventListener("scroll", update, { passive: true })
    update()
    return () => { observer.disconnect(); el.removeEventListener("scroll", update); cancelAnimationFrame(frame) }
  }, [])

  const positions = useMemo(() => new Map(filtered.map((item, i) => [item.cue.id, i])), [filtered])
  // Keep the selected row rendered and visible (needed for aria-activedescendant too).
  const selectedIndex = selectedId ? positions.get(selectedId) ?? -1 : -1
  useEffect(() => {
    const el = scrollRef.current
    if (!el || selectedIndex < 0) return
    const top = selectedIndex * ROW_HEIGHT
    if (top < el.scrollTop) el.scrollTop = top
    else if (top + ROW_HEIGHT > el.scrollTop + el.clientHeight) el.scrollTop = top + ROW_HEIGHT - el.clientHeight
  }, [selectedIndex])

  const first = Math.max(0, Math.floor(viewport.top / ROW_HEIGHT) - OVERSCAN)
  const last = Math.min(filtered.length, Math.ceil((viewport.top + viewport.height) / ROW_HEIGHT) + OVERSCAN)
  const windowed = filtered.slice(first, last)
  if (selectedIndex >= 0 && (selectedIndex < first || selectedIndex >= last)) windowed.push(filtered[selectedIndex])

  const choose = (cue: Cue, seek = true) => {
    studioActions.select(cue.id)
    if (seek) player.seek(cue.start)
  }

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!filtered.length || event.altKey || event.ctrlKey || event.metaKey) return
    const index = selectedIndex < 0 ? 0 : selectedIndex
    const pick = (i: number) => { event.preventDefault(); choose(filtered[Math.min(filtered.length - 1, Math.max(0, i))].cue) }
    switch (event.key) {
      case "ArrowDown": return pick(selectedIndex < 0 ? 0 : index + 1)
      case "ArrowUp": return pick(index - 1)
      case "PageDown": return pick(index + 8)
      case "PageUp": return pick(index - 8)
      case "Home": return pick(0)
      case "End": return pick(filtered.length - 1)
      case "Enter": event.preventDefault(); if (selectedId) player.seek(filtered[index].cue.start); return
      case "Delete":
      case "Backspace": {
        if (!selectedId) return
        event.preventDefault()
        const error = studioActions.edit({ type: "delete", ids: [selectedId] })
        if (error) toast.error(error)
        else toast("자막을 삭제했어요.", { action: { label: "실행 취소", onClick: () => studioActions.undo() } })
      }
    }
  }

  return (
    <section aria-label="자막 세그먼트" className={cn("flex min-h-0 flex-col rounded-xl border border-border bg-card", className)}>
      <div className="flex flex-col gap-2 border-b border-border p-2">
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Input value={query} onChange={event => setQuery(event.target.value)} placeholder="대사·화자 검색" aria-label="자막 검색" className="h-9 pl-8" />
        </div>
        <div className="flex items-center gap-2">
          <Select items={FILTERS} value={filter} onValueChange={value => value && setFilter(value as Filter)}>
            <SelectTrigger size="sm" className="w-32" aria-label="자막 종류 필터"><SelectValue /></SelectTrigger>
            <SelectContent>{FILTERS.map(f => <SelectItem key={f.value} value={f.value}>{f.label}{f.value === "issues" ? ` (${issues.size})` : ""}</SelectItem>)}</SelectContent>
          </Select>
          <span className="ml-auto text-xs text-muted-foreground tabular-nums" aria-live="polite">{filtered.length === cues.length ? `${cues.length}개` : `${filtered.length} / ${cues.length}개`}</span>
        </div>
      </div>

      <div
        ref={scrollRef}
        role="listbox"
        tabIndex={0}
        aria-label="자막 목록. 위아래 방향키로 이동, Enter로 해당 위치 재생, Delete로 삭제"
        aria-activedescendant={selectedId && selectedIndex >= 0 ? `cue-row-${selectedId}` : undefined}
        onKeyDown={onKeyDown}
        className="relative min-h-0 flex-1 overflow-y-auto overscroll-contain outline-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
      >
        {filtered.length === 0 ? (
          <p className="p-6 text-center text-sm text-muted-foreground">{cues.length === 0 ? "아직 자막이 없어요. 상단의 ‘추가’나 ‘가져오기’로 시작하세요." : "조건에 맞는 자막이 없어요."}</p>
        ) : (
          <div style={{ height: filtered.length * ROW_HEIGHT }} className="relative">
            {windowed.map(({ cue, index }) => {
              const position = positions.get(cue.id) ?? 0
              return (
                <SegmentRow
                  key={cue.id}
                  cue={cue}
                  number={index + 1}
                  top={position * ROW_HEIGHT}
                  selected={cue.id === selectedId}
                  active={cue.id === activeId}
                  issues={issues.get(cue.id)}
                  onSelect={cue => { choose(cue); onPick?.(cue) }}
                />
              )
            })}
          </div>
        )}
      </div>
    </section>
  )
}

const SegmentRow = memo(function SegmentRow({ cue, number, top, selected, active, issues, onSelect }: { cue: Cue; number: number; top: number; selected: boolean; active: boolean; issues?: CueIssue[]; onSelect: (cue: Cue) => void }) {
  const Icon = KIND_META[cue.kind].icon
  const text = cue.kind === "effect" ? `[${cue.text}]` : cue.kind === "music" ? `♪ ${cue.text} ♪` : cue.text
  return (
    <div
      id={`cue-row-${cue.id}`}
      role="option"
      aria-selected={selected}
      aria-label={`${number}번, ${formatClock(cue.start)}부터, ${KIND_META[cue.kind].label}${cue.speaker ? `, ${cue.speaker}` : ""}: ${text || "빈 자막"}${issues?.length ? `. 검토 필요: ${issues.map(i => i.message).join(" ")}` : ""}`}
      onClick={() => onSelect(cue)}
      className={cn(
        "absolute inset-x-0 flex cursor-pointer gap-2.5 border-b border-border/60 px-2.5 py-2 text-left transition-colors hover:bg-accent/40",
        selected && "bg-accent text-accent-foreground hover:bg-accent",
      )}
      style={{ top, height: ROW_HEIGHT }}
    >
      <span aria-hidden className={cn("absolute inset-y-1 left-0 w-1 rounded-r", active ? "bg-progress" : "bg-transparent")} />
      <span className="w-7 shrink-0 pt-0.5 text-right font-mono text-[11px] text-muted-foreground tabular-nums" aria-hidden>{number}</span>
      <span className="flex min-w-0 flex-1 flex-col gap-0.5" aria-hidden>
        <span className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
          <span className="font-mono tabular-nums">{formatClock(cue.start)}</span>
          <Icon className="size-3" />
          <span>{cue.speaker ?? KIND_META[cue.kind].label}</span>
          {issues?.length ? <TriangleAlert className="ml-auto size-3.5 text-destructive" /> : null}
        </span>
        <span className={cn("line-clamp-2 text-sm leading-snug", !cue.text.trim() && "text-muted-foreground italic")}>{text.trim() ? text : "(빈 자막)"}</span>
      </span>
    </div>
  )
})
