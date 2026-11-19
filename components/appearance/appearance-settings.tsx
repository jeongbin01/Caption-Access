"use client"

import { useEffect } from "react"
import { Redo2, RotateCcw, Save, Undo2 } from "lucide-react"
import { toast } from "sonner"
import { Kbd } from "@/components/common/kbd"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { useThemeStore } from "@/lib/theme/hooks"
import { activeTheme, themeActions, themeStore } from "@/lib/theme/store"
import { ContrastPanel } from "./contrast-panel"
import { DisplayModeCard } from "./display-mode-card"
import { LivePreview } from "./live-preview"
import { ResetCard } from "./reset-card"
import { SeedEditor } from "./seed-editor"
import { ThemeLibrary } from "./theme-library"
import { TokenEditor } from "./token-editor"
import { useIsDirty } from "./use-appearance"

const isTextField = (target: EventTarget | null) =>
  target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName))

function save() {
  const editingBuiltIn = activeTheme(themeStore.getState()).builtIn
  const saved = themeActions.commitDraft()
  if (!saved) return
  toast.success(editingBuiltIn ? `기본 테마는 보호되어 ‘${saved.name}’(으)로 새로 저장했어요.` : `‘${saved.name}’ 테마를 저장했어요.`)
}

export function AppearanceSettings() {
  const hydrated = useThemeStore(s => s.hydrated)
  const hasDraft = useThemeStore(s => s.draft !== null)
  const canUndo = useThemeStore(s => s.past.length > 0)
  const canRedo = useThemeStore(s => s.future.length > 0)
  const dirty = useIsDirty()

  // Live editing: a draft is always open on this page; leaving discards unsaved edits.
  useEffect(() => {
    if (hydrated && !hasDraft) themeActions.beginDraft()
  }, [hydrated, hasDraft])
  useEffect(() => () => themeActions.discardDraft(), [])

  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener("beforeunload", warn)
    return () => window.removeEventListener("beforeunload", warn)
  }, [dirty])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const mod = event.metaKey || event.ctrlKey
      if (!mod) return
      const key = event.key.toLowerCase()
      if (key === "s") { event.preventDefault(); save(); return }
      if (isTextField(event.target)) return
      if (key === "z" && !event.shiftKey) { event.preventDefault(); themeActions.undo() }
      else if ((key === "z" && event.shiftKey) || key === "y") { event.preventDefault(); themeActions.redo() }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [])

  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-6 px-4 pb-28 sm:px-6 lg:px-8 lg:pb-12">
      <div className="-mx-4 flex flex-col gap-3 border-b border-border bg-background/90 px-4 py-4 backdrop-blur supports-[backdrop-filter]:bg-background/75 sm:-mx-6 sm:px-6 lg:sticky lg:top-14 lg:z-20 lg:-mx-8 lg:flex-row lg:items-center lg:justify-between lg:px-8">
        <div className="min-w-0">
          <p className="text-xs font-semibold tracking-[0.14em] text-link uppercase">Appearance</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">외관 설정</h1>
          <p className="mt-1 text-sm text-muted-foreground">원하는 색을 자유롭게 골라 나만의 Caption Access를 만드세요.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={dirty ? "secondary" : "outline"} role="status" aria-live="polite" className="h-7 px-2.5">
            {dirty ? "저장하지 않은 변경 사항" : "모든 변경 사항 저장됨"}
          </Badge>
          <Tooltip>
            <TooltipTrigger render={<Button variant="outline" size="icon-lg" aria-label="실행 취소" disabled={!canUndo} onClick={() => themeActions.undo()} />}>
              <Undo2 aria-hidden />
            </TooltipTrigger>
            <TooltipContent>실행 취소 <Kbd>Ctrl Z</Kbd></TooltipContent>
          </Tooltip>
          <Tooltip>
            <TooltipTrigger render={<Button variant="outline" size="icon-lg" aria-label="다시 실행" disabled={!canRedo} onClick={() => themeActions.redo()} />}>
              <Redo2 aria-hidden />
            </TooltipTrigger>
            <TooltipContent>다시 실행 <Kbd>Ctrl Shift Z</Kbd></TooltipContent>
          </Tooltip>
          <Button variant="outline" size="lg" disabled={!dirty} onClick={() => { themeActions.discardDraft(); toast("저장된 테마로 되돌렸어요.") }}>
            <RotateCcw aria-hidden /> 되돌리기
          </Button>
          <Button size="lg" disabled={!dirty} onClick={save}>
            <Save aria-hidden /> 저장
          </Button>
        </div>
      </div>

      {!hydrated ? (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_24rem]" aria-busy="true" aria-label="외관 설정을 불러오는 중">
          <Skeleton className="h-96 rounded-xl" />
          <Skeleton className="h-96 rounded-xl" />
        </div>
      ) : (
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem] xl:grid-cols-[minmax(0,1fr)_26rem]">
          <div className="@container flex min-w-0 flex-col gap-6">
            <div className="grid gap-6 @3xl:grid-cols-2">
              <ThemeLibrary />
              <DisplayModeCard />
            </div>
            <section aria-labelledby="color-editor-heading" className="flex flex-col gap-4">
              <div>
                <h2 id="color-editor-heading" className="text-lg font-semibold">색상 편집</h2>
                <p className="text-sm text-muted-foreground">대표 색상으로 자동 생성하거나, 고급 설정에서 항목별로 직접 지정하세요. 직접 지정한 값이 항상 우선이에요.</p>
              </div>
              <Tabs defaultValue="auto" className="gap-4">
                <TabsList className="w-full sm:w-fit">
                  <TabsTrigger value="auto" className="px-4">자동 생성</TabsTrigger>
                  <TabsTrigger value="advanced" className="px-4">고급 설정</TabsTrigger>
                </TabsList>
                <TabsContent value="auto"><SeedEditor /></TabsContent>
                <TabsContent value="advanced"><TokenEditor /></TabsContent>
              </Tabs>
            </section>
            <ContrastPanel />
            <ResetCard />
          </div>

          <aside className="min-w-0 lg:sticky lg:top-44" aria-label="실시간 미리보기">
            <LivePreview />
          </aside>
        </div>
      )}

      {/* Phones: compact save bar above the bottom navigation, only while there are unsaved changes. */}
      {dirty && (
        <div role="region" aria-label="변경 사항 저장" className="fixed inset-x-3 bottom-[calc(4rem+env(safe-area-inset-bottom))] z-40 flex items-center gap-2 rounded-2xl border border-border bg-popover/95 p-2 pl-4 shadow-lift backdrop-blur md:hidden">
          <span className="min-w-0 flex-1 truncate text-sm font-medium">변경 사항 있음</span>
          <Button variant="ghost" size="icon-lg" aria-label="실행 취소" disabled={!canUndo} onClick={() => themeActions.undo()}><Undo2 aria-hidden /></Button>
          <Button variant="outline" size="lg" onClick={() => themeActions.discardDraft()}>되돌리기</Button>
          <Button size="lg" onClick={save}><Save aria-hidden /> 저장</Button>
        </div>
      )}
    </div>
  )
}
