"use client"

import Link from "next/link"
import { FileVideo2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { localMediaStore } from "@/lib/player/local-media"
import { WatchView } from "./watch-view"

export function LocalWatch() {
  const media = localMediaStore.useStore(s => s.media)
  if (!media) {
    return (
      <div className="mx-auto flex w-full max-w-lg flex-col items-center gap-4 px-4 py-20 text-center">
        <span className="flex size-12 items-center justify-center rounded-2xl bg-accent text-accent-foreground"><FileVideo2 className="size-6" aria-hidden /></span>
        <h1 className="text-xl font-semibold">열려 있는 영상이 없어요</h1>
        <p className="text-sm text-muted-foreground">보안상 새로고침하면 다시 선택해야 해요.</p>
        <Button nativeButton={false} render={<Link href="/watch" />}>영상 다시 선택하기</Button>
      </div>
    )
  }
  return (
    <WatchView
      media={{ id: media.id, title: media.title, src: media.src, tracks: media.tracks }}
      meta={`내 기기의 파일 · ${media.sizeLabel}`}
      badge={{ label: "로컬 재생", description: "업로드 없이 이 브라우저에서만 재생 중이에요." }}
    />
  )
}
