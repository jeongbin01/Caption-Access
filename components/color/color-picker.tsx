"use client"

import { useId, useRef, useState, useSyncExternalStore, type KeyboardEvent, type PointerEvent } from "react"
import { Pipette, RotateCcw, Star } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Slider } from "@/components/ui/slider"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { hexToRgb, hsvToRgb, normalizeHex, rgbToHex, rgbToHsl, rgbToHsv, validateHsl, validateRgb, type Hsv } from "@/lib/color/convert"
import { useThemeStore } from "@/lib/theme/hooks"
import { themeActions } from "@/lib/theme/store"
import { cn } from "@/lib/utils"

export type ColorChangeMeta = {
  /** True while dragging or holding a key: callers should coalesce history entries. */
  transient: boolean
}

type ColorPickerProps = {
  value: string
  onChange: (hex: string, meta: ColorChangeMeta) => void
  /** Accessible name of the color being edited, e.g. "기본 버튼". */
  label: string
  /** Value restored by the reset button. Hidden when omitted. */
  resetValue?: string
  resetLabel?: string
  className?: string
}

type EyeDropperCtor = new () => { open: () => Promise<{ sRGBHex: string }> }

const hsvToHex = (hsv: Hsv) => rgbToHex(hsvToRgb(hsv))
const noopSubscribe = () => () => {}
const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value))

export function ColorPicker({ value, onChange, label, resetValue, resetLabel = "기본값으로", className }: ColorPickerProps) {
  // HSV is kept locally so hue survives greys/black (where hue is undefined).
  const [hsv, setHsv] = useState<Hsv>(() => rgbToHsv(hexToRgb(value)))
  const [syncedValue, setSyncedValue] = useState(value)
  // Adjust local state during render when the color changes from outside (undo, reset, other inputs).
  if (value !== syncedValue) {
    setSyncedValue(value)
    if (hsvToHex(hsv) !== value) {
      const next = rgbToHsv(hexToRgb(value))
      setHsv(next.s < 0.5 || next.v < 0.5 ? { ...next, h: hsv.h } : next)
    }
  }

  const emit = (next: Hsv, transient: boolean) => {
    setHsv(next)
    const hex = hsvToHex(next)
    if (hex !== value) onChange(hex, { transient })
  }

  const commit = (hex = hsvToHex(hsv)) => themeActions.rememberColor(hex)

  const setFromHex = (hex: string) => {
    const next = rgbToHsv(hexToRgb(hex))
    emit(next.s < 0.5 ? { ...next, h: hsv.h } : next, false)
    commit(hex)
  }

  const hasEyeDropper = useSyncExternalStore(noopSubscribe, () => "EyeDropper" in window, () => false)
  const pickFromScreen = async () => {
    const EyeDropper = (window as unknown as { EyeDropper?: EyeDropperCtor }).EyeDropper
    if (!EyeDropper) return
    try {
      const result = await new EyeDropper().open()
      const hex = normalizeHex(result.sRGBHex)
      if (hex) setFromHex(hex)
    } catch {
      // The user cancelled the eyedropper (Esc) – nothing to do.
    }
  }

  return (
    <div className={cn("flex flex-col gap-4", className)}>
      <SaturationArea hsv={hsv} label={label} onChange={(next, transient) => emit(next, transient)} onCommit={() => commit()} />

      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between text-xs text-muted-foreground">
          <span>색상(Hue)</span>
          <span aria-hidden>{Math.round(hsv.h)}°</span>
        </div>
        <Slider
          value={hsv.h}
          min={0}
          max={360}
          step={1}
          thumbLabel={`${label} 색상(Hue)`}
          getValueText={(_, deg) => `${Math.round(deg)}도`}
          trackClassName="h-3! bg-[linear-gradient(to_right,#ff0000,#ffff00,#00ff00,#00ffff,#0000ff,#ff00ff,#ff0000)]"
          rangeClassName="bg-transparent"
          thumbClassName="size-5 border-foreground"
          onValueChange={next => emit({ ...hsv, h: typeof next === "number" ? next : next[0] }, true)}
          onValueCommitted={() => commit()}
        />
      </div>

      <div className="flex items-center gap-2">
        <span
          className="size-10 shrink-0 rounded-lg border border-border shadow-inner"
          style={{ backgroundColor: value }}
          aria-hidden
        />
        <HexField value={value} label={label} onCommit={setFromHex} />
        <FavoriteToggle hex={value} />
        {hasEyeDropper && (
          <Tooltip>
            <TooltipTrigger render={<Button type="button" variant="outline" size="icon-lg" aria-label="화면에서 색상 추출" onClick={pickFromScreen} />}>
              <Pipette aria-hidden />
            </TooltipTrigger>
            <TooltipContent>화면에서 색상 추출</TooltipContent>
          </Tooltip>
        )}
      </div>

      <Tabs defaultValue="rgb" className="gap-3">
        <TabsList className="w-full">
          <TabsTrigger value="rgb">RGB</TabsTrigger>
          <TabsTrigger value="hsl">HSL</TabsTrigger>
        </TabsList>
        <TabsContent value="rgb">
          <ChannelFields key={`rgb-${value}`} mode="rgb" hex={value} label={label} onCommit={setFromHex} />
        </TabsContent>
        <TabsContent value="hsl">
          <ChannelFields key={`hsl-${value}`} mode="hsl" hex={value} label={label} onCommit={setFromHex} />
        </TabsContent>
      </Tabs>

      <SwatchLists onPick={setFromHex} />

      {resetValue && (
        <Button type="button" variant="ghost" size="sm" className="self-start" onClick={() => setFromHex(resetValue)}>
          <RotateCcw aria-hidden /> {resetLabel}
        </Button>
      )}
    </div>
  )
}

/* ---------- 2D saturation / brightness area ---------- */

function SaturationArea({ hsv, label, onChange, onCommit }: { hsv: Hsv; label: string; onChange: (hsv: Hsv, transient: boolean) => void; onCommit: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  const dragging = useRef(false)

  const fromPointer = (event: PointerEvent<HTMLDivElement>, transient: boolean) => {
    const rect = ref.current!.getBoundingClientRect()
    const s = clamp(((event.clientX - rect.left) / rect.width) * 100, 0, 100)
    const v = clamp(100 - ((event.clientY - rect.top) / rect.height) * 100, 0, 100)
    onChange({ ...hsv, s, v }, transient)
  }

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = event.shiftKey ? 10 : 1
    let { s, v } = hsv
    switch (event.key) {
      case "ArrowLeft": s -= step; break
      case "ArrowRight": s += step; break
      case "ArrowUp": v += step; break
      case "ArrowDown": v -= step; break
      case "PageUp": v += 10; break
      case "PageDown": v -= 10; break
      case "Home": s = 0; break
      case "End": s = 100; break
      default: return
    }
    event.preventDefault()
    onChange({ ...hsv, s: clamp(s, 0, 100), v: clamp(v, 0, 100) }, event.repeat)
  }

  const hueColor = rgbToHex(hsvToRgb({ h: hsv.h, s: 100, v: 100 }))

  return (
    <div
      ref={ref}
      role="slider"
      tabIndex={0}
      aria-label={`${label} 채도와 밝기`}
      aria-roledescription="2차원 색상 선택 영역"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(hsv.s)}
      aria-valuetext={`채도 ${Math.round(hsv.s)}%, 밝기 ${Math.round(hsv.v)}%. 좌우 방향키로 채도, 위아래 방향키로 밝기를 조절해요.`}
      className="relative h-40 w-full cursor-crosshair touch-none rounded-xl border border-border select-none sm:h-44"
      style={{ background: `linear-gradient(to top, #000, transparent), linear-gradient(to right, #fff, ${hueColor})` }}
      onPointerDown={event => {
        dragging.current = true
        event.currentTarget.setPointerCapture(event.pointerId)
        event.currentTarget.focus({ preventScroll: true })
        fromPointer(event, false)
      }}
      onPointerMove={event => dragging.current && fromPointer(event, true)}
      onPointerUp={() => {
        if (!dragging.current) return
        dragging.current = false
        onCommit()
      }}
      onKeyDown={onKeyDown}
      onKeyUp={event => event.key.startsWith("Arrow") && onCommit()}
    >
      <span
        aria-hidden
        className="pointer-events-none absolute size-5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white shadow-[0_0_0_1px_rgb(0_0_0/.5),0_2px_6px_rgb(0_0_0/.4)]"
        style={{ left: `${hsv.s}%`, top: `${100 - hsv.v}%`, backgroundColor: hsvToHex(hsv) }}
      />
    </div>
  )
}

/* ---------- Text inputs ---------- */

function HexField({ value, label, onCommit }: { value: string; label: string; onCommit: (hex: string) => void }) {
  const id = useId()
  const [text, setText] = useState(value)
  // The error belongs to the value it was raised for; it disappears once the color changes elsewhere.
  const [failure, setFailure] = useState<{ message: string; forValue: string } | null>(null)
  const error = failure && failure.forValue === value ? failure.message : null
  const setError = (message: string | null) => setFailure(message ? { message, forValue: value } : null)
  const [editing, setEditing] = useState(false)
  const shown = editing ? text : value

  const submit = () => {
    setEditing(false)
    const hex = normalizeHex(text)
    if (!hex) {
      setError("HEX 코드는 #RGB 또는 #RRGGBB 형식이어야 해요.")
      return
    }
    setError(null)
    if (hex !== value) onCommit(hex)
  }

  return (
    <div className="flex min-w-0 flex-1 flex-col gap-1">
      <Label htmlFor={id} className="sr-only">{label} HEX 코드</Label>
      <Input
        id={id}
        value={shown}
        spellCheck={false}
        autoComplete="off"
        inputMode="text"
        maxLength={9}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        className="h-10 font-mono uppercase tabular-nums"
        onFocus={() => { setText(value); setEditing(true) }}
        onChange={event => { setText(event.target.value); setError(null) }}
        onBlur={submit}
        onKeyDown={event => {
          if (event.key === "Enter") { event.preventDefault(); submit() }
          if (event.key === "Escape") { setText(value); setError(null) }
        }}
      />
      {error && <p id={`${id}-error`} role="alert" className="text-xs text-destructive">{error}</p>}
    </div>
  )
}

function ChannelFields({ mode, hex, label, onCommit }: { mode: "rgb" | "hsl"; hex: string; label: string; onCommit: (hex: string) => void }) {
  const id = useId()
  const initial = mode === "rgb" ? (() => { const { r, g, b } = hexToRgb(hex); return [r, g, b] })() : (() => { const { h, s, l } = rgbToHsl(hexToRgb(hex)); return [h, s, l].map(Math.round) })()
  const [values, setValues] = useState(initial.map(String))
  const [error, setError] = useState<string | null>(null)
  const channels = mode === "rgb"
    ? [{ key: "R", name: "빨강", max: 255 }, { key: "G", name: "초록", max: 255 }, { key: "B", name: "파랑", max: 255 }]
    : [{ key: "H", name: "색상", max: 360 }, { key: "S", name: "채도 %", max: 100 }, { key: "L", name: "밝기 %", max: 100 }]

  const submit = (next = values) => {
    const numbers = next.map(v => (v.trim() === "" ? Number.NaN : Number(v)))
    const result = mode === "rgb" ? validateRgb(numbers[0], numbers[1], numbers[2]) : validateHsl(numbers[0], numbers[1], numbers[2])
    if (!result.ok) { setError(result.error); return }
    setError(null)
    if (result.hex !== hex) onCommit(result.hex)
  }

  return (
    <fieldset className="flex flex-col gap-2" aria-describedby={error ? `${id}-error` : undefined}>
      <legend className="sr-only">{label} {mode.toUpperCase()} 값</legend>
      <div className="grid grid-cols-3 gap-2">
        {channels.map((channel, index) => (
          <div key={channel.key} className="flex flex-col gap-1">
            <Label htmlFor={`${id}-${channel.key}`} className="text-xs text-muted-foreground">
              {channel.key} <span className="sr-only">{channel.name}</span>
            </Label>
            <Input
              id={`${id}-${channel.key}`}
              type="number"
              inputMode="numeric"
              min={0}
              max={channel.max}
              value={values[index]}
              aria-invalid={error ? true : undefined}
              className="h-9 tabular-nums"
              onChange={event => setValues(previous => previous.map((v, i) => (i === index ? event.target.value : v)))}
              onBlur={() => submit()}
              onKeyDown={event => event.key === "Enter" && submit()}
            />
          </div>
        ))}
      </div>
      {error && <p id={`${id}-error`} role="alert" className="text-xs text-destructive">{error}</p>}
    </fieldset>
  )
}

/* ---------- Recent & favorite colors ---------- */

function FavoriteToggle({ hex }: { hex: string }) {
  const favorites = useThemeStore(s => s.palettes.favorites)
  const active = favorites.includes(hex)
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <Button
            type="button"
            variant="outline"
            size="icon-lg"
            aria-pressed={active}
            aria-label={active ? `${hex} 즐겨찾기에서 제거` : `${hex} 즐겨찾기에 추가`}
            onClick={() => themeActions.toggleFavorite(hex)}
          />
        }
      >
        <Star aria-hidden className={cn(active && "fill-current text-primary")} />
      </TooltipTrigger>
      <TooltipContent>{active ? "즐겨찾기 해제" : "즐겨찾기"}</TooltipContent>
    </Tooltip>
  )
}

function SwatchLists({ onPick }: { onPick: (hex: string) => void }) {
  const { recent, favorites } = useThemeStore(s => s.palettes)
  if (!recent.length && !favorites.length) {
    return <p className="text-xs text-muted-foreground">사용한 색상과 즐겨찾기한 색상이 여기에 모여요.</p>
  }
  return (
    <div className="flex flex-col gap-3">
      {favorites.length > 0 && <SwatchRow title="즐겨찾기" colors={favorites} onPick={onPick} />}
      {recent.length > 0 && (
        <SwatchRow
          title="최근 사용"
          colors={recent}
          onPick={onPick}
          action={<button type="button" className="text-xs text-muted-foreground underline-offset-2 hover:text-foreground hover:underline" onClick={() => themeActions.clearRecent()}>지우기</button>}
        />
      )}
    </div>
  )
}

function SwatchRow({ title, colors, onPick, action }: { title: string; colors: string[]; onPick: (hex: string) => void; action?: React.ReactNode }) {
  const id = useId()
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center justify-between">
        <span id={id} className="text-xs font-medium text-muted-foreground">{title}</span>
        {action}
      </div>
      <ul aria-labelledby={id} className="flex flex-wrap gap-1.5">
        {colors.map(color => (
          <li key={color}>
            <button
              type="button"
              title={color}
              aria-label={`${title} 색상 ${color} 적용`}
              className="block size-7 rounded-md border border-border shadow-sm transition-transform hover:scale-110 motion-reduce:hover:scale-100"
              style={{ backgroundColor: color }}
              onClick={() => onPick(color)}
            />
          </li>
        ))}
      </ul>
    </div>
  )
}
