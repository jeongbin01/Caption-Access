"use client"

import { Bell, Captions, Film, Home, Play, Search, Settings2 } from "lucide-react"

/**
 * Static mock of the product UI rendered with the live theme tokens.
 * It is inert (not focusable) and described as a single image to assistive tech.
 */
export function LivePreview() {
  const segments = [
    { left: 4, width: 14 }, { left: 21, width: 9 }, { left: 33, width: 18 }, { left: 54, width: 7 }, { left: 64, width: 15 }, { left: 82, width: 12 },
  ]
  return (
    <figure className="flex flex-col gap-2">
      <figcaption className="flex items-center justify-between text-sm">
        <span className="font-medium">실시간 페이지 미리보기</span>
        <span className="text-xs text-muted-foreground">편집 즉시 반영돼요</span>
      </figcaption>
      <div
        inert
        role="img"
        aria-label="현재 색상이 적용된 Caption Access 화면 예시: 사이드바, 헤더, 카드, 버튼, 입력창, 링크, 타임라인과 재생 진행률"
        className="overflow-hidden rounded-2xl border border-border bg-background shadow-lift"
      >
        <div className="flex h-9 items-center gap-2 border-b border-border bg-header px-3">
          <span className="size-2.5 rounded-full bg-muted-foreground/40" />
          <span className="size-2.5 rounded-full bg-muted-foreground/40" />
          <span className="size-2.5 rounded-full bg-muted-foreground/40" />
          <span className="ml-2 flex h-5 flex-1 items-center gap-1.5 rounded-md border border-input bg-input-background px-2 text-[10px] text-muted-foreground">
            <Search className="size-3" /> 영상 검색
          </span>
          <Bell className="size-3.5 text-muted-foreground" />
        </div>
        <div className="flex min-h-72">
          <div className="hidden w-28 shrink-0 flex-col gap-1 border-r border-sidebar-border bg-sidebar p-2 text-[11px] text-sidebar-foreground sm:flex">
            <span className="mb-1 flex items-center gap-1.5 px-1.5 py-1 font-semibold"><Captions className="size-3.5 text-link" /> Caption</span>
            <span className="flex items-center gap-1.5 rounded-md bg-sidebar-accent px-1.5 py-1 text-sidebar-accent-foreground"><Home className="size-3" /> 대시보드</span>
            <span className="flex items-center gap-1.5 px-1.5 py-1 text-muted-foreground"><Film className="size-3" /> 라이브러리</span>
            <span className="flex items-center gap-1.5 px-1.5 py-1 text-muted-foreground"><Settings2 className="size-3" /> 설정</span>
          </div>
          <div className="flex min-w-0 flex-1 flex-col gap-3 p-3">
            <div className="rounded-xl border border-border bg-card p-3 text-card-foreground">
              <p className="text-xs font-semibold">파도 끝의 우리 · 자막 검토</p>
              <p className="mt-1 text-[11px] text-muted-foreground">화자 3명 · 효과음 12개 · 마지막 수정 2분 전</p>
              <p className="mt-1 text-[11px]"><span className="text-link underline underline-offset-2">자막 스타일 보기</span></p>
              <div className="mt-3 flex flex-wrap gap-1.5">
                <span className="rounded-md bg-primary px-2.5 py-1 text-[11px] font-medium text-primary-foreground">자막 저장</span>
                <span className="rounded-md bg-primary-hover px-2.5 py-1 text-[11px] font-medium text-primary-foreground">호버</span>
                <span className="rounded-md bg-secondary px-2.5 py-1 text-[11px] font-medium text-secondary-foreground">미리보기</span>
                <span className="rounded-md bg-accent px-2.5 py-1 text-[11px] font-medium text-accent-foreground">선택됨</span>
              </div>
              <div className="mt-3 flex items-center gap-2">
                <span className="flex h-6 flex-1 items-center rounded-md border border-input bg-input-background px-2 text-[11px]">[문이 닫히는 소리]</span>
                <span className="flex h-6 items-center rounded-md px-2 text-[11px] outline-2 outline-offset-1 outline-ring">포커스</span>
              </div>
            </div>
            <div className="relative aspect-video overflow-hidden rounded-xl border border-border bg-[linear-gradient(135deg,#1b1f2a,#3a3f55_45%,#12141b)]">
              <span className="absolute inset-0 flex items-center justify-center">
                <span className="flex size-8 items-center justify-center rounded-full bg-primary text-primary-foreground"><Play className="size-3.5 fill-current" /></span>
              </span>
              {/* Caption sample uses fixed caption styling: captions are themed separately. */}
              <span className="absolute inset-x-0 bottom-3 mx-auto w-fit rounded bg-black/75 px-2 py-0.5 text-center text-[11px] font-semibold text-white">
                [지훈] 오늘 무슨 일이 있었어?
              </span>
            </div>
            <div className="flex flex-col gap-1.5">
              <div className="relative h-4 rounded bg-surface">
                {segments.map(segment => (
                  <span key={segment.left} className="absolute inset-y-0.5 rounded-sm bg-timeline" style={{ left: `${segment.left}%`, width: `${segment.width}%` }} />
                ))}
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-timeline">
                <span className="block h-full w-2/5 rounded-full bg-progress" />
              </div>
            </div>
          </div>
        </div>
      </div>
      <p className="text-xs text-muted-foreground">영상 위 자막 색상은 사이트 테마와 별개로 ‘자막 설정’에서 바꿀 수 있어요.</p>
    </figure>
  )
}
