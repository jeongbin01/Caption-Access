import type { Metadata } from "next"
import { CaptionSettings } from "@/components/captions/caption-settings"

export const metadata: Metadata = {
  title: "자막 설정",
  description: "자막 글꼴, 크기, 색상, 배경, 외곽선, 위치, 화자·효과음·음악 색상을 직접 디자인하고 실시간으로 미리 보세요.",
}

export default function CaptionSettingsPage() {
  return <CaptionSettings />
}
