"use client"

import Link from "next/link"
import { useId, useRef, type ReactElement } from "react"
import { FileUp } from "lucide-react"
import { toast } from "sonner"
import { LabeledSlider } from "@/components/common/labeled-slider"
import { ResponsivePopover } from "@/components/common/responsive-popover"
import { SegmentedControl } from "@/components/common/segmented-control"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Separator } from "@/components/ui/separator"
import { Switch } from "@/components/ui/switch"
import { parseSubtitles } from "@/lib/captions/format"
import { captionActions, useCaptionStore } from "@/lib/captions/store"
import { CAPTION_PRESETS } from "@/lib/captions/style"
import type { CaptionTrack } from "@/lib/captions/types"
import { MAX_SUBTITLE_BYTES, SUBTITLE_ACCEPT } from "@/lib/player/local-media"
import { PLAYBACK_RATES, type VideoPrefs } from "@/lib/player/video-prefs"

const CUSTOM = "__current__"

export function PlayerSettings({
  open,
  onOpenChange,
  tracks,
  prefs,
  rate,
  onPrefsChange,
  onRateChange,
  onAddTrack,
  trigger,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  tracks: CaptionTrack[]
  prefs: VideoPrefs
  rate: number
  onPrefsChange: (patch: Partial<VideoPrefs>) => void
  onRateChange: (rate: number) => void
  onAddTrack?: (track: CaptionTrack) => void
  trigger: ReactElement
}) {
  const style = useCaptionStore(s => s.current)
  const baseId = useCaptionStore(s => s.baseId)
  const saved = useCaptionStore(s => s.saved)
  const ccId = useId(), langId = useId(), styleId = useId(), rateId = useId(), perVideoId = useId()
  const fileRef = useRef<HTMLInputElement>(null)

  const currentTrack = tracks.find(t => t.id === prefs.trackId) ?? tracks[0]
  const styleItems = [...CAPTION_PRESETS.map(p => ({ value: p.id, label: p.name })), ...saved.map(s => ({ value: s.id, label: s.name }))]
  const baseItem = styleItems.find(item => item.value === baseId)
  const placement = prefs.placement ?? { position: style.position, offset: style.offset }

  const setPlacement = (patch: Partial<NonNullable<VideoPrefs["placement"]>>) => {
    if (prefs.placement) onPrefsChange({ placement: { ...prefs.placement, ...patch } })
    else captionActions.update(patch)
  }

  const importTrack = async (file?: File) => {
    if (!file || !onAddTrack) return
    if (file.size > MAX_SUBTITLE_BYTES) return void toast.error("자막 파일이 너무 커요. 5MB 이하의 SRT 또는 VTT 파일을 선택해 주세요.")
    const result = parseSubtitles(await file.text(), file.name.toLowerCase().endsWith(".vtt") ? "vtt" : file.name.toLowerCase().endsWith(".srt") ? "srt" : undefined)
    if (!result.cues.length) return void toast.error(result.warnings.at(-1) ?? "자막을 읽지 못했어요.")
    const track: CaptionTrack = { id: `file-${Date.now()}`, language: "und", label: `${file.name} (불러옴)`, cues: result.cues }
    onAddTrack(track)
    onPrefsChange({ trackId: track.id, captionsOn: true })
    toast.success(`자막 ${result.cues.length}개를 불러왔어요.`, { description: [...result.warnings, "파일은 이 브라우저에서만 읽었고 업로드하지 않았어요."].join(" ") })
  }

  return (
    <ResponsivePopover
      open={open}
      onOpenChange={onOpenChange}
      title="자막 및 재생 설정"
      description="자막 모양은 모든 영상에 적용돼요. 위치는 이 영상에만 따로 지정할 수 있어요."
      align="end"
      contentClassName="w-[22rem] max-h-[min(36rem,80vh)] overflow-y-auto"
      trigger={trigger}
    >
      <div className="flex flex-col gap-4 pb-1">
        <div className="flex items-center justify-between gap-3">
          <label htmlFor={ccId} className="text-sm font-medium">자막 표시</label>
          <Switch id={ccId} checked={prefs.captionsOn} disabled={!tracks.length} onCheckedChange={captionsOn => onPrefsChange({ captionsOn })} />
        </div>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor={langId}>자막 언어</Label>
          {tracks.length ? (
            <Select items={tracks.map(t => ({ value: t.id, label: t.label }))} value={currentTrack?.id} onValueChange={value => value && onPrefsChange({ trackId: value, captionsOn: true })}>
              <SelectTrigger id={langId} className="h-10 w-full"><SelectValue /></SelectTrigger>
              <SelectContent>{tracks.map(t => <SelectItem key={t.id} value={t.id}>{t.label}</SelectItem>)}</SelectContent>
            </Select>
          ) : (
            <p className="text-sm text-muted-foreground">이 영상에는 자막이 없어요. SRT·VTT 파일을 불러올 수 있어요.</p>
          )}
          {onAddTrack && (
            <>
              <Button variant="outline" size="sm" className="self-start" onClick={() => fileRef.current?.click()}><FileUp aria-hidden /> 자막 파일 불러오기</Button>
              <input ref={fileRef} type="file" accept={SUBTITLE_ACCEPT} className="sr-only" tabIndex={-1} aria-hidden onChange={event => { void importTrack(event.target.files?.[0]); event.target.value = "" }} />
            </>
          )}
        </div>

        <Separator />

        <div className="flex flex-col gap-1.5">
          <Label htmlFor={styleId}>자막 스타일</Label>
          <Select
            items={[...styleItems, { value: CUSTOM, label: baseItem ? `${baseItem.label} (수정됨)` : "사용자 지정" }]}
            value={baseItem ? baseId : CUSTOM}
            onValueChange={value => {
              if (!value || value === CUSTOM) return
              const source = CAPTION_PRESETS.find(p => p.id === value)?.style ?? saved.find(s => s.id === value)?.style
              if (source) captionActions.apply(source, value)
            }}
          >
            <SelectTrigger id={styleId} className="h-10 w-full"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectGroup>
                <SelectLabel>기본 제공</SelectLabel>
                {CAPTION_PRESETS.map(p => <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>)}
              </SelectGroup>
              {saved.length > 0 && (
                <SelectGroup>
                  <SelectLabel>내 스타일</SelectLabel>
                  {saved.map(s => <SelectItem key={s.id} value={s.id}>{s.name}</SelectItem>)}
                </SelectGroup>
              )}
            </SelectContent>
          </Select>
        </div>
        <LabeledSlider label="자막 크기" value={style.fontScale} min={0.5} max={2.5} step={0.05} format={v => `${Math.round(v * 100)}%`} onChange={fontScale => captionActions.update({ fontScale })} />
        <LabeledSlider label="배경 불투명도" value={style.backgroundOpacity} min={0} max={1} step={0.05} format={v => `${Math.round(v * 100)}%`} onChange={backgroundOpacity => captionActions.update({ backgroundOpacity })} />

        <Separator />

        <div className="flex items-start justify-between gap-3">
          <div>
            <label htmlFor={perVideoId} className="text-sm font-medium">위치를 이 영상에만 적용</label>
            <p className="mt-0.5 text-xs text-muted-foreground">켜면 아래 위치 설정이 이 영상에만 저장돼요.</p>
          </div>
          <Switch id={perVideoId} checked={prefs.placement !== null} onCheckedChange={on => onPrefsChange({ placement: on ? { position: style.position, offset: style.offset } : null })} />
        </div>
        <SegmentedControl
          legend={prefs.placement ? "자막 위치 (이 영상)" : "자막 위치 (모든 영상)"}
          size="sm"
          value={placement.position}
          onChange={position => setPlacement({ position })}
          options={[{ value: "top", label: "위" }, { value: "middle", label: "가운데" }, { value: "bottom", label: "아래" }]}
        />
        <LabeledSlider label="가장자리에서 거리" value={placement.offset} min={0} max={40} step={1} format={v => `${v}%`} disabled={placement.position === "middle"} onChange={offset => setPlacement({ offset })} />

        <Separator />

        <div className="flex flex-col gap-1.5">
          <Label htmlFor={rateId}>재생 속도</Label>
          <Select items={PLAYBACK_RATES.map(r => ({ value: String(r), label: r === 1 ? "보통 (1배)" : `${r}배` }))} value={String(rate)} onValueChange={value => value && onRateChange(Number(value))}>
            <SelectTrigger id={rateId} className="h-10 w-full"><SelectValue /></SelectTrigger>
            <SelectContent>{PLAYBACK_RATES.map(r => <SelectItem key={r} value={String(r)}>{r === 1 ? "보통 (1배)" : `${r}배`}</SelectItem>)}</SelectContent>
          </Select>
        </div>

        <Button variant="link" className="self-start px-0" nativeButton={false} render={<Link href="/settings/captions" />}>자막 설정 전체 열기 →</Button>
      </div>
    </ResponsivePopover>
  )
}
