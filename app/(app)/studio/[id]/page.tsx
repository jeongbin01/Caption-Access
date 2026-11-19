import type { Metadata } from "next"
import { StudioEditor } from "@/components/studio/studio-editor"

export const metadata: Metadata = { title: "자막 편집" }

export default async function StudioProjectPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  return <StudioEditor id={id} />
}
