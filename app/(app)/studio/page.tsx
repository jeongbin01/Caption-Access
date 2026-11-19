import type { Metadata } from "next"
import { StudioIndex } from "@/components/studio/studio-index"

export const metadata: Metadata = {
  title: "AI Caption Studio",
  description: "대사, 화자, 효과음, 음악을 담은 CC 자막을 편집하고 SRT·VTT로 내보내세요.",
}

export default function StudioPage() {
  return <StudioIndex />
}
