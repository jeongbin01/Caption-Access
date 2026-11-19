"use client"

import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import type { CueKind } from "@/lib/captions/types"
import { createCue, findFreeSlot } from "@/lib/studio/editor"
import { playheadStore, selectCues, studioActions, studioStore } from "@/lib/studio/store"
import { KIND_META } from "./segment-list"

/** Inserts a cue at the playhead (or after `after`) in the first free slot of its lane. */
export function insertCue(kind: CueKind, after?: number) {
  const cues = selectCues(studioStore.getState())
  const from = after ?? playheadStore.getState().time
  const { start, end } = findFreeSlot(cues, from, kind === "dialogue" ? 2.5 : 2, kind === "dialogue" ? "dialogue" : "sound")
  const selected = cues.find(c => c.id === studioStore.getState().selectedId)
  const cue = createCue(kind, start, end, { speaker: kind === "dialogue" ? selected?.speaker : undefined })
  const error = studioActions.edit({ type: "insert", cue })
  if (error) toast.error(error)
  else {
    toast.success(`${KIND_META[kind].label} 자막을 추가했어요.`)
    // Move focus to the text field so typing can start immediately.
    requestAnimationFrame(() => document.querySelector<HTMLTextAreaElement>("[data-slot=textarea]")?.focus())
  }
}

export function AddCueButtons({ after }: { after?: number }) {
  return (
    <div className="flex flex-wrap justify-center gap-2">
      {(Object.keys(KIND_META) as CueKind[]).map(kind => {
        const Icon = KIND_META[kind].icon
        return (
          <Button key={kind} variant="outline" size="sm" onClick={() => insertCue(kind, after)}>
            <Icon aria-hidden /> {KIND_META[kind].label}
          </Button>
        )
      })}
    </div>
  )
}
