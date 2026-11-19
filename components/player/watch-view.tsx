"use client"

import Link from "next/link"
import { useState, useSyncExternalStore } from "react"
import { ArrowLeft, Captions, FileText, Settings2 } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { cueToPlainText, formatClock } from "@/lib/captions/format"
import { CUE_KIND_LABEL, type CaptionTrack } from "@/lib/captions/types"
import { VideoPlayer, type PlayerMedia } from "./video-player"

const noopSubscribe = () => () => {}

export function WatchView({
  media,
  meta,
  badge,
}: {
  media: PlayerMedia
  meta: string
  badge: { label: string; description: string }
}) {
  // Player state comes from localStorage, so render it on the client only (no hydration mismatch).
  const mounted = useSyncExternalStore(noopSubscribe, () => true, () => false)
  const [extraTracks, setExtraTracks] = useState<CaptionTrack[]>([])
  const tracks = [...media.tracks, ...extraTracks]
  const [transcriptTrack, setTranscriptTrack] = useState<string | null>(null)
  const shownTrack = tracks.find(t => t.id === transcriptTrack) ?? tracks[0]

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-5 px-4 pt-4 pb-28 sm:px-6 lg:px-8 lg:pb-12">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="ghost" size="sm" nativeButton={false} render={<Link href="/watch" />}><ArrowLeft aria-hidden /> 영상 목록</Button>
        <span className="flex-1" />
        <Button variant="outline" size="sm" nativeButton={false} render={<Link href="/settings/captions" />}><Settings2 aria-hidden /> 자막 스타일 편집</Button>
      </div>

      {mounted ? (
        <VideoPlayer media={{ ...media, tracks }} onAddTrack={track => setExtraTracks(previous => [...previous, track])} />
      ) : (
        <Skeleton className="aspect-video w-full rounded-2xl" aria-label="플레이어를 준비하는 중" />
      )}

      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">{media.title}</h1>
          <Badge variant="outline" title={badge.description}>{badge.label}</Badge>
        </div>
        <p className="text-sm text-muted-foreground">{meta}</p>
        <p className="text-xs text-muted-foreground">{badge.description}</p>
      </div>

      <section aria-labelledby="transcript-heading" className="rounded-2xl border border-border bg-card">
        <details className="group">
          <summary className="flex cursor-pointer list-none items-center gap-2 rounded-2xl p-4 text-sm font-medium [&::-webkit-details-marker]:hidden">
            <FileText className="size-4 text-link" aria-hidden />
            <span id="transcript-heading">자막 전체 텍스트</span>
            <span className="hidden text-muted-foreground sm:inline">· 스크린 리더와 점자 단말기로 읽기 좋은 형식</span>
            <span className="ml-auto text-xs text-muted-foreground group-open:hidden">펼치기</span>
            <span className="ml-auto hidden text-xs text-muted-foreground group-open:inline">접기</span>
          </summary>
          <div className="flex flex-col gap-3 border-t border-border p-4">
            {tracks.length > 1 && (
              <div className="flex flex-wrap gap-2" role="group" aria-label="텍스트로 볼 자막 언어">
                {tracks.map(t => (
                  <Button key={t.id} size="sm" variant={t.id === shownTrack?.id ? "secondary" : "ghost"} aria-pressed={t.id === shownTrack?.id} onClick={() => setTranscriptTrack(t.id)}>
                    {t.label}
                  </Button>
                ))}
              </div>
            )}
            {shownTrack ? (
              <ol className="flex max-h-96 flex-col gap-1 overflow-y-auto pr-1" lang={shownTrack.language}>
                {shownTrack.cues.map(cue => (
                  <li key={cue.id} className="grid grid-cols-[3.5rem_1fr] gap-3 rounded-md px-2 py-1.5 text-sm odd:bg-surface">
                    <span className="font-mono text-xs text-muted-foreground tabular-nums">{formatClock(cue.start)}</span>
                    <span>
                      <span className="sr-only">{CUE_KIND_LABEL[cue.kind]}: </span>
                      {cueToPlainText(cue)}
                    </span>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="flex items-center gap-2 text-sm text-muted-foreground"><Captions className="size-4" aria-hidden /> 이 영상에는 아직 자막이 없어요.</p>
            )}
          </div>
        </details>
      </section>
    </div>
  )
}
