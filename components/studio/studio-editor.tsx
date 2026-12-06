"use client"

import Link from "next/link"
import { useEffect, useState, useSyncExternalStore } from "react"
import { FileQuestion } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { useMediaQuery } from "@/hooks/use-media-query"
import { player, playheadStore, selectCues, studioActions, studioStore, useStudio } from "@/lib/studio/store"
import { insertCue } from "./add-cue"
import { AiReviewPanel } from "./ai-review-panel"
import { CueInspector } from "./cue-inspector"
import { SegmentList } from "./segment-list"
import { StudioShortcutsDialog } from "./studio-shortcuts"
import { StudioStylePanel } from "./studio-style-panel"
import { StudioToolbar } from "./studio-toolbar"
import { StudioVideo } from "./studio-video"
import { Timeline } from "./timeline"

const noopSubscribe = () => () => {}
const isTyping = (el: EventTarget | null) => el instanceof HTMLElement && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName))
const report = (error: string | null) => error && toast.error(error)

function useStudioShortcuts(openHelp: () => void) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (document.querySelector("[role=dialog][data-open]")) return
      const mod = event.ctrlKey || event.metaKey
      const typing = isTyping(event.target)
      if (mod && event.code === "KeyZ") { event.preventDefault(); if (event.shiftKey) studioActions.redo(); else studioActions.undo(); return }
      if (mod && event.code === "KeyY") { event.preventDefault(); studioActions.redo(); return }
      if (mod && event.code === "KeyS") { event.preventDefault(); void studioActions.saveNow().then(ok => ok ? toast.success("저장했어요.") : toast.error("저장하지 못했어요. 저장 공간을 확인해 주세요.")); return }

      const { selectedId } = studioStore.getState()
      const cue = selectCues(studioStore.getState()).find(c => c.id === selectedId)
      const time = playheadStore.getState().time
      if (event.altKey && !mod) {
        const run = (fn: () => void) => { event.preventDefault(); fn() }
        switch (event.code) {
          case "ArrowUp": return run(() => { const c = studioActions.selectRelative(-1); if (c) player.seek(c.start) })
          case "ArrowDown": return run(() => { const c = studioActions.selectRelative(1); if (c) player.seek(c.start) })
          case "ArrowLeft": return run(() => cue && report(studioActions.edit({ type: "shift", ids: [cue.id], delta: event.shiftKey ? -1 : -0.1 }, `nudge:${cue.id}`)))
          case "ArrowRight": return run(() => cue && report(studioActions.edit({ type: "shift", ids: [cue.id], delta: event.shiftKey ? 1 : 0.1 }, `nudge:${cue.id}`)))
          case "BracketLeft": return run(() => cue && report(time < cue.end ? studioActions.edit({ type: "update", id: cue.id, patch: { start: time } }) : "재생 위치가 자막 끝보다 뒤에 있어요."))
          case "BracketRight": return run(() => cue && report(time > cue.start ? studioActions.edit({ type: "update", id: cue.id, patch: { end: time } }) : "재생 위치가 자막 시작보다 앞에 있어요."))
          case "KeyS": return run(() => cue && report(studioActions.edit({ type: "split", id: cue.id, at: time })))
          case "KeyM": return run(() => cue && report(studioActions.edit({ type: "merge", id: cue.id })))
          case "Digit1": return run(() => insertCue("dialogue"))
          case "Digit2": return run(() => insertCue("effect"))
          case "Digit3": return run(() => insertCue("music"))
        }
        return
      }
      if (typing || mod) return
      if (event.code === "Space" && !(event.target instanceof HTMLButtonElement) && (event.target as HTMLElement).getAttribute?.("role") !== "option") { event.preventDefault(); player.toggle() }
      if (event.key === "?") { event.preventDefault(); openHelp() }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [openHelp])
}

export function StudioEditor({ id }: { id: string }) {
  const mounted = useSyncExternalStore(noopSubscribe, () => true, () => false)
  const loadState = useStudio(s => s.loadState)
  const [helpOpen, setHelpOpen] = useState(false)
  const [tab, setTab] = useState("list")
  const wide = useMediaQuery("(min-width: 1280px)")
  const medium = useMediaQuery("(min-width: 768px)")

  useEffect(() => {
    void studioActions.load(id)
    return () => studioActions.unload()
  }, [id])
  useStudioShortcuts(() => setHelpOpen(true))

  if (!mounted || loadState === "idle") {
    return (
      <div className="flex flex-col gap-2 p-2" aria-busy="true" aria-label="스튜디오를 불러오는 중">
        <Skeleton className="h-12 rounded-xl" />
        <Skeleton className="h-[60dvh] rounded-xl" />
      </div>
    )
  }

  if (loadState !== "ready") {
    return (
      <div className="mx-auto flex max-w-md flex-col items-center gap-3 px-4 py-20 text-center">
        <FileQuestion className="size-10 text-muted-foreground" aria-hidden />
        <h1 className="text-xl font-semibold">{loadState === "corrupt" ? "프로젝트 데이터를 읽을 수 없어요" : "프로젝트를 찾을 수 없어요"}</h1>
        <p className="text-sm text-muted-foreground">{loadState === "corrupt" ? "저장된 데이터가 손상되었어요. 원본은 브라우저에 백업해 두었어요." : "이 브라우저에 저장된 프로젝트만 열 수 있어요. 다른 기기나 브라우저에서 만든 프로젝트는 계정 동기화가 연결된 뒤 불러올 수 있어요."}</p>
        <Button nativeButton={false} render={<Link href="/studio" />}>프로젝트 목록으로</Button>
      </div>
    )
  }

  const sidePanel = (includeList: boolean) => (
    <Tabs value={includeList ? tab : tab === "list" ? "edit" : tab} onValueChange={value => setTab(String(value))} className="flex min-h-0 flex-col gap-2">
      <TabsList className="w-full">
        {includeList && <TabsTrigger value="list">자막 목록</TabsTrigger>}
        <TabsTrigger value="edit">속성</TabsTrigger>
        <TabsTrigger value="style">스타일</TabsTrigger>
        <TabsTrigger value="ai">AI 자막</TabsTrigger>
      </TabsList>
      {includeList && <TabsContent value="list" className="min-h-0 flex-1"><SegmentList className="h-full" onPick={() => !wide && !medium && setTab("edit")} /></TabsContent>}
      <TabsContent value="edit" className="min-h-0 flex-1"><CueInspector className="h-full" /></TabsContent>
      <TabsContent value="style" className="min-h-0 flex-1"><StudioStylePanel className="h-full" /></TabsContent>
      <TabsContent value="ai" className="min-h-0 flex-1"><AiReviewPanel className="h-full" /></TabsContent>
    </Tabs>
  )

  return (
    <>
      {wide ? (
        <div className="grid h-[calc(100dvh-4rem)] grid-cols-[minmax(0,1fr)] grid-rows-[auto_minmax(0,1fr)_12rem] gap-2 px-2 pb-2">
          <StudioToolbar />
          <div className="grid min-h-0 grid-cols-[19rem_minmax(0,1fr)_22rem] gap-2">
            <SegmentList className="min-h-0" />
            <div className="flex min-h-0 flex-col justify-center overflow-hidden"><StudioVideo className="mx-auto w-full max-w-[min(100%,calc((100dvh-24rem)*16/9))]" /></div>
            {sidePanel(false)}
          </div>
          <Timeline />
        </div>
      ) : medium ? (
        <div className="grid h-[calc(100dvh-4rem)] grid-cols-[minmax(0,1fr)] grid-rows-[auto_minmax(0,1fr)_11rem] gap-2 px-2 pb-2">
          <StudioToolbar />
          <div className="grid min-h-0 grid-cols-[minmax(0,1fr)_20rem] gap-2">
            <div className="flex min-h-0 min-w-0 flex-col justify-center"><StudioVideo /></div>
            {sidePanel(true)}
          </div>
          <Timeline />
        </div>
      ) : (
        <div className="flex flex-col gap-2 px-2 pb-28">
          <StudioToolbar />
          <div className="sticky top-14 z-20 -mx-2 flex flex-col gap-1.5 bg-background/95 px-2 pt-1 pb-2 backdrop-blur">
            <StudioVideo />
            <Timeline simple />
          </div>
          <div className="h-[70dvh]">{sidePanel(true)}</div>
        </div>
      )}
      <StudioShortcutsDialog open={helpOpen} onOpenChange={setHelpOpen} />
    </>
  )
}
