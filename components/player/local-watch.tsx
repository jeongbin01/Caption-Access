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
        <p className="text-sm text-muted-foreground">내 기기의 영상은 보안을 위해 이 탭에서만 재생되고, 새로고침하면 다시 선택해야 해요.</p>
        <Button nativeButton={false} render={<Link href="/watch" />}>영상 다시 선택하기</Button>
      </div>
    )
  }
  return (
    <WatchView
      media={{ id: media.id, title: media.title, src: media.src, tracks: media.tracks }}
      meta={`내 기기의 파일 · ${media.sizeLabel}`}
      badge={{ label: "로컬 재생", description: "이 파일은 업로드되지 않았고 브라우저 안에서만 재생 중이에요. 재생 위치와 자막 설정은 이 기기에 저장돼요." }}
    />
  )
}
