"use client"

import Link from "next/link"
import { useEffect, useState, useSyncExternalStore } from "react"
import { Pause, Play, Settings2 } from "lucide-react"
import { CaptionOverlay } from "@/components/captions/caption-overlay"
import { Button } from "@/components/ui/button"
import { useCaptionStore } from "@/lib/captions/store"
import { DEMO_MEDIA } from "@/lib/demo/media"

const CUES = DEMO_MEDIA[0].tracks[0].cues.slice(1, 9)
const STEP_MS = 3200

const MOTION_QUERY = "(prefers-reduced-motion: reduce)"
const subscribeMotion = (onChange: () => void) => {
  const media = window.matchMedia(MOTION_QUERY)
  media.addEventListener("change", onChange)
  return () => media.removeEventListener("change", onChange)
}
const prefersReducedMotion = () => window.matchMedia(MOTION_QUERY).matches || document.documentElement.dataset.reduceMotion === "reduce"

/**
 * Hero preview: sample captions cycle over a still scene, rendered with the
 * visitor's own caption style. Auto-advancing content can be paused (WCAG 2.2.2).
 */
export function HeroDemo() {
  const style = useCaptionStore(s => s.current)
  const [index, setIndex] = useState(0)
  // Server snapshot = reduced, so nothing animates before we know the preference.
  const reduceMotion = useSyncExternalStore(subscribeMotion, prefersReducedMotion, () => true)
  const [userPlaying, setPlaying] = useState<boolean | null>(null)
  const playing = userPlaying ?? !reduceMotion

  useEffect(() => {
    if (!playing) return
    const timer = setInterval(() => setIndex(i => (i + 1) % CUES.length), STEP_MS)
    return () => clearInterval(timer)
  }, [playing])

  const cue = CUES[index]

  return (
    <figure className="flex flex-col gap-3">
      <div
        className="@container relative aspect-video w-full overflow-hidden rounded-2xl border border-border bg-black bg-cover bg-center shadow-lift"
        style={{ backgroundImage: "url('/cinematic-scene.png')" }}
      >
        <span className="absolute top-3 left-3 rounded-md bg-black/65 px-2 py-1 text-[11px] font-medium text-white">ex) ai 활용한 DEMO · 샘플 자막</span>
        <CaptionOverlay cues={[cue]} style={style} />
      </div>
      <figcaption className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        <Button variant="outline" size="sm" onClick={() => setPlaying(!playing)} aria-label={playing ? "자막 미리보기 일시정지" : "자막 미리보기 재생"}>
          {playing ? <Pause aria-hidden /> : <Play aria-hidden />}
          {playing ? "일시정지" : "재생"}
        </Button>
        <Button variant="ghost" size="sm" onClick={() => setIndex(i => (i + 1) % CUES.length)}>다음 자막</Button>
        <span className="sr-only" aria-live={playing ? "off" : "polite"}>
          {cue.speaker ? `${cue.speaker}: ` : ""}{cue.text}
        </span>
        <Link href="/settings/captions" className="ml-auto flex min-h-8 items-center gap-1 rounded text-link hover:underline">
          <Settings2 className="size-4" aria-hidden /> 내 자막 스타일로 보여요
        </Link>
      </figcaption>
    </figure>
  )
}
