"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useId, useRef, useState } from "react"
import { Captions, FileVideo2, Globe2, LockKeyhole, Play, Subtitles } from "lucide-react"
import { toast } from "sonner"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { parseSubtitles } from "@/lib/captions/format"
import type { CaptionTrack } from "@/lib/captions/types"
import { DEMO_MEDIA } from "@/lib/demo/media"
import { MAX_SUBTITLE_BYTES, SUBTITLE_ACCEPT, openLocalMedia } from "@/lib/player/local-media"

export function WatchIndex() {
  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-8 px-4 pt-4 pb-28 sm:px-6 lg:px-8 lg:pb-12">
      <header>
        <p className="text-xs font-semibold tracking-[0.14em] text-link uppercase">Watch</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">영상 보기</h1>
        <p className="mt-1 text-sm text-muted-foreground">내 자막 스타일로 영상을 감상하세요. 화자, 효과음, 음악까지 함께 표시돼요.</p>
      </header>

      <LocalOpenCard />

      <section aria-labelledby="demo-heading" className="flex flex-col gap-4">
        <div>
          <h2 id="demo-heading" className="text-lg font-semibold">샘플 영상 <Badge variant="outline" className="ml-1 align-middle">DEMO</Badge></h2>
          <p className="text-sm text-muted-foreground">실제 영상 파일 없이 장면 이미지 위에서 자막 타이밍만 재생하는 체험용 샘플이에요.</p>
        </div>
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {DEMO_MEDIA.map(media => (
            <li key={media.id}>
              <Link href={`/watch/${media.id}`} className="group flex h-full flex-col overflow-hidden rounded-2xl border border-border bg-card transition-colors hover:border-ring">
                <span className="relative block aspect-video bg-cover bg-center" style={{ backgroundImage: `url('${media.image}')` }} aria-hidden>
                  <span className="absolute inset-0 bg-gradient-to-t from-black/70 to-transparent" />
                  <span className="absolute inset-0 flex items-center justify-center opacity-80 transition-opacity group-hover:opacity-100">
                    <span className="flex size-11 items-center justify-center rounded-full bg-primary text-primary-foreground"><Play className="size-4 translate-x-px fill-current" /></span>
                  </span>
                  <span className="absolute right-2 bottom-2 rounded bg-black/70 px-1.5 py-0.5 text-[11px] text-white">{media.runtimeLabel}</span>
                </span>
                <span className="flex flex-1 flex-col gap-1.5 p-3">
                  <span className="font-medium">{media.title}</span>
                  <span className="text-xs text-muted-foreground">{media.category} · {media.year}</span>
                  <span className="mt-auto flex items-center gap-1.5 pt-1 text-xs text-muted-foreground">
                    <Globe2 className="size-3.5" aria-hidden /> {media.tracks.map(t => t.label.replace(" (CC)", "")).join(" · ")} CC
                  </span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}

function LocalOpenCard() {
  const router = useRouter()
  const videoRef = useRef<HTMLInputElement>(null)
  const subRef = useRef<HTMLInputElement>(null)
  const [video, setVideo] = useState<File | null>(null)
  const [subtitle, setSubtitle] = useState<{ file: File; track: CaptionTrack } | null>(null)
  const hintId = useId()

  const pickSubtitle = async (file?: File) => {
    if (!file) return
    if (file.size > MAX_SUBTITLE_BYTES) return void toast.error("자막 파일이 너무 커요. 5MB 이하의 SRT 또는 VTT 파일을 선택해 주세요.")
    const result = parseSubtitles(await file.text(), file.name.toLowerCase().endsWith(".vtt") ? "vtt" : file.name.toLowerCase().endsWith(".srt") ? "srt" : undefined)
    if (!result.cues.length) return void toast.error(result.warnings.at(-1) ?? "자막을 읽지 못했어요.")
    if (result.warnings.length) toast.warning(result.warnings[0])
    setSubtitle({ file, track: { id: "file", language: "und", label: file.name, cues: result.cues } })
  }

  const pickVideo = (file?: File) => {
    if (!file) return
    if (!file.type.startsWith("video/")) return void toast.error("동영상 파일을 선택해 주세요. (MP4, WebM 등)")
    setVideo(file)
  }

  const start = () => {
    if (!video) return
    openLocalMedia(video, subtitle ? [subtitle.track] : [])
    router.push("/watch/local")
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><FileVideo2 className="size-4 text-link" aria-hidden /> 내 기기의 영상 열기</CardTitle>
        <CardDescription id={hintId} className="flex items-start gap-1.5">
          <LockKeyhole className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          파일은 서버로 업로드되지 않고 이 브라우저 안에서만 재생돼요. 새로고침하면 다시 선택해야 해요.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <FilePick
            icon={<FileVideo2 className="size-5" aria-hidden />}
            title="동영상 파일"
            hint="MP4(H.264) 또는 WebM 권장"
            fileName={video?.name}
            onClick={() => videoRef.current?.click()}
          />
          <FilePick
            icon={<Subtitles className="size-5" aria-hidden />}
            title="자막 파일 (선택)"
            hint={subtitle ? `자막 ${subtitle.track.cues.length}개 · 화자·효과음 자동 인식` : "SRT 또는 WebVTT"}
            fileName={subtitle?.file.name}
            onClick={() => subRef.current?.click()}
          />
        </div>
        <input ref={videoRef} type="file" accept="video/*" className="sr-only" tabIndex={-1} aria-hidden onChange={event => { pickVideo(event.target.files?.[0]); event.target.value = "" }} />
        <input ref={subRef} type="file" accept={SUBTITLE_ACCEPT} className="sr-only" tabIndex={-1} aria-hidden onChange={event => { void pickSubtitle(event.target.files?.[0]); event.target.value = "" }} />
        <div className="flex flex-wrap items-center gap-3">
          <Button size="lg" disabled={!video} onClick={start} aria-describedby={hintId}><Play aria-hidden className="fill-current" /> 재생하기</Button>
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><Captions className="size-3.5" aria-hidden /> AI 자막 생성은 아직 연결되지 않았어요. 지금은 가지고 있는 자막 파일을 불러올 수 있어요.</p>
        </div>
      </CardContent>
    </Card>
  )
}

function FilePick({ icon, title, hint, fileName, onClick }: { icon: React.ReactNode; title: string; hint: string; fileName?: string; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="flex items-center gap-3 rounded-xl border border-dashed border-border bg-surface p-3 text-left transition-colors hover:border-ring">
      <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-accent text-accent-foreground">{icon}</span>
      <span className="min-w-0">
        <span className="block text-sm font-medium">{title}</span>
        <span className="block truncate text-xs text-muted-foreground">{fileName ? `선택됨: ${fileName}` : hint}</span>
        {fileName && <span className="block text-xs text-muted-foreground">{hint}</span>}
      </span>
    </button>
  )
}
