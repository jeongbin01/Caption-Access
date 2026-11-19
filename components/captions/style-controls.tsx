"use client"

import { useId, useState } from "react"
import { AlignCenter, AlignLeft, AlignRight, Plus, Trash2 } from "lucide-react"
import { ColorField } from "@/components/color/color-field"
import { ContrastBadge } from "@/components/color/contrast-badge"
import { LabeledSlider } from "@/components/common/labeled-slider"
import { SegmentedControl } from "@/components/common/segmented-control"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import { checkCaptionReadability, type ReadabilityResult } from "@/lib/captions/readability"
import { captionActions, useCaptionStore } from "@/lib/captions/store"
import { CAPTION_FONTS, DEFAULT_CAPTION_STYLE, MAX_SPEAKER_COLORS, type CaptionFont, type CaptionStyle } from "@/lib/captions/style"

const update = (patch: Partial<CaptionStyle>) => captionActions.update(patch)
const pct = (value: number) => `${Math.round(value * 100)}%`

const WEIGHTS = [
  { value: "400", label: "보통 (400)" },
  { value: "500", label: "중간 (500)" },
  { value: "600", label: "약간 굵게 (600)" },
  { value: "700", label: "굵게 (700)" },
  { value: "800", label: "매우 굵게 (800)" },
]
const FONT_ITEMS = Object.entries(CAPTION_FONTS).map(([value, font]) => ({ value, label: font.label }))

function useReadability() {
  const style = useCaptionStore(s => s.current)
  return { style, results: checkCaptionReadability(style) }
}

function RoleBadge({ result }: { result?: ReadabilityResult }) {
  if (!result) return null
  return <ContrastBadge ratio={result.worstRatio} required={4.5} />
}

export function TextControls() {
  const style = useCaptionStore(s => s.current)
  const fontId = useId()
  const weightId = useId()
  return (
    <Card>
      <CardHeader>
        <CardTitle>글자</CardTitle>
        <CardDescription>글꼴, 크기, 굵기와 간격. 크기는 플레이어 크기에 맞춰 함께 커지고 작아져요.</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-5 @2xl:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={fontId}>자막 글꼴</Label>
          <Select items={FONT_ITEMS} value={style.fontFamily} onValueChange={value => value && update({ fontFamily: value as CaptionFont })}>
            <SelectTrigger id={fontId} className="h-10 w-full"><SelectValue /></SelectTrigger>
            <SelectContent>
              {FONT_ITEMS.map(item => (
                <SelectItem key={item.value} value={item.value}>
                  <span style={{ fontFamily: CAPTION_FONTS[item.value as CaptionFont].stack }}>{item.label}</span>
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={weightId}>자막 굵기</Label>
          <Select items={WEIGHTS} value={String(style.fontWeight)} onValueChange={value => value && update({ fontWeight: Number(value) as CaptionStyle["fontWeight"] })}>
            <SelectTrigger id={weightId} className="h-10 w-full"><SelectValue /></SelectTrigger>
            <SelectContent>
              {WEIGHTS.map(item => <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
        <LabeledSlider label="자막 크기" value={style.fontScale} min={0.5} max={2.5} step={0.05} format={pct} onChange={fontScale => update({ fontScale })} />
        <LabeledSlider label="줄 간격" value={style.lineHeight} min={1} max={2.2} step={0.05} format={v => `${v.toFixed(2)}배`} onChange={lineHeight => update({ lineHeight })} />
        <LabeledSlider label="글자 간격" value={style.letterSpacing} min={-0.05} max={0.3} step={0.01} format={v => `${v >= 0 ? "+" : ""}${Math.round(v * 100)}%`} onChange={letterSpacing => update({ letterSpacing })} />
      </CardContent>
    </Card>
  )
}

export function ColorControls() {
  const { style, results } = useReadability()
  const byKey = (key: string) => results.find(result => result.key === key)
  return (
    <Card>
      <CardHeader>
        <CardTitle>글자 색상</CardTitle>
        <CardDescription>효과음과 음악은 색과 함께 [대괄호]와 ♪ 기호로도 구분돼요. 옆의 수치는 가장 어려운 장면 기준 대비예요.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <ColorField label="자막 글자색" value={style.textColor} resetValue={DEFAULT_CAPTION_STYLE.textColor} onChange={textColor => update({ textColor })} trailing={<RoleBadge result={byKey("textColor")} />} />
        <ColorField label="효과음·환경음 색상" value={style.effectColor} resetValue={DEFAULT_CAPTION_STYLE.effectColor} onChange={effectColor => update({ effectColor })} trailing={<RoleBadge result={byKey("effectColor")} />} />
        <ColorField label="음악 자막 색상" value={style.musicColor} resetValue={DEFAULT_CAPTION_STYLE.musicColor} onChange={musicColor => update({ musicColor })} trailing={<RoleBadge result={byKey("musicColor")} />} />
      </CardContent>
    </Card>
  )
}

export function BackgroundControls() {
  const style = useCaptionStore(s => s.current)
  return (
    <Card>
      <CardHeader>
        <CardTitle>배경과 외곽선</CardTitle>
        <CardDescription>장면이 밝거나 복잡해도 자막이 묻히지 않도록 배경 패널, 외곽선, 그림자를 조합하세요.</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-5 @2xl:grid-cols-2">
        <ColorField label="자막 배경색" value={style.backgroundColor} resetValue={DEFAULT_CAPTION_STYLE.backgroundColor} onChange={backgroundColor => update({ backgroundColor })} />
        <LabeledSlider label="배경 불투명도" value={style.backgroundOpacity} min={0} max={1} step={0.05} format={pct} onChange={backgroundOpacity => update({ backgroundOpacity })} />
        <SegmentedControl
          legend="배경 모양"
          value={style.backgroundMode}
          onChange={backgroundMode => update({ backgroundMode })}
          options={[{ value: "line", label: "줄마다" }, { value: "block", label: "하나의 상자" }]}
        />
        <SegmentedControl
          legend="자막 그림자"
          value={style.shadow}
          onChange={shadow => update({ shadow })}
          options={[{ value: "none", label: "없음" }, { value: "soft", label: "부드럽게" }, { value: "strong", label: "강하게" }]}
        />
        <ColorField label="자막 테두리 색상" value={style.outlineColor} resetValue={DEFAULT_CAPTION_STYLE.outlineColor} onChange={outlineColor => update({ outlineColor })} />
        <LabeledSlider label="자막 테두리 굵기" value={style.outlineWidth} min={0} max={6} step={0.5} format={v => (v === 0 ? "없음" : `${v}px`)} onChange={outlineWidth => update({ outlineWidth })} />
      </CardContent>
    </Card>
  )
}

export function LayoutControls() {
  const style = useCaptionStore(s => s.current)
  return (
    <Card>
      <CardHeader>
        <CardTitle>위치와 정렬</CardTitle>
        <CardDescription>영상마다 위치를 따로 바꾸고 싶다면 플레이어의 자막 설정에서 ‘이 영상에만 적용’을 사용하세요.</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-5 @2xl:grid-cols-2">
        <SegmentedControl
          legend="자막 위치"
          value={style.position}
          onChange={position => update({ position })}
          options={[{ value: "top", label: "위" }, { value: "middle", label: "가운데" }, { value: "bottom", label: "아래" }]}
        />
        <SegmentedControl
          legend="자막 정렬"
          value={style.textAlign}
          onChange={textAlign => update({ textAlign })}
          options={[
            { value: "left", label: "왼쪽", icon: <AlignLeft className="size-4" aria-hidden /> },
            { value: "center", label: "가운데", icon: <AlignCenter className="size-4" aria-hidden /> },
            { value: "right", label: "오른쪽", icon: <AlignRight className="size-4" aria-hidden /> },
          ]}
        />
        <LabeledSlider
          label="가장자리에서 거리"
          value={style.offset}
          min={0}
          max={40}
          step={1}
          format={v => `${v}%`}
          disabled={style.position === "middle"}
          hint={style.position === "middle" ? "가운데 위치에서는 사용하지 않아요." : undefined}
          onChange={offset => update({ offset })}
        />
        <LabeledSlider label="자막 최대 너비" value={style.maxWidth} min={30} max={100} step={1} format={v => `${v}%`} onChange={maxWidth => update({ maxWidth })} />
      </CardContent>
    </Card>
  )
}

export function SpeakerControls() {
  const { style, results } = useReadability()
  const switchId = useId()
  const nameId = useId()
  const [name, setName] = useState("")
  const [error, setError] = useState<string | null>(null)
  const byKey = (key: string) => results.find(result => result.key === key)

  const setSpeakers = (speakerColors: CaptionStyle["speakerColors"]) => update({ speakerColors })
  const add = () => {
    const trimmed = name.trim()
    if (!trimmed) return setError("화자 이름을 입력해 주세요.")
    if (trimmed.length > 20) return setError("화자 이름은 20자 이하로 입력해 주세요.")
    if (style.speakerColors.some(entry => entry.name === trimmed)) return setError("이미 추가한 화자예요.")
    if (style.speakerColors.length >= MAX_SPEAKER_COLORS) return setError(`화자 색상은 최대 ${MAX_SPEAKER_COLORS}명까지 지정할 수 있어요.`)
    const palette = ["#8fd3ff", "#ffd166", "#a7f3d0", "#fca5a5", "#f0abfc", "#fdba74", "#c7d2fe", "#bef264"]
    setSpeakers([...style.speakerColors, { name: trimmed, color: palette[style.speakerColors.length % palette.length] }])
    setName("")
    setError(null)
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>화자 표시</CardTitle>
        <CardDescription>화자는 항상 [이름]으로 표시되고, 색상은 보조 수단으로만 쓰여요. 목록에 없는 화자는 기본 화자 색을 사용해요.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <div className="flex items-start justify-between gap-4">
          <div>
            <label htmlFor={switchId} className="text-sm font-medium">화자 이름 표시</label>
            <p id={`${switchId}-desc`} className="mt-1 text-xs text-muted-foreground">끄면 대사만 표시돼요. 여러 사람이 대화할 때는 켜 두는 것을 권장해요.</p>
          </div>
          <Switch id={switchId} aria-describedby={`${switchId}-desc`} checked={style.showSpeaker} onCheckedChange={showSpeaker => update({ showSpeaker })} />
        </div>

        {style.showSpeaker && (
          <>
            <ColorField label="기본 화자 색" value={style.defaultSpeakerColor} resetValue={DEFAULT_CAPTION_STYLE.defaultSpeakerColor} onChange={defaultSpeakerColor => update({ defaultSpeakerColor })} trailing={<RoleBadge result={byKey("defaultSpeakerColor")} />} />
            <ul className="flex flex-col gap-3" aria-label="화자별 색상">
              {style.speakerColors.map((entry, index) => (
                <li key={entry.name}>
                  <ColorField
                    label={`화자 ‘${entry.name}’`}
                    value={entry.color}
                    onChange={color => setSpeakers(style.speakerColors.map((item, i) => (i === index ? { ...item, color } : item)))}
                    trailing={
                      <div className="flex items-center gap-2">
                        <RoleBadge result={byKey(`speaker:${entry.name}`)} />
                        <Button variant="ghost" size="icon-sm" aria-label={`화자 ${entry.name} 색상 삭제`} onClick={() => setSpeakers(style.speakerColors.filter((_, i) => i !== index))}>
                          <Trash2 aria-hidden />
                        </Button>
                      </div>
                    }
                  />
                </li>
              ))}
            </ul>
            <form className="flex flex-col gap-1.5" onSubmit={event => { event.preventDefault(); add() }} noValidate>
              <Label htmlFor={nameId}>화자 추가</Label>
              <div className="flex gap-2">
                <Input
                  id={nameId}
                  value={name}
                  maxLength={20}
                  placeholder="예: 할머니, 진행자"
                  className="h-10"
                  aria-invalid={error ? true : undefined}
                  aria-describedby={error ? `${nameId}-error` : undefined}
                  onChange={event => { setName(event.target.value); setError(null) }}
                />
                <Button type="submit" variant="outline" size="lg" className="h-10"><Plus aria-hidden /> 추가</Button>
              </div>
              {error && <p id={`${nameId}-error`} role="alert" className="text-xs text-destructive">{error}</p>}
            </form>
          </>
        )}
      </CardContent>
    </Card>
  )
}
