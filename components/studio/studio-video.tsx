"use client"

import { useEffect, useMemo, useRef, useState } from "react"
import { Captions, CaptionsOff, FileVideo2, Pause, Play, StepBack, StepForward } from "lucide-react"
import { toast } from "sonner"
import { CaptionOverlay } from "@/components/captions/caption-overlay"
import { Button } from "@/components/ui/button"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { usePlayback, type PlaybackSource } from "@/hooks/use-playback"
import { activeCuesAt } from "@/lib/captions/format"
import { useCaptionStore } from "@/lib/captions/store"
import { findDemoMedia } from "@/lib/demo/media"
import { clearPendingMedia, peekPendingMedia } from "@/lib/studio/pending-media"
import { formatTimeInput } from "@/lib/studio/quality"
import { playheadStore, registerPlayerControls, selectCues, studioActions, useStudio } from "@/lib/studio/store"
import { cn } from "@/lib/utils"

/**
 * Video preview for the studio. Publishes the playback clock to `playheadStore`
 * so the timeline and list can follow without re-rendering on every frame.
 */
export function StudioVideo({ className }: { className?: string }) {
  const media = useStudio(s => s.project?.media)
  const projectId = useStudio(s => s.project?.id ?? "")
  const cues = useStudio(selectCues)
  const captionStyle = useCaptionStore(s => s.current)
  // A file picked on the "new project" screen is handed over in memory.
  const [localFile, setLocalFile] = useState<{ src: string; name: string } | null>(() => {
    const file = peekPendingMedia(projectId)
    return file ? { src: URL.createObjectURL(file), name: file.name } : null
  })
  useEffect(() => { clearPendingMedia(projectId) }, [projectId])
  const [captionsOn, setCaptionsOn] = useState(true)
  const fileRef = useRef<HTMLInputElement>(null)

  const demo = media?.kind === "demo" ? findDemoMedia(media.id) : undefined
  const lastEnd = cues.length ? cues[cues.length - 1].end : 0
  // Coarse duration for subtitle-only projects: grows in 30s steps as captions are added.
  const simulatedDuration = Math.max(30, Math.ceil((lastEnd + 5) / 30) * 30)
  const source = useMemo<PlaybackSource>(
    () => (localFile ? { kind: "video", src: localFile.src } : { kind: "demo", duration: demo?.demoDuration ?? simulatedDuration }),
    [localFile, demo?.demoDuration, simulatedDuration],
  )
  const { state, videoRef, toggle, seek, play, pause } = usePlayback(source, { time: 0, rate: 1, volume: 1, muted: false })

  useEffect(() => {
    playheadStore.setState({ time: state.time, duration: state.duration, playing: state.playing })
  }, [state.time, state.duration, state.playing])
  useEffect(() => {
    registerPlayerControls({ seek, toggle, play, pause })
    return () => registerPlayerControls(null)
  }, [seek, toggle, play, pause])

  const active = captionsOn ? activeCuesAt(cues, state.time) : []

  const connect = (file?: File) => {
    if (!file) return
    if (!file.type.startsWith("video/")) return void toast.error("동영상 파일을 선택해 주세요.")
    if (media?.kind === "local" && (media.name !== file.name || media.size !== file.size)) {
      toast.warning("프로젝트에 기록된 파일과 이름이나 크기가 달라요.", { description: `기록된 파일: ${media.name}. 다른 영상이라면 자막 타이밍이 맞지 않을 수 있어요.` })
    }
    // Release the previous file (unmount cleanup is skipped on purpose: StrictMode would revoke a URL still in use).
    if (localFile) URL.revokeObjectURL(localFile.src)
    setLocalFile({ src: URL.createObjectURL(file), name: file.name })
    studioActions.setMedia({ kind: "local", name: file.name, size: file.size })
  }

  const needsFile = !localFile && media?.kind === "local"

  return (
    <div className={cn("flex min-h-0 flex-col gap-2", className)}>
      <div className="@container relative mx-auto aspect-video w-full overflow-hidden rounded-xl bg-black" role="region" aria-label="자막 미리보기 영상">
        {localFile ? (
          <video ref={videoRef} src={localFile.src} className="size-full object-contain" playsInline preload="metadata" onClick={toggle} />
        ) : (
          <button
            type="button"
            tabIndex={-1}
            aria-hidden
            onClick={toggle}
            className="block size-full bg-cover bg-center"
            style={{ backgroundImage: demo ? `linear-gradient(180deg,rgb(0 0 0/.1),rgb(0 0 0/.35)),url('${demo.image}')` : "radial-gradient(circle at 30% 30%,#2a2f3f,#0b0c10 70%)" }}
          />
        )}
        <CaptionOverlay cues={active} style={captionStyle} />
        {!localFile && (
          <span className="pointer-events-none absolute top-2 left-2 rounded bg-black/70 px-2 py-0.5 text-[11px] font-medium text-white">
            {demo ? "데모 타임라인 · 실제 영상 없음" : needsFile ? "영상 미연결" : "영상 없이 자막만 편집 중"}
          </span>
        )}
        {(needsFile || media?.kind === "none") && (
          <div className="absolute inset-x-3 bottom-3 flex flex-wrap items-center justify-center gap-2">
            <Button size="sm" variant="secondary" onClick={() => fileRef.current?.click()}>
              <FileVideo2 aria-hidden /> {needsFile ? `‘${media.kind === "local" ? media.name : ""}’ 다시 연결` : "영상 파일 연결"}
            </Button>
          </div>
        )}
        <input ref={fileRef} type="file" accept="video/*" className="sr-only" tabIndex={-1} aria-hidden onChange={event => { connect(event.target.files?.[0]); event.target.value = "" }} />
      </div>

      <div className="flex items-center gap-1 rounded-lg border border-border bg-card px-1.5 py-1">
        <IconButton label={state.playing ? "일시정지 (Space)" : "재생 (Space)"} onClick={toggle}>
          {state.playing ? <Pause className="fill-current" aria-hidden /> : <Play className="fill-current" aria-hidden />}
        </IconButton>
        <IconButton label="1초 뒤로" onClick={() => seek(state.time - 1)}><StepBack aria-hidden /></IconButton>
        <IconButton label="1초 앞으로" onClick={() => seek(state.time + 1)}><StepForward aria-hidden /></IconButton>
        <span className="ml-1 font-mono text-xs tabular-nums" aria-label={`현재 위치 ${formatTimeInput(state.time)}`}>
          {formatTimeInput(state.time)} <span className="text-muted-foreground">/ {formatTimeInput(state.duration)}</span>
        </span>
        <span className="flex-1" />
        <IconButton label={captionsOn ? "미리보기 자막 끄기" : "미리보기 자막 켜기"} pressed={captionsOn} onClick={() => setCaptionsOn(v => !v)}>
          {captionsOn ? <Captions aria-hidden /> : <CaptionsOff aria-hidden />}
        </IconButton>
      </div>
      {state.error && <p role="alert" className="text-xs text-destructive">{state.error}</p>}
    </div>
  )
}

function IconButton({ label, onClick, pressed, children }: { label: string; onClick: () => void; pressed?: boolean; children: React.ReactNode }) {
  return (
    <Tooltip>
      <TooltipTrigger render={<Button variant="ghost" size="icon" aria-label={label.replace(/ \(.+\)$/, "")} aria-pressed={pressed} onClick={onClick} className="aria-pressed:bg-accent" />}>
        {children}
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  )
}
