"use client"

import Link from "next/link"
import { useId } from "react"
import { LabeledSlider } from "@/components/common/labeled-slider"
import { SegmentedControl } from "@/components/common/segmented-control"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import { captionActions, useCaptionStore } from "@/lib/captions/store"
import { CAPTION_PRESETS } from "@/lib/captions/style"
import { cn } from "@/lib/utils"

/** Quick caption style controls inside the studio (same global caption style as the player). */
export function StudioStylePanel({ className }: { className?: string }) {
  const style = useCaptionStore(s => s.current)
  const baseId = useCaptionStore(s => s.baseId)
  const saved = useCaptionStore(s => s.saved)
  const styleId = useId(), speakerId = useId()
  const items = [...CAPTION_PRESETS.map(p => ({ value: p.id, label: p.name })), ...saved.map(s => ({ value: s.id, label: s.name }))]
  const current = items.find(item => item.value === baseId)

  return (
    <section aria-label="자막 스타일" className={cn("flex min-h-0 flex-col gap-4 overflow-y-auto rounded-xl border border-border bg-card p-4", className)}>
      <p className="text-xs text-muted-foreground">미리보기와 모든 영상에 적용되는 내 자막 스타일이에요. 내보낸 SRT/VTT 파일에는 스타일이 포함되지 않아요.</p>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={styleId}>스타일</Label>
        <Select
          items={[...items, { value: "__custom", label: current ? `${current.label} (수정됨)` : "사용자 지정" }]}
          value={current?.value ?? "__custom"}
          onValueChange={value => {
            const source = CAPTION_PRESETS.find(p => p.id === value)?.style ?? saved.find(s => s.id === value)?.style
            if (source && value) captionActions.apply(source, value)
          }}
        >
          <SelectTrigger id={styleId} className="h-9 w-full"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectGroup><SelectLabel>기본 제공</SelectLabel>{CAPTION_PRESETS.map(p => <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>)}</SelectGroup>
            {saved.length > 0 && <SelectGroup><SelectLabel>내 스타일</SelectLabel>{saved.map(s => <SelectItem key={s.id} value={s.id}>{s.name}</SelectItem>)}</SelectGroup>}
          </SelectContent>
        </Select>
      </div>
      <LabeledSlider label="자막 크기" value={style.fontScale} min={0.5} max={2.5} step={0.05} format={v => `${Math.round(v * 100)}%`} onChange={fontScale => captionActions.update({ fontScale })} />
      <LabeledSlider label="배경 불투명도" value={style.backgroundOpacity} min={0} max={1} step={0.05} format={v => `${Math.round(v * 100)}%`} onChange={backgroundOpacity => captionActions.update({ backgroundOpacity })} />
      <SegmentedControl legend="자막 위치" size="sm" value={style.position} onChange={position => captionActions.update({ position })} options={[{ value: "top", label: "위" }, { value: "middle", label: "가운데" }, { value: "bottom", label: "아래" }]} />
      <div className="flex items-center justify-between gap-3">
        <label htmlFor={speakerId} className="text-sm font-medium">화자 이름 표시</label>
        <Switch id={speakerId} checked={style.showSpeaker} onCheckedChange={showSpeaker => captionActions.update({ showSpeaker })} />
      </div>
      <Button variant="outline" size="sm" nativeButton={false} render={<Link href="/settings/captions" />}>색상·글꼴 등 전체 설정 열기</Button>
    </section>
  )
}
