import type { Metadata } from "next"
import { WatchIndex } from "@/components/player/watch-index"

export const metadata: Metadata = {
  title: "영상 보기",
  description: "내 기기의 영상이나 샘플 영상을 나만의 자막 스타일로 감상하세요.",
}

export default function WatchPage() {
  return <WatchIndex />
}
