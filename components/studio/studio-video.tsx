"use client"

import { useEffect, useMemo, useRef, useState } from "react"
import { Captions, CaptionsOff, CloudUpload, FileVideo2, Pause, Play, StepBack, StepForward } from "lucide-react"
import { toast } from "sonner"
import { CaptionOverlay } from "@/components/captions/caption-overlay"
import { Button } from "@/components/ui/button"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { usePlayback, type PlaybackSource } from "@/hooks/use-playback"
import { activeCuesAt } from "@/lib/captions/format"
import { useCaptionStore } from "@/lib/captions/store"
import { findDemoMedia } from "@/lib/demo/media"
import { cloudMedia, cloudMediaStore, useCloudMedia } from "@/lib/studio/cloud-media"
import { clearPendingMedia, peekPendingMedia } from "@/lib/studio/pending-media"
import { formatTimeInput } from "@/lib/studio/quality"
import { playheadStore, registerPlayerControls, selectCues, studioActions, useStudio } from "@/lib/studio/store"
import { cn } from "@/lib/utils"
import { CloudMediaDialog, OPEN_CLOUD_MEDIA_EVENT } from "./cloud-media-dialog"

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
  const [localFile, setLocalFile] = useState<{ src: string; name: string; file: File } | null>(() => {
    const file = peekPendingMedia(projectId)
    return file ? { src: URL.createObjectURL(file), name: file.name, file } : null
  })
  useEffect(() => { clearPendingMedia(projectId) }, [projectId])
  // Account storage: only for projects saved to the account (location "cloud").
  const location = useStudio(s => s.location)
  const cloudAvailable = location === "cloud"
  const cloud = useCloudMedia(s => s.playback)
  const cloudItems = useCloudMedia(s => s.items)
  const [cloudOpen, setCloudOpen] = useState(false)
  useEffect(() => {
    const open = () => setCloudOpen(true)
    window.addEventListener(OPEN_CLOUD_MEDIA_EVENT, open)
    return () => window.removeEventListener(OPEN_CLOUD_MEDIA_EVENT, open)
  }, [])
  useEffect(() => {
    cloudMedia.bind(cloudAvailable ? projectId : null)
    if (cloudAvailable) void cloudMedia.refresh()
    return () => cloudMedia.bind(null)
  }, [cloudAvailable, projectId])
  const [captionsOn, setCaptionsOn] = useState(true)
  const fileRef = useRef<HTMLInputElement>(null)

  const demo = media?.kind === "demo" ? findDemoMedia(media.id) : undefined
  const lastEnd = cues.length ? cues[cues.length - 1].end : 0
  // Coarse duration for subtitle-only projects: grows in 30s steps as captions are added.
  const simulatedDuration = Math.max(30, Math.ceil((lastEnd + 5) / 30) * 30)
  const source = useMemo<PlaybackSource>(
    () =>
      cloud ? { kind: "video", src: cloud.url }
      : localFile ? { kind: "video", src: localFile.src }
      : { kind: "demo", duration: demo?.demoDuration ?? simulatedDuration },
    [cloud, localFile, demo?.demoDuration, simulatedDuration],
  )
  const { state, videoRef, toggle, seek, play, pause } = usePlayback(source, { time: 0, rate: 1, volume: 1, muted: false })

  useEffect(() => {
    playheadStore.setState({ time: state.time, duration: state.duration, playing: state.playing })
  }, [state.time, state.duration, state.playing])
  useEffect(() => {
    registerPlayerControls({ seek, toggle, play, pause })
    return () => registerPlayerControls(null)
  }, [seek, toggle, play, pause])

  // Signed links expire after a few minutes; the next range request then fails. Get a new link
  // (the player restores its position on loadedmetadata). Two failed renewals in a row = give up.
  const renewals = useRef(0)
  const cloudUrl = cloud?.url
  useEffect(() => {
    const video = videoRef.current
    if (!video || !cloudUrl) return
    const onError = () => {
      if (renewals.current >= 2) return
      renewals.current++
      const before = cloudMediaStore.getState().playback?.url
      void cloudMedia.refreshPlayback().then(ok => {
        if (!ok) return void toast.error("클라우드 파일을 다시 불러오지 못했어요.")
        // Renewed within the same second = same signed URL: src won't change, so reload explicitly.
        if (cloudMediaStore.getState().playback?.url === before) video.load()
      })
    }
    const onLoaded = () => { renewals.current = 0 }
    video.addEventListener("error", onError)
    video.addEventListener("loadedmetadata", onLoaded)
    return () => { video.removeEventListener("error", onError); video.removeEventListener("loadedmetadata", onLoaded) }
  }, [cloudUrl, videoRef])

  const active = captionsOn ? activeCuesAt(cues, state.time) : []

  const connect = (file?: File) => {
    if (!file) return
    if (!file.type.startsWith("video/")) return void toast.error("동영상 파일을 선택해 주세요.")
    if (media?.kind === "local" && (media.name !== file.name || media.size !== file.size)) {
      toast.warning("프로젝트에 기록된 파일과 이름이나 크기가 달라요.", { description: `기록된 파일: ${media.name}. 다른 영상이라면 자막 타이밍이 맞지 않을 수 있어요.` })
    }
    // Release the previous file (unmount cleanup is skipped on purpose: StrictMode would revoke a URL still in use).
    if (localFile) URL.revokeObjectURL(localFile.src)
    setLocalFile({ src: URL.createObjectURL(file), name: file.name, file })
    cloudMedia.stopPlayback()
    studioActions.setMedia({ kind: "local", name: file.name, size: file.size })
  }

  const playable = Boolean(cloud || localFile)
  const needsFile = !playable && media?.kind === "local"
  const latestCloud = cloudAvailable && !playable ? cloudItems?.[0] : undefined
  const playLatest = async () => {
    if (!latestCloud) return
    const error = await cloudMedia.play(latestCloud)
    if (error) toast.error(error)
  }

  return (
    <div className={cn("flex min-h-0 flex-col gap-2", className)}>
      <div className="@container relative mx-auto aspect-video w-full overflow-hidden rounded-xl bg-black" role="region" aria-label="자막 미리보기 영상">
        {playable ? (
          <video ref={videoRef} src={cloud?.url ?? localFile?.src} className="size-full object-contain" playsInline preload="metadata" onClick={toggle} />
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
        {(!playable || cloud) && (
          <span className="pointer-events-none absolute top-2 left-2 max-w-[calc(100%-1rem)] truncate rounded bg-black/70 px-2 py-0.5 text-[11px] font-medium text-white">
            {cloud ? `클라우드 파일 · ${cloud.name}` : demo ? "데모 타임라인 · 실제 영상 없음" : needsFile ? "영상 미연결" : "영상 없이 자막만 편집 중"}
          </span>
        )}
        {(needsFile || (!playable && media?.kind === "none")) && (
          <div className="absolute inset-x-3 bottom-3 flex flex-wrap items-center justify-center gap-2">
            <Button size="sm" variant="secondary" onClick={() => fileRef.current?.click()}>
              <FileVideo2 aria-hidden /> {needsFile ? `‘${media.kind === "local" ? media.name : ""}’ 다시 연결` : "영상 파일 연결"}
            </Button>
            {latestCloud && (
              <Button size="sm" variant="secondary" onClick={() => void playLatest()}>
                <Play aria-hidden /> 클라우드 파일 재생
              </Button>
            )}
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
        {location !== undefined && (
          <IconButton label="클라우드 파일" onClick={() => setCloudOpen(true)}><CloudUpload aria-hidden /></IconButton>
        )}
        <IconButton label={captionsOn ? "미리보기 자막 끄기" : "미리보기 자막 켜기"} pressed={captionsOn} onClick={() => setCaptionsOn(v => !v)}>
          {captionsOn ? <Captions aria-hidden /> : <CaptionsOff aria-hidden />}
        </IconButton>
      </div>
      {state.error && <p role="alert" className="text-xs text-destructive">{state.error}</p>}
      {location !== undefined && <CloudMediaDialog open={cloudOpen} onOpenChange={setCloudOpen} available={cloudAvailable} localFile={localFile?.file ?? null} />}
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
