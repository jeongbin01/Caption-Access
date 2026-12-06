"use client"

import Link from "next/link"
import { useRef, useState } from "react"
import { ArrowLeft, CircleAlert, CircleCheck, Cloud, HardDrive, Download, EllipsisVertical, FileUp, Keyboard, Loader2, Pencil, Plus, Redo2, Sparkles, Undo2 } from "lucide-react"
import { toast } from "sonner"
import { Kbd } from "@/components/common/kbd"
import { Button } from "@/components/ui/button"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { cueToPlainText, formatClock, parseSubtitles, toSrt, toVtt } from "@/lib/captions/format"
import type { Cue, CueKind } from "@/lib/captions/types"
import { downloadText, safeFileName } from "@/lib/download"
import { MAX_SUBTITLE_BYTES, SUBTITLE_ACCEPT } from "@/lib/player/local-media"
import { selectCues, studioActions, studioStore, useStudio } from "@/lib/studio/store"
import { analyzeCues } from "@/lib/studio/quality"
import { insertCue } from "./add-cue"
import { AiRequestDialog } from "./ai-dialog"
import { KIND_META } from "./segment-list"
import { StudioShortcutsDialog } from "./studio-shortcuts"

const STATUS = {
  saved: { label: "자동 저장됨", icon: <CircleCheck className="size-3.5" aria-hidden /> },
  pending: { label: "저장 중…", icon: <Loader2 className="size-3.5 animate-spin" aria-hidden /> },
  error: { label: "저장 실패", icon: <CircleAlert className="size-3.5 text-destructive" aria-hidden /> },
  conflict: { label: "저장 보류 · 다른 곳에서 수정됨", icon: <CircleAlert className="size-3.5 text-destructive" aria-hidden /> },
}

export function exportCaptions(format: "srt" | "vtt" | "txt") {
  const { project, history } = studioStore.getState()
  const cues = history.present
  if (!project) return
  if (!cues.length) return void toast.error("내보낼 자막이 없어요.")
  const name = safeFileName(project.title)
  if (format === "srt") downloadText(`${name}.srt`, toSrt(cues), "application/x-subrip")
  if (format === "vtt") downloadText(`${name}.vtt`, toVtt(cues), "text/vtt")
  if (format === "txt") downloadText(`${name}.txt`, cues.map(c => `${formatClock(c.start)}  ${cueToPlainText(c)}`).join("\n"), "text/plain")
  const issueCount = analyzeCues(cues).size
  toast.success(`${format.toUpperCase()} 파일로 내보냈어요.`, { description: issueCount ? `검토가 필요한 자막 ${issueCount}개가 포함되어 있어요.` : "파일은 이 기기에 바로 저장돼요." })
}

export function StudioToolbar() {
  const title = useStudio(s => s.project?.title ?? "")
  const status = useStudio(s => s.status)
  const saveError = useStudio(s => s.saveError)
  const location = useStudio(s => s.location)
  const canUndo = useStudio(s => s.history.past.length > 0)
  const canRedo = useStudio(s => s.history.future.length > 0)
  const count = useStudio(s => selectCues(s).length)
  const [renaming, setRenaming] = useState(false)
  const [pendingImport, setPendingImport] = useState<{ name: string; cues: Cue[] } | null>(null)
  const [shortcutsOpen, setShortcutsOpen] = useState(false)
  const [aiOpen, setAiOpen] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  const importFile = async (file?: File) => {
    if (!file) return
    if (file.size > MAX_SUBTITLE_BYTES) return void toast.error("자막 파일이 너무 커요. 5MB 이하의 SRT 또는 VTT 파일을 선택해 주세요.")
    const lower = file.name.toLowerCase()
    const result = parseSubtitles(await file.text(), lower.endsWith(".vtt") ? "vtt" : lower.endsWith(".srt") ? "srt" : undefined)
    if (!result.cues.length) return void toast.error(result.warnings.at(-1) ?? "자막을 읽지 못했어요.")
    if (result.warnings.length) toast.warning(result.warnings[0])
    if (count === 0) applyImport(result.cues, "replace", file.name)
    else setPendingImport({ name: file.name, cues: result.cues })
  }

  const applyImport = (cues: Cue[], mode: "replace" | "append", name: string) => {
    const current = selectCues(studioStore.getState())
    studioActions.edit({ type: "replaceAll", cues: mode === "replace" ? cues : [...current, ...cues] })
    toast.success(`‘${name}’에서 자막 ${cues.length}개를 ${mode === "replace" ? "가져왔어요" : "추가했어요"}.`, { action: { label: "실행 취소", onClick: () => studioActions.undo() } })
    setPendingImport(null)
  }

  const iconButton = (label: string, shortcut: string | null, onClick: () => void, icon: React.ReactNode, disabled = false) => (
    <Tooltip>
      <TooltipTrigger render={<Button variant="ghost" size="icon-lg" aria-label={label} aria-keyshortcuts={shortcut ?? undefined} disabled={disabled} onClick={onClick} />}>{icon}</TooltipTrigger>
      <TooltipContent>{label}{shortcut && <Kbd>{shortcut}</Kbd>}</TooltipContent>
    </Tooltip>
  )

  return (
    <div className="flex flex-wrap items-center gap-1 rounded-xl border border-border bg-card px-2 py-1.5">
      <Button variant="ghost" size="icon-lg" aria-label="프로젝트 목록으로" nativeButton={false} render={<Link href="/studio" />}><ArrowLeft aria-hidden /></Button>

      {renaming ? (
        <form
          className="flex min-w-0 flex-1 items-center gap-1"
          onSubmit={event => {
            event.preventDefault()
            const value = new FormData(event.currentTarget).get("title") as string
            if (!studioActions.rename(value)) return void toast.error("프로젝트 이름을 입력해 주세요.")
            setRenaming(false)
          }}
        >
          <Input name="title" defaultValue={title} maxLength={60} aria-label="프로젝트 이름" autoFocus className="h-9 min-w-0 flex-1" onKeyDown={event => event.key === "Escape" && setRenaming(false)} />
          <Button type="submit" size="sm">저장</Button>
        </form>
      ) : (
        <button type="button" onClick={() => setRenaming(true)} className="group flex min-w-0 items-center gap-1.5 rounded-md px-1.5 py-1 hover:bg-accent" aria-label={`프로젝트 이름 ${title}, 이름 바꾸기`}>
          <h1 className="truncate text-sm font-semibold sm:text-base">{title}</h1>
          <Pencil className="size-3.5 shrink-0 text-muted-foreground opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100" aria-hidden />
        </button>
      )}

      <span role="status" aria-live="polite" className="hidden items-center gap-1 px-1.5 text-xs text-muted-foreground sm:inline-flex">
        {location === "cloud" ? <Cloud className="size-3.5" aria-label="계정에 저장" /> : location === "local" ? <HardDrive className="size-3.5" aria-label="이 브라우저에 저장" /> : null}
        {STATUS[status].icon} {STATUS[status].label}{status === "error" && saveError ? ` · ${saveError.message}` : ""}
      </span>
      <span className="flex-1" />

      {iconButton("실행 취소", "Ctrl+Z", () => studioActions.undo(), <Undo2 aria-hidden />, !canUndo)}
      {iconButton("다시 실행", "Ctrl+Shift+Z", () => studioActions.redo(), <Redo2 aria-hidden />, !canRedo)}

      <DropdownMenu>
        <DropdownMenuTrigger render={<Button variant="outline" size="lg" className="hidden md:inline-flex" />}><Plus aria-hidden /> 추가</DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="min-w-48">
          <DropdownMenuGroup>
            <DropdownMenuLabel>재생 위치에 추가</DropdownMenuLabel>
            {(Object.keys(KIND_META) as CueKind[]).map((kind, i) => {
              const Icon = KIND_META[kind].icon
              return <DropdownMenuItem key={kind} onClick={() => insertCue(kind)}><Icon aria-hidden /> {KIND_META[kind].label}<span className="ml-auto pl-3 text-xs text-muted-foreground">Alt+{i + 1}</span></DropdownMenuItem>
            })}
          </DropdownMenuGroup>
        </DropdownMenuContent>
      </DropdownMenu>

      <AiRequestDialog trigger={<Button size="lg" className="hidden sm:inline-flex"><Sparkles aria-hidden /> AI 생성</Button>} />

      <DropdownMenu>
        <DropdownMenuTrigger render={<Button variant="ghost" size="icon-lg" aria-label="가져오기, 내보내기와 더 보기" />}><EllipsisVertical aria-hidden /></DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="min-w-56">
          <DropdownMenuGroup className="md:hidden">
            <DropdownMenuLabel>재생 위치에 추가</DropdownMenuLabel>
            {(Object.keys(KIND_META) as CueKind[]).map(kind => {
              const Icon = KIND_META[kind].icon
              return <DropdownMenuItem key={kind} onClick={() => insertCue(kind)}><Icon aria-hidden /> {KIND_META[kind].label} 추가</DropdownMenuItem>
            })}
            <DropdownMenuSeparator />
          </DropdownMenuGroup>
          <DropdownMenuItem className="sm:hidden" onClick={() => setAiOpen(true)}><Sparkles aria-hidden /> AI 자막 생성</DropdownMenuItem>
          <DropdownMenuItem onClick={() => fileRef.current?.click()}><FileUp aria-hidden /> SRT·VTT 가져오기</DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuGroup>
            <DropdownMenuLabel>내보내기</DropdownMenuLabel>
            <DropdownMenuItem onClick={() => exportCaptions("srt")}><Download aria-hidden /> SRT (.srt)</DropdownMenuItem>
            <DropdownMenuItem onClick={() => exportCaptions("vtt")}><Download aria-hidden /> WebVTT (.vtt)</DropdownMenuItem>
            <DropdownMenuItem onClick={() => exportCaptions("txt")}><Download aria-hidden /> 텍스트 대본 (.txt)</DropdownMenuItem>
          </DropdownMenuGroup>
          <DropdownMenuSeparator />
          <DropdownMenuItem onClick={() => setShortcutsOpen(true)}><Keyboard aria-hidden /> 단축키 <span className="ml-auto text-xs text-muted-foreground">?</span></DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <input ref={fileRef} type="file" accept={SUBTITLE_ACCEPT} className="sr-only" tabIndex={-1} aria-hidden onChange={event => { void importFile(event.target.files?.[0]); event.target.value = "" }} />

      <Dialog open={pendingImport !== null} onOpenChange={open => !open && setPendingImport(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>자막을 어떻게 가져올까요?</DialogTitle>
            <DialogDescription>‘{pendingImport?.name}’에서 자막 {pendingImport?.cues.length}개를 읽었어요. 지금 프로젝트에는 자막 {count}개가 있어요. 가져온 뒤에도 실행 취소할 수 있어요.</DialogDescription>
          </DialogHeader>
          <DialogFooter className="sm:justify-between">
            <DialogClose render={<Button variant="ghost" />}>취소</DialogClose>
            <div className="flex flex-col-reverse gap-2 sm:flex-row">
              <Button variant="outline" onClick={() => pendingImport && applyImport(pendingImport.cues, "append", pendingImport.name)}>기존 자막에 추가</Button>
              <Button onClick={() => pendingImport && applyImport(pendingImport.cues, "replace", pendingImport.name)}>기존 자막 바꾸기</Button>
            </div>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <StudioShortcutsDialog open={shortcutsOpen} onOpenChange={setShortcutsOpen} />
      <AiRequestDialog open={aiOpen} onOpenChange={setAiOpen} />
    </div>
  )
}
