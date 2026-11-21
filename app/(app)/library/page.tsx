import type { Metadata } from "next"
import { LibraryView } from "@/components/library/library-view"

export const metadata: Metadata = {
  title: "라이브러리",
  description: "샘플 영상과 내 자막 프로젝트를 한곳에서 관리하세요.",
}

export default function Page() {
  return <LibraryView />
}
