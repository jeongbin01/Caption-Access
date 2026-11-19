import type { Metadata } from "next"
import { AppearanceSettings } from "@/components/appearance/appearance-settings"

export const metadata: Metadata = {
  title: "외관 설정",
  description: "대표 색상으로 팔레트를 자동 생성하거나 모든 UI 색상을 직접 지정하고, 접근성 대비를 실시간으로 확인하세요.",
}

export default function AppearancePage() {
  return <AppearanceSettings />
}
