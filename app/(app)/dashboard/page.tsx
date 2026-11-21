import type { Metadata } from "next"
import { DashboardView } from "@/components/dashboard/dashboard-view"

export const metadata: Metadata = {
  title: "대시보드",
  description: "보던 영상과 자막 작업을 이어서 하세요.",
}

export default function Page() {
  return <DashboardView />
}
