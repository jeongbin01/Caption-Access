"use client"

import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react"
import { Captions, CaptionsOff, Keyboard, Loader2, Maximize, Minimize, Pause, Play, RotateCcw, RotateCw, Settings2, Volume1, Volume2, VolumeX } from "lucide-react"
import { CaptionOverlay } from "@/components/captions/caption-overlay"
import { Button } from "@/components/ui/button"
import { Slider } from "@/components/ui/slider"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { usePlayback, type PlaybackSource } from "@/hooks/use-playback"
import { activeCuesAt, formatClock, spokenClock } from "@/lib/captions/format"
import { useCaptionStore } from "@/lib/captions/store"
import type { CaptionTrack } from "@/lib/captions/types"
import { readVideoPrefs, writeVideoPrefs, type VideoPrefs } from "@/lib/player/video-prefs"
import { cn } from "@/lib/utils"
import { PlayerSettings } from "./player-settings"
import { ShortcutsDialog } from "./shortcuts-dialog"

export type PlayerMedia = {
  id: string
  title: string
  poster?: string
  /** Real media URL (local object URL). Omitted for demo titles. */
  src?: string
  demoDuration?: number
  tracks: CaptionTrack[]
}

const isTypingTarget = (el: EventTarget | null) =>
  el instanceof HTMLElement && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName))

export function VideoPlayer({ media, onAddTrack }: { media: PlayerMedia; onAddTrack?: (track: CaptionTrack) => void }) {
  const [prefs, setPrefs] = useState<VideoPrefs>(() => readVideoPrefs(media.id))
  const source = useMemo<PlaybackSource>(() => (media.src ? { kind: "video", src: media.src } : { kind: "demo", duration: media.demoDuration ?? 60 }), [media.src, media.demoDuration])
  const { state, videoRef, toggle, seek, setRate, setVolume, setMuted, play, clearError } = usePlayback(source, prefs)
  const captionStyle = useCaptionStore(s => s.current)

  const rootRef = useRef<HTMLDivElement>(null)
  const [fullscreen, setFullscreen] = useState(false)
  const [controlsVisible, setControlsVisible] = useState(true)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [shortcutsOpen, setShortcutsOpen] = useState(false)
  const [announcement, setAnnouncement] = useState<{ text: string; key: number } | null>(null)
  const hideTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  /** Whether controls were hidden when the current pointer press started (focus/move reveal them before click). */
  const pressedWhileHidden = useRef(false)
  // Captions sit just above the visible controls; measure them instead of guessing per breakpoint.
  const controlsRef = useRef<HTMLDivElement>(null)
  const [controlsHeight, setControlsHeight] = useState(0)
  useEffect(() => {
    const el = controlsRef.current
    if (!el) return
    const observer = new ResizeObserver(([entry]) => setControlsHeight(Math.round(entry.contentRect.height)))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const track = media.tracks.find(t => t.id === prefs.trackId) ?? media.tracks[0]
  const cues = useMemo(() => (prefs.captionsOn && track ? activeCuesAt(track.cues, state.time) : []), [prefs.captionsOn, track, state.time])

  /* ---------- Preferences persistence ---------- */
  const updatePrefs = useCallback((patch: Partial<VideoPrefs>) => setPrefs(previous => ({ ...previous, ...patch })), [])
  const latest = useRef({ prefs, state })
  useEffect(() => {
    latest.current = { prefs, state }
  })
  const savePrefs = useCallback(() => {
    const { prefs: p, state: s } = latest.current
    writeVideoPrefs(media.id, { ...p, rate: s.rate, volume: s.volume, muted: s.muted, time: Math.floor(s.time) })
  }, [media.id])
  // Persist on setting changes, on play/pause, and every 5 seconds of playback (not every frame).
  const timeBucket = Math.floor(state.time / 5)
  useEffect(() => {
    savePrefs()
  }, [savePrefs, prefs, state.rate, state.volume, state.muted, state.playing, timeBucket])
  useEffect(() => {
    window.addEventListener("pagehide", savePrefs)
    return () => {
      window.removeEventListener("pagehide", savePrefs)
      savePrefs()
    }
  }, [savePrefs])

  /* ---------- Announcements (visible OSD + screen reader) ---------- */
  const announce = useCallback((text: string) => setAnnouncement({ text, key: Date.now() }), [])
  useEffect(() => {
    if (!announcement) return
    const timer = setTimeout(() => setAnnouncement(null), 1400)
    return () => clearTimeout(timer)
  }, [announcement])

  /* ---------- Controls auto-hide ---------- */
  const revealControls = useCallback(() => {
    setControlsVisible(true)
    clearTimeout(hideTimer.current)
    hideTimer.current = setTimeout(() => {
      const root = rootRef.current
      const focusInside = root?.querySelector("[data-player-controls]")?.contains(document.activeElement)
      if (!focusInside) setControlsVisible(false)
    }, 2800)
  }, [])
  useEffect(() => () => clearTimeout(hideTimer.current), [])
  const showControls = controlsVisible || !state.playing || settingsOpen

  /* ---------- Fullscreen (document-level so popovers/drawers stay visible) ---------- */
  const toggleFullscreen = useCallback(async () => {
    const next = !fullscreen
    try {
      if (next && document.fullscreenEnabled && !document.fullscreenElement) await document.documentElement.requestFullscreen()
      if (!next && document.fullscreenElement) await document.exitFullscreen()
    } catch {
      // iOS Safari and some embeds: fall back to a CSS-only "fill the window" mode.
    }
    setFullscreen(next)
    announce(next ? "전체 화면" : "전체 화면 종료")
    requestAnimationFrame(() => rootRef.current?.focus({ preventScroll: true }))
  }, [fullscreen, announce])
  useEffect(() => {
    const onChange = () => { if (!document.fullscreenElement) setFullscreen(false) }
    document.addEventListener("fullscreenchange", onChange)
    return () => document.removeEventListener("fullscreenchange", onChange)
  }, [])
  useEffect(() => {
    if (!fullscreen) return
    const previous = document.body.style.overflow
    document.body.style.overflow = "hidden"
    return () => { document.body.style.overflow = previous }
  }, [fullscreen])

  /* ---------- Actions ---------- */
  const toggleCaptions = useCallback(() => {
    const next = !prefs.captionsOn
    updatePrefs({ captionsOn: next })
    announce(next ? "자막 켜짐" : "자막 꺼짐")
  }, [prefs.captionsOn, updatePrefs, announce])
  const skip = useCallback((delta: number) => {
    seek(state.time + delta)
    announce(delta > 0 ? `${delta}초 앞으로` : `${-delta}초 뒤로`)
  }, [seek, state.time, announce])
  const changeRate = useCallback((rate: number) => { setRate(rate); announce(`재생 속도 ${rate}배`) }, [setRate, announce])
  const changeVolume = useCallback((volume: number) => { setVolume(volume); announce(`볼륨 ${Math.round(volume * 100)}%`) }, [setVolume, announce])

  /* ---------- Keyboard shortcuts ---------- */
  const handleKey = useCallback((event: KeyboardEvent | ReactKeyboardEvent) => {
    if (event.altKey || event.ctrlKey || event.metaKey || isTypingTarget(event.target)) return
    const target = event.target as HTMLElement
    const onSlider = target.closest?.("[data-slot=slider]") || target.getAttribute?.("role") === "slider"
    const onButton = target.tagName === "BUTTON" || target.tagName === "A"
    const key = event.key
    const run = (fn: () => void) => { event.preventDefault(); fn(); revealControls() }
    if ((key === " " || key === "Enter") && onButton) return
    if (onSlider && ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "PageUp", "PageDown"].includes(key)) return
    switch (key) {
      case " ": case "k": case "K": return run(() => { toggle(); announce(state.playing ? "일시정지" : "재생") })
      case "ArrowLeft": return run(() => skip(-5))
      case "ArrowRight": return run(() => skip(5))
      case "j": case "J": return run(() => skip(-10))
      case "l": case "L": return run(() => skip(10))
      case "ArrowUp": return run(() => changeVolume(state.volume + 0.1))
      case "ArrowDown": return run(() => changeVolume(state.volume - 0.1))
      case "m": case "M": return run(() => { setMuted(!state.muted); announce(state.muted ? "음소거 해제" : "음소거") })
      case "c": case "C": return run(toggleCaptions)
      case "f": case "F": return run(() => void toggleFullscreen())
      case "Home": return run(() => seek(0))
      case "End": return run(() => seek(state.duration))
      case ">": return run(() => changeRate(Math.min(2, Math.round((state.rate + 0.25) * 100) / 100)))
      case "<": return run(() => changeRate(Math.max(0.5, Math.round((state.rate - 0.25) * 100) / 100)))
      case "?": return run(() => setShortcutsOpen(true))
      case "Escape": if (fullscreen) return run(() => void toggleFullscreen()); return
      default:
        if (/^[0-9]$/.test(key)) return run(() => seek((state.duration * Number(key)) / 10))
    }
  }, [toggle, skip, changeVolume, setMuted, toggleCaptions, toggleFullscreen, seek, changeRate, announce, revealControls, state.playing, state.volume, state.muted, state.duration, state.rate, fullscreen])

  // Shortcuts also work when nothing in particular is focused (e.g. right after page load).
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (settingsOpen || shortcutsOpen) return
      if (document.activeElement === document.body) handleKey(event)
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [handleKey, settingsOpen, shortcutsOpen])

  const VolumeIcon = state.muted || state.volume === 0 ? VolumeX : state.volume < 0.5 ? Volume1 : Volume2

  return (
    <div
      ref={rootRef}
      role="region"
      aria-label={`동영상 플레이어: ${media.title}`}
      aria-describedby="player-shortcut-hint"
      tabIndex={0}
      onKeyDown={event => { if (!settingsOpen && !shortcutsOpen) handleKey(event) }}
      onPointerMove={event => { if (event.pointerType === "mouse") revealControls() }}
      onPointerDownCapture={() => { pressedWhileHidden.current = !showControls }}
      onFocus={revealControls}
      className={cn(
        "group/player @container relative isolate w-full overflow-hidden bg-black text-white outline-none select-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        fullscreen ? "fixed inset-0 z-[100] flex items-center justify-center" : "aspect-video rounded-2xl shadow-lift",
        !showControls && "cursor-none",
      )}
    >
      <span id="player-shortcut-hint" className="sr-only">스페이스바로 재생과 일시정지, C로 자막, F로 전체 화면. 물음표 키로 모든 단축키를 볼 수 있어요.</span>

      {/* Media layer */}
      <div className={cn("absolute inset-0", fullscreen && "relative aspect-video max-h-full w-full")} onClick={() => {
        // When controls are hidden (e.g. on touch screens), the first tap only reveals them.
        if (pressedWhileHidden.current) return revealControls()
        toggle()
        revealControls()
      }} aria-hidden>
        {media.src ? (
          <video ref={videoRef} src={media.src} className="size-full object-contain" playsInline preload="metadata" poster={media.poster} />
        ) : (
          <div className="size-full bg-cover bg-center" style={{ backgroundImage: media.poster ? `linear-gradient(180deg,rgb(0 0 0/.1),rgb(0 0 0/.35)),url('${media.poster}')` : undefined }} />
        )}
      </div>

      {/* Captions: placed relative to the video box, never under the controls */}
      <div className={cn("pointer-events-none absolute inset-0 @container", fullscreen && "inset-auto aspect-video max-h-full w-full")}>
        <CaptionOverlay cues={cues} style={captionStyle} placement={prefs.placement} reservedBottom={showControls ? controlsHeight : 0} lang={track?.language ?? "ko"} />
      </div>

      {!media.src && (
        <span className="pointer-events-none absolute top-3 left-3 z-20 rounded-md bg-black/70 px-2 py-1 text-xs font-medium">
          데모 재생 · 실제 영상 없이 자막 타이밍만 재생돼요
        </span>
      )}

      {state.buffering && <Loader2 className="absolute top-1/2 left-1/2 z-20 size-10 -translate-1/2 animate-spin" aria-label="불러오는 중" />}

      {!state.playing && !state.buffering && (
        <button
          type="button"
          onClick={() => { play(); revealControls() }}
          aria-label="재생"
          className="absolute top-1/2 left-1/2 z-40 flex size-14 -translate-1/2 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-lift transition-transform hover:scale-105 motion-reduce:hover:scale-100 @md:size-16 @lg:size-20"
        >
          <Play className="size-7 translate-x-0.5 fill-current" aria-hidden />
        </button>
      )}

      {state.error && (
        <div role="alert" className="absolute inset-x-4 top-12 z-30 mx-auto flex max-w-md flex-col items-center gap-2 rounded-xl bg-black/85 p-4 text-center text-sm">
          <p>{state.error}</p>
          <Button size="sm" variant="secondary" onClick={clearError}>닫기</Button>
        </div>
      )}

      {/* OSD */}
      <div role="status" aria-live="polite" className="pointer-events-none absolute top-4 right-4 z-30">
        {announcement && (
          <span key={announcement.key} className="block rounded-lg bg-black/75 px-3 py-1.5 text-sm font-medium animate-in fade-in-0 motion-reduce:animate-none">
            {announcement.text}
          </span>
        )}
      </div>

      {/* Controls */}
      <div
        data-player-controls
        ref={controlsRef}
        className={cn(
          // The container itself lets taps through; only the actual controls receive them.
          "pointer-events-none absolute inset-x-0 bottom-0 z-30 flex flex-col gap-1 bg-gradient-to-t from-black/85 via-black/50 to-transparent px-3 pt-6 pb-1.5 transition-opacity duration-200 motion-reduce:transition-none @lg:px-5 @lg:pt-10 @lg:pb-3 *:pointer-events-auto",
          showControls ? "opacity-100" : "opacity-0 *:pointer-events-none",
        )}
        // Keep controls in the a11y tree even when visually hidden; focusing them reveals them.
      >
        <Slider
          value={state.time}
          min={0}
          max={Math.max(state.duration, 0.1)}
          step={0.1}
          thumbLabel="재생 위치"
          getValueText={(_, value) => `${spokenClock(value)} / 전체 ${spokenClock(state.duration)}`}
          trackClassName="bg-white/25"
          rangeClassName="bg-progress"
          thumbClassName="border-white bg-white"
          onValueChange={value => seek(typeof value === "number" ? value : value[0])}
        />
        <div className="flex items-center gap-0.5 @lg:gap-1">
          <ControlButton label={state.playing ? "일시정지 (K)" : "재생 (K)"} onClick={toggle}>
            {state.playing ? <Pause className="fill-current" aria-hidden /> : <Play className="fill-current" aria-hidden />}
          </ControlButton>
          <ControlButton label="10초 뒤로 (J)" onClick={() => skip(-10)} className="hidden @md:inline-flex"><RotateCcw aria-hidden /></ControlButton>
          <ControlButton label="10초 앞으로 (L)" onClick={() => skip(10)} className="hidden @md:inline-flex"><RotateCw aria-hidden /></ControlButton>
          <ControlButton label={state.muted ? "음소거 해제 (M)" : "음소거 (M)"} onClick={() => setMuted(!state.muted)} disabled={!media.src}><VolumeIcon aria-hidden /></ControlButton>
          {media.src && (
            <div className="hidden w-24 @2xl:block">
              <Slider value={state.muted ? 0 : state.volume} min={0} max={1} step={0.05} thumbLabel="볼륨" getValueText={(_, v) => `${Math.round(v * 100)}%`} trackClassName="bg-white/25" rangeClassName="bg-white" thumbClassName="border-white bg-white" onValueChange={value => setVolume(typeof value === "number" ? value : value[0])} />
            </div>
          )}
          <span className="ml-1 font-mono text-xs tabular-nums @lg:text-sm" aria-hidden>
            {formatClock(state.time)} / {formatClock(state.duration)}
          </span>
          <span className="flex-1" />
          {state.rate !== 1 && <span className="mr-1 rounded bg-white/15 px-1.5 py-0.5 text-xs tabular-nums" aria-hidden>{state.rate}x</span>}
          <ControlButton
            label={prefs.captionsOn ? "자막 끄기 (C)" : "자막 켜기 (C)"}
            pressed={prefs.captionsOn}
            onClick={toggleCaptions}
            disabled={!track}
          >
            {prefs.captionsOn ? <Captions aria-hidden /> : <CaptionsOff aria-hidden />}
          </ControlButton>
          <PlayerSettings
            open={settingsOpen}
            onOpenChange={setSettingsOpen}
            tracks={media.tracks}
            prefs={prefs}
            rate={state.rate}
            onPrefsChange={updatePrefs}
            onRateChange={changeRate}
            onAddTrack={onAddTrack}
            trigger={<Button variant="ghost" size="icon-lg" className="text-white hover:bg-white/15 hover:text-white" aria-label="자막 및 재생 설정"><Settings2 aria-hidden /></Button>}
          />
          <ControlButton label="단축키 보기 (?)" onClick={() => setShortcutsOpen(true)} className="hidden @lg:inline-flex"><Keyboard aria-hidden /></ControlButton>
          <ControlButton label={fullscreen ? "전체 화면 종료 (F)" : "전체 화면 (F)"} onClick={() => void toggleFullscreen()}>
            {fullscreen ? <Minimize aria-hidden /> : <Maximize aria-hidden />}
          </ControlButton>
        </div>
      </div>

      <ShortcutsDialog open={shortcutsOpen} onOpenChange={setShortcutsOpen} />
    </div>
  )
}

function ControlButton({ label, onClick, children, pressed, disabled, className }: { label: string; onClick: () => void; children: React.ReactNode; pressed?: boolean; disabled?: boolean; className?: string }) {
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <Button
            variant="ghost"
            size="icon-lg"
            aria-label={label.replace(/ \(.+\)$/, "")}
            aria-keyshortcuts={/\((.+)\)$/.exec(label)?.[1]}
            aria-pressed={pressed}
            disabled={disabled}
            onClick={onClick}
            className={cn("text-white hover:bg-white/15 hover:text-white aria-pressed:bg-white/20", className)}
          />
        }
      >
        {children}
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  )
}
