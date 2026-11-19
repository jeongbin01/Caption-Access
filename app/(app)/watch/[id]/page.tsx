import type { Metadata } from "next"
import { notFound } from "next/navigation"
import { LocalWatch } from "@/components/player/local-watch"
import { WatchView } from "@/components/player/watch-view"
import { DEMO_MEDIA, findDemoMedia } from "@/lib/demo/media"

type Params = { params: Promise<{ id: string }> }

export function generateStaticParams() {
  return [...DEMO_MEDIA.map(media => ({ id: media.id })), { id: "local" }]
}

export async function generateMetadata({ params }: Params): Promise<Metadata> {
  const { id } = await params
  if (id === "local") return { title: "내 영상 재생" }
  const media = findDemoMedia(id)
  return { title: media ? `${media.title} 보기` : "영상을 찾을 수 없어요" }
}

export default async function WatchMediaPage({ params }: Params) {
  const { id } = await params
  if (id === "local") return <LocalWatch />
  const media = findDemoMedia(id)
  if (!media) notFound()
  return (
    <WatchView
      media={{ id: media.id, title: media.title, poster: media.image, demoDuration: media.demoDuration, tracks: media.tracks }}
      meta={`${media.category} · ${media.year} · 원본 ${media.runtimeLabel}`}
      badge={{ label: "DEMO", description: "샘플 데이터예요. 실제 영상 대신 장면 이미지 위에서 약 2분 분량의 자막 타이밍을 재생해요." }}
    />
  )
}
