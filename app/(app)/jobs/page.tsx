import type { Metadata } from "next"
import { JobsView } from "@/components/jobs/jobs-view"

export const metadata: Metadata = {
  title: "AI 작업 상태",
  description: "AI 자막 요청의 진행 상황을 확인하세요.",
}

export default function Page() {
  return <JobsView />
}
