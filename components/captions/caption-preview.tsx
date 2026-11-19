"use client"

import { useState } from "react"
import { SegmentedControl } from "@/components/common/segmented-control"
import { useCaptionStore } from "@/lib/captions/store"
import { PREVIEW_SAMPLES } from "@/lib/demo/media"
import { CaptionOverlay } from "./caption-overlay"

const BACKDROPS = {
  scene: { label: "영상 장면", style: { backgroundImage: "linear-gradient(180deg,rgb(0 0 0/.05),rgb(0 0 0/.25)),url('/cinematic-scene.png')", backgroundSize: "cover", backgroundPosition: "center 40%" } },
  dark: { label: "어두운 장면", style: { backgroundImage: "radial-gradient(circle at 30% 30%,#1d2233,#05060a 70%)" } },
  bright: { label: "밝은 장면", style: { backgroundImage: "linear-gradient(180deg,#f8fbff,#dfe9f5 60%,#ffffff)" } },
  busy: { label: "복잡한 장면", style: { backgroundImage: "repeating-linear-gradient(45deg,#ffffff 0 6px,#111111 6px 12px),linear-gradient(90deg,#f43f5e,#22d3ee)", backgroundBlendMode: "multiply" } },
} as const

const SAMPLES = { dialogue: "대화", multi: "여러 화자", effect: "효과음", music: "음악", long: "긴 문장" } as const

/**
 * Live caption preview. Shows the user's *current* caption style over different
 * kinds of scenes so readability can be judged before watching.
 */
export function CaptionPreview({ compact = false }: { compact?: boolean }) {
  const style = useCaptionStore(s => s.current)
  const [backdrop, setBackdrop] = useState<keyof typeof BACKDROPS>("scene")
  const [sample, setSample] = useState<keyof typeof SAMPLES>("multi")

  return (
    <figure className="flex flex-col gap-3">
      <div
        role="img"
        aria-label={`자막 미리보기: ${BACKDROPS[backdrop].label} 위에 ${SAMPLES[sample]} 자막`}
        className="@container relative aspect-video w-full overflow-hidden rounded-2xl border border-border bg-black shadow-lift"
        style={BACKDROPS[backdrop].style}
      >
        <CaptionOverlay cues={PREVIEW_SAMPLES[sample]} style={style} />
      </div>
      {!compact && (
        <figcaption className="flex flex-col gap-3">
          <SegmentedControl legend="미리보기 장면" size="sm" value={backdrop} onChange={setBackdrop} options={Object.entries(BACKDROPS).map(([value, item]) => ({ value: value as keyof typeof BACKDROPS, label: item.label }))} />
          <SegmentedControl legend="미리보기 자막 종류" size="sm" value={sample} onChange={setSample} options={Object.entries(SAMPLES).map(([value, label]) => ({ value: value as keyof typeof SAMPLES, label }))} />
        </figcaption>
      )}
    </figure>
  )
}
