"use client"

import Link from "next/link"
import { CircleAlert, CircleCheck, Loader2, PlayCircle, RotateCcw } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Skeleton } from "@/components/ui/skeleton"
import { captionActions, useCaptionStore, type SaveStatus } from "@/lib/captions/store"
import { CaptionPreview } from "./caption-preview"
import { ReadabilityPanel } from "./readability-panel"
import { BackgroundControls, ColorControls, LayoutControls, SpeakerControls, TextControls } from "./style-controls"
import { StyleLibrary } from "./style-library"

const STATUS: Record<SaveStatus, { label: string; icon: React.ReactNode }> = {
  idle: { label: "기본 설정 사용 중", icon: <CircleCheck className="size-3.5" aria-hidden /> },
  pending: { label: "저장 중…", icon: <Loader2 className="size-3.5 animate-spin" aria-hidden /> },
  saved: { label: "자동 저장됨", icon: <CircleCheck className="size-3.5" aria-hidden /> },
  error: { label: "저장 실패 · 이 브라우저에 저장할 수 없어요", icon: <CircleAlert className="size-3.5 text-destructive" aria-hidden /> },
}

export function CaptionSettings() {
  const hydrated = useCaptionStore(s => s.hydrated)
  const status = useCaptionStore(s => s.status)

  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-6 px-4 pb-28 sm:px-6 lg:px-8 lg:pb-12">
      <div className="flex flex-col gap-3 pt-4 lg:flex-row lg:items-end lg:justify-between">
        <div className="min-w-0">
          <p className="text-xs font-semibold tracking-[0.14em] text-link uppercase">Captions</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">자막 설정</h1>
          <p className="mt-1 text-sm text-muted-foreground">가장 편안하게 읽히는 자막을 직접 디자인하세요. 사이트 색상 테마와는 따로 저장돼요.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span role="status" aria-live="polite" className="inline-flex h-8 items-center gap-1.5 rounded-full border border-border px-3 text-xs font-medium">
            {STATUS[status].icon} {STATUS[status].label}
          </span>
          <Button variant="outline" size="lg" nativeButton={false} render={<Link href="/watch" />}><PlayCircle aria-hidden /> 영상에서 확인</Button>
          <Dialog>
            <DialogTrigger render={<Button variant="outline" size="lg" />}><RotateCcw aria-hidden /> 기본값으로 재설정</DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>자막 스타일을 기본값으로 되돌릴까요?</DialogTitle>
                <DialogDescription>현재 자막 모양만 기본값으로 바뀌어요. 저장해 둔 스타일은 그대로 남아요.</DialogDescription>
              </DialogHeader>
              <DialogFooter>
                <DialogClose render={<Button variant="outline" />}>취소</DialogClose>
                <DialogClose render={<Button onClick={() => { captionActions.resetToDefault(); toast.success("자막 스타일을 기본값으로 되돌렸어요.") }} />}>재설정</DialogClose>
              </DialogFooter>
            </DialogContent>
          </Dialog>
        </div>
      </div>

      {!hydrated ? (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_26rem]" aria-busy="true" aria-label="자막 설정을 불러오는 중">
          <Skeleton className="h-96 rounded-xl" />
          <Skeleton className="aspect-video rounded-xl" />
        </div>
      ) : (
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_24rem] xl:grid-cols-[minmax(0,1fr)_30rem]">
          {/* Phones/tablets: the preview stays pinned while scrolling through controls. */}
          <div className="sticky top-14 z-20 -mx-4 bg-background/95 px-4 py-2 backdrop-blur sm:-mx-6 sm:px-6 lg:hidden">
            <CaptionPreview compact />
          </div>

          <div className="@container flex min-w-0 flex-col gap-6">
            <StyleLibrary />
            <TextControls />
            <ColorControls />
            <BackgroundControls />
            <LayoutControls />
            <SpeakerControls />
            <ReadabilityPanel />
          </div>

          <aside aria-label="자막 실시간 미리보기" className="hidden min-w-0 flex-col gap-2 lg:sticky lg:top-20 lg:flex">
            <div className="flex items-center justify-between text-sm">
              <span className="font-medium">실시간 미리보기</span>
              <span className="text-xs text-muted-foreground">바꾸는 즉시 반영돼요</span>
            </div>
            <CaptionPreview />
          </aside>
        </div>
      )}
    </div>
  )
}
