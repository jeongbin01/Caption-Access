"use client"

import { memo, useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react"
import { Minus, Plus, ScanSearch, TriangleAlert } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { formatClock } from "@/lib/captions/format"
import type { Cue } from "@/lib/captions/types"
import { MIN_CUE_DURATION } from "@/lib/studio/editor"
import { analyzeCues } from "@/lib/studio/quality"
import { player, playheadStore, selectCues, studioActions, usePlayhead, useStudio } from "@/lib/studio/store"
import { cn } from "@/lib/utils"

const ZOOM_MIN = 8
const ZOOM_MAX = 240
const TICK_STEPS = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300]
const LANE_HEIGHT = 38

type Drag = { id: string; mode: "move" | "start" | "end"; originX: number; delta: number; moved: boolean }

/**
 * Pointer-friendly caption timeline. Everything here is also possible from the
 * keyboard via the segment list and the inspector (time fields, nudge buttons).
 */
export function Timeline({ simple = false, className }: { simple?: boolean; className?: string }) {
  const cues = useStudio(selectCues)
  const selectedId = useStudio(s => s.selectedId)
  const duration = usePlayhead(s => s.duration)
  const issues = useMemo(() => analyzeCues(cues), [cues])
  const scrollRef = useRef<HTMLDivElement>(null)
  const [view, setView] = useState({ left: 0, width: 800 })
  const [zoom, setZoom] = useState(simple ? 0 : 60)
  const [drag, setDrag] = useState<Drag | null>(null)

  const total = Math.max(duration, cues.length ? cues[cues.length - 1].end + 5 : 0, 10)
  const fitZoom = Math.max(1, (view.width - 16) / total)
  const z = simple || zoom === 0 ? fitZoom : zoom
  const width = Math.max(view.width, total * z)

  useEffect(() => {
    const el = scrollRef.current
    if (!el) return
    let frame = 0
    const update = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(() => setView({ left: el.scrollLeft, width: el.clientWidth })) }
    const observer = new ResizeObserver(update)
    observer.observe(el)
    el.addEventListener("scroll", update, { passive: true })
    update()
    return () => { observer.disconnect(); el.removeEventListener("scroll", update); cancelAnimationFrame(frame) }
  }, [])

  // Keep the selected cue in view.
  useEffect(() => {
    const el = scrollRef.current
    const cue = cues.find(c => c.id === selectedId)
    if (!el || !cue || simple) return
    const x = cue.start * z
    if (x < el.scrollLeft || x > el.scrollLeft + el.clientWidth - 40) el.scrollTo({ left: Math.max(0, x - el.clientWidth * 0.25), behavior: "smooth" })
  }, [selectedId]) // eslint-disable-line react-hooks/exhaustive-deps

  const changeZoom = (factor: number) => {
    const el = scrollRef.current
    const current = z
    const next = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, current * factor))
    // Zoom around the playhead.
    const time = playheadStore.getState().time
    setZoom(next)
    requestAnimationFrame(() => { if (el) el.scrollLeft = Math.max(0, time * next - el.clientWidth / 2) })
  }

  const margin = 120
  const visible = cues.filter(c => c.end * z >= view.left - margin && c.start * z <= view.left + view.width + margin)
  const step = TICK_STEPS.find(s => s * z >= 72) ?? 600
  const ticks: number[] = []
  for (let t = Math.floor(view.left / z / step) * step; t * z <= view.left + view.width + step * z; t += step) if (t >= 0) ticks.push(t)

  const seekFromEvent = (event: ReactPointerEvent<HTMLDivElement>) => {
    const rect = event.currentTarget.getBoundingClientRect()
    player.seek((event.clientX - rect.left) / z)
  }

  const startDrag = (event: ReactPointerEvent, cue: Cue, mode: Drag["mode"]) => {
    if (simple || event.button !== 0) return
    event.stopPropagation()
    ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
    studioActions.select(cue.id)
    setDrag({ id: cue.id, mode, originX: event.clientX, delta: 0, moved: false })
  }
  const moveDrag = (event: ReactPointerEvent) => {
    if (!drag) return
    const delta = (event.clientX - drag.originX) / z
    if (!drag.moved && Math.abs(event.clientX - drag.originX) < 3) return
    setDrag({ ...drag, delta, moved: true })
  }
  const endDrag = useCallback(() => {
    if (!drag) return
    const cue = cues.find(c => c.id === drag.id)
    setDrag(null)
    if (!cue) return
    if (!drag.moved) { player.seek(cue.start); return }
    const delta = Math.round(drag.delta * 100) / 100
    let error: string | null = null
    if (drag.mode === "move") error = studioActions.edit({ type: "shift", ids: [cue.id], delta })
    if (drag.mode === "start") error = studioActions.edit({ type: "update", id: cue.id, patch: { start: Math.min(cue.start + delta, cue.end - MIN_CUE_DURATION) } })
    if (drag.mode === "end") error = studioActions.edit({ type: "update", id: cue.id, patch: { end: Math.max(cue.end + delta, cue.start + MIN_CUE_DURATION) } })
    if (error) toast.error(error)
  }, [drag, cues])

  const geometry = (cue: Cue) => {
    let { start, end } = cue
    if (drag?.id === cue.id && drag.moved) {
      if (drag.mode === "move") { start = Math.max(0, start + drag.delta); end = start + (cue.end - cue.start) }
      if (drag.mode === "start") start = Math.min(Math.max(0, start + drag.delta), end - MIN_CUE_DURATION)
      if (drag.mode === "end") end = Math.max(end + drag.delta, start + MIN_CUE_DURATION)
    }
    return { left: start * z, width: Math.max(simple ? 2 : 6, (end - start) * z), start, end }
  }

  // One lane per kind, so speech, a sound effect and music at the same moment stay visible side by side.
  const lanes: { id: Cue["kind"]; label: string }[] = [{ id: "dialogue", label: "대사" }, { id: "effect", label: "효과음" }, { id: "music", label: "음악" }]

  return (
    <div className={cn("flex min-h-0 min-w-0 flex-col rounded-xl border border-border bg-card", className)}>
      {!simple && (
        <div className="flex items-center gap-1 border-b border-border px-2 py-1">
          <span className="px-1 text-xs font-medium">타임라인</span>
          <span className="hidden text-[11px] text-muted-foreground sm:inline">· 블록을 끌어 이동, 양 끝을 끌어 시간 조절</span>
          <span className="flex-1" />
          <Button variant="ghost" size="icon-sm" aria-label="타임라인 축소" onClick={() => changeZoom(1 / 1.5)}><Minus aria-hidden /></Button>
          <Button variant="ghost" size="icon-sm" aria-label="타임라인 확대" onClick={() => changeZoom(1.5)}><Plus aria-hidden /></Button>
          <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" aria-label="전체가 보이도록 맞춤" onClick={() => setZoom(0)}><ScanSearch aria-hidden /> 맞춤</Button>
        </div>
      )}
      <div className="flex min-h-0 flex-1">
        {!simple && (
          <div className="flex w-20 shrink-0 flex-col border-r border-border text-[11px] text-muted-foreground" aria-hidden>
            <div className="h-6 border-b border-border" />
            {lanes.map(lane => <div key={lane.id} className="flex items-center px-2" style={{ height: LANE_HEIGHT }}>{lane.label}</div>)}
          </div>
        )}
        <div ref={scrollRef} className="relative min-w-0 flex-1 overflow-x-auto overflow-y-hidden" aria-label="자막 타임라인" role="group" tabIndex={0}>
          <div className="relative" style={{ width, height: simple ? 32 : 24 + LANE_HEIGHT * lanes.length }}>
            {!simple && (
              <div className="absolute inset-x-0 top-0 h-6 cursor-pointer border-b border-border" onPointerDown={seekFromEvent} aria-hidden>
                {ticks.map(t => (
                  <span key={t} className="absolute top-0 flex h-full items-end border-l border-border pb-0.5 pl-1 font-mono text-[10px] text-muted-foreground" style={{ left: t * z }}>{formatClock(t)}</span>
                ))}
              </div>
            )}
            {lanes.map((lane, laneIndex) => (
              <div
                key={lane.id}
                className={cn("absolute inset-x-0", !simple && laneIndex < lanes.length - 1 && "border-b border-border/60")}
                style={simple ? { top: 4, height: 24 } : { top: 24 + laneIndex * LANE_HEIGHT, height: LANE_HEIGHT }}
                onPointerDown={seekFromEvent}
              >
                {visible.filter(c => c.kind === lane.id).map(cue => (
                  <TimelineBlock
                    key={cue.id}
                    cue={cue}
                    simple={simple}
                    geometry={geometry(cue)}
                    selected={cue.id === selectedId}
                    hasIssue={issues.has(cue.id)}
                    dragging={drag?.id === cue.id}
                    onPointerDown={startDrag}
                    onPointerMove={moveDrag}
                    onPointerUp={endDrag}
                  />
                ))}
              </div>
            ))}
            <Playhead zoom={z} scrollRef={scrollRef} follow={!drag} />
          </div>
        </div>
      </div>
    </div>
  )
}

const TimelineBlock = memo(function TimelineBlock({
  cue, simple, geometry, selected, hasIssue, dragging, onPointerDown, onPointerMove, onPointerUp,
}: {
  cue: Cue
  simple: boolean
  geometry: { left: number; width: number; start: number; end: number }
  selected: boolean
  hasIssue: boolean
  dragging: boolean
  onPointerDown: (event: ReactPointerEvent, cue: Cue, mode: Drag["mode"]) => void
  onPointerMove: (event: ReactPointerEvent) => void
  onPointerUp: () => void
}) {
  const label = cue.kind === "effect" ? `[${cue.text}]` : cue.kind === "music" ? `♪ ${cue.text}` : `${cue.speaker ? `${cue.speaker}: ` : ""}${cue.text}`
  return (
    <div
      className={cn(
        "group/block absolute top-1 bottom-1 flex items-center overflow-hidden rounded-md border text-[11px] leading-tight transition-shadow select-none",
        cue.kind === "dialogue" ? "border-transparent bg-timeline text-foreground" : "border-dashed border-ring/60 bg-accent text-accent-foreground",
        selected && "z-10 outline-2 outline-offset-1 outline-ring",
        dragging && "opacity-80 shadow-lift",
        simple && "top-0 bottom-0 rounded-sm",
      )}
      style={{ left: geometry.left, width: geometry.width }}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
    >
      {!simple && <span aria-hidden className="absolute inset-y-0 left-0 z-10 w-2 cursor-ew-resize hover:bg-ring/40" onPointerDown={event => onPointerDown(event, cue, "start")} />}
      <button
        type="button"
        tabIndex={-1}
        className="flex h-full min-w-0 flex-1 cursor-grab items-center gap-1 px-2.5 text-left active:cursor-grabbing"
        aria-label={`${formatClock(cue.start)} ${label}`}
        onPointerDown={event => onPointerDown(event, cue, "move")}
        onClick={() => { if (simple) { studioActions.select(cue.id); player.seek(cue.start) } }}
      >
        {!simple && hasIssue && <TriangleAlert className="size-3 shrink-0 text-destructive" aria-label="검토 필요" />}
        {!simple && <span className="truncate">{label}</span>}
      </button>
      {!simple && <span aria-hidden className="absolute inset-y-0 right-0 z-10 w-2 cursor-ew-resize hover:bg-ring/40" onPointerDown={event => onPointerDown(event, cue, "end")} />}
    </div>
  )
})

function Playhead({ zoom, scrollRef, follow }: { zoom: number; scrollRef: React.RefObject<HTMLDivElement | null>; follow: boolean }) {
  const time = usePlayhead(s => s.time)
  const playing = usePlayhead(s => s.playing)
  const x = time * zoom
  useEffect(() => {
    const el = scrollRef.current
    if (!el || !playing || !follow) return
    if (x > el.scrollLeft + el.clientWidth - 60 || x < el.scrollLeft) el.scrollLeft = Math.max(0, x - el.clientWidth * 0.2)
  }, [x, playing, follow, scrollRef])
  return (
    <div aria-hidden className="pointer-events-none absolute inset-y-0 z-20 w-0.5 bg-progress" style={{ transform: `translateX(${x}px)` }}>
      <span className="absolute -top-0.5 -left-1 size-2.5 rotate-45 bg-progress" />
    </div>
  )
}
