"use client"

import { useId, useMemo, useRef, useState } from "react"
import { useForm } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import { Copy, Download, EllipsisVertical, FileUp, Lock, Pencil, Plus, Trash2 } from "lucide-react"
import { toast } from "sonner"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { downloadText, safeFileName } from "@/lib/download"
import { serializeThemes, type ThemeDefinition } from "@/lib/theme/schema"
import { useThemeStore } from "@/lib/theme/hooks"
import { computeTokens, resolveMode, themeActions } from "@/lib/theme/store"
import type { DisplayMode } from "@/lib/theme/tokens"
import { useIsDirty } from "./use-appearance"

type PendingAction = { kind: "switch"; id: string } | { kind: "rename"; theme: ThemeDefinition } | { kind: "delete"; theme: ThemeDefinition } | null

export function ThemeLibrary() {
  const themes = useThemeStore(s => s.themes)
  const activeId = useThemeStore(s => s.settings.activeThemeId)
  const mode = useThemeStore(resolveMode)
  const dirty = useIsDirty()
  const [pending, setPending] = useState<PendingAction>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const groupName = useId()

  const select = (id: string) => {
    if (id === activeId) return
    if (dirty) setPending({ kind: "switch", id })
    else themeActions.selectTheme(id)
  }

  const create = () => {
    if (dirty) themeActions.discardDraft()
    const theme = themeActions.createTheme()
    toast.success(`‘${theme.name}’ 테마를 만들었어요.`, { description: "대표 색상부터 골라 보세요." })
  }

  const exportThemes = (list: ThemeDefinition[], filename: string) => {
    downloadText(filename, serializeThemes(list))
    toast.success(list.length === 1 ? `‘${list[0].name}’ 테마를 내보냈어요.` : `테마 ${list.length}개를 내보냈어요.`)
  }

  const importFile = async (file: File | undefined) => {
    if (!file) return
    if (file.size > 512 * 1024) {
      toast.error("파일이 너무 커요. 512KB 이하의 테마 JSON 파일을 선택해 주세요.")
      return
    }
    const result = themeActions.importThemes(await file.text())
    if (!result.ok) toast.error(result.error)
    else toast.success(`테마 ${result.themes.length}개를 가져왔어요.`, { description: result.skipped ? `형식이 맞지 않는 ${result.skipped}개는 건너뛰었어요.` : undefined })
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>저장한 테마</CardTitle>
        <CardDescription>테마는 개수 제한 없이 만들 수 있어요. 선택한 테마가 사이트 전체에 적용돼요.</CardDescription>
        <CardAction className="flex gap-1.5">
          <Button size="sm" onClick={create}><Plus aria-hidden /> 새 테마</Button>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <fieldset className="min-w-0">
          <legend className="sr-only">적용할 테마 선택</legend>
          <ul className="flex flex-col gap-2">
            {themes.map(theme => (
              <ThemeItem
                key={theme.id}
                theme={theme}
                mode={mode}
                name={groupName}
                checked={theme.id === activeId}
                onSelect={() => select(theme.id)}
                onDuplicate={() => {
                  if (dirty) themeActions.discardDraft()
                  const copy = themeActions.duplicateTheme(theme.id)
                  if (copy) toast.success(`‘${copy.name}’을 만들었어요.`)
                }}
                onRename={() => setPending({ kind: "rename", theme })}
                onDelete={() => setPending({ kind: "delete", theme })}
                onExport={() => exportThemes([theme], `caption-access-theme-${safeFileName(theme.name)}.json`)}
              />
            ))}
          </ul>
        </fieldset>

        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={() => fileRef.current?.click()}><FileUp aria-hidden /> JSON 가져오기</Button>
          <Button variant="outline" size="sm" disabled={themes.length < 2} onClick={() => exportThemes(themes.filter(t => !t.builtIn), "caption-access-themes.json")}>
            <Download aria-hidden /> 모든 사용자 테마 내보내기
          </Button>
          <input
            ref={fileRef}
            type="file"
            accept="application/json,.json"
            className="sr-only"
            tabIndex={-1}
            aria-hidden
            onChange={event => { void importFile(event.target.files?.[0]); event.target.value = "" }}
          />
        </div>
      </CardContent>

      <Dialog open={pending?.kind === "switch"} onOpenChange={open => !open && setPending(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>저장하지 않은 변경 사항이 있어요</DialogTitle>
            <DialogDescription>다른 테마로 바꾸면 지금 편집 중인 색상 변경이 사라져요.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>계속 편집</DialogClose>
            <Button
              onClick={() => {
                if (pending?.kind === "switch") {
                  themeActions.discardDraft()
                  themeActions.selectTheme(pending.id)
                }
                setPending(null)
              }}
            >
              변경 사항 버리고 전환
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <RenameDialog theme={pending?.kind === "rename" ? pending.theme : null} onClose={() => setPending(null)} />

      <Dialog open={pending?.kind === "delete"} onOpenChange={open => !open && setPending(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>‘{pending?.kind === "delete" ? pending.theme.name : ""}’ 테마를 삭제할까요?</DialogTitle>
            <DialogDescription>삭제한 테마는 되돌릴 수 없어요. 필요하면 먼저 JSON으로 내보내 두세요. 사용 중이었다면 기본 테마로 바뀌어요.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>취소</DialogClose>
            <Button
              variant="destructive"
              onClick={() => {
                if (pending?.kind === "delete" && themeActions.deleteTheme(pending.theme.id)) toast.success(`‘${pending.theme.name}’ 테마를 삭제했어요.`)
                setPending(null)
              }}
            >
              <Trash2 aria-hidden /> 삭제
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  )
}

function ThemeItem({
  theme,
  mode,
  name,
  checked,
  onSelect,
  onDuplicate,
  onRename,
  onDelete,
  onExport,
}: {
  theme: ThemeDefinition
  mode: DisplayMode
  name: string
  checked: boolean
  onSelect: () => void
  onDuplicate: () => void
  onRename: () => void
  onDelete: () => void
  onExport: () => void
}) {
  const inputId = `${name}-${theme.id}`
  const swatches = useMemo(() => {
    const { tokens } = computeTokens(theme, mode)
    return [tokens.background, tokens.card, tokens.primary, tokens.accent, tokens.link, tokens.foreground]
  }, [theme, mode])

  return (
    <li className="flex items-center gap-2 rounded-xl border border-border bg-surface p-2 pr-1.5 transition-colors has-checked:border-ring has-checked:bg-card">
      <label htmlFor={inputId} className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 rounded-lg p-1 has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ring">
        <input id={inputId} type="radio" name={name} checked={checked} onChange={onSelect} className="size-4 shrink-0 accent-(--primary)" />
        <span className="flex shrink-0 overflow-hidden rounded-md border border-border" aria-hidden>
          {swatches.map((color, index) => <span key={index} className="h-7 w-3.5" style={{ backgroundColor: color }} />)}
        </span>
        <span className="min-w-0">
          <span className="flex items-center gap-1.5">
            <span className="truncate text-sm font-medium">{theme.name}</span>
            {theme.builtIn && <Lock className="size-3 text-muted-foreground" aria-label="기본 테마, 수정 시 새 테마로 저장" />}
          </span>
          <span className="block font-mono text-[11px] text-muted-foreground uppercase">{theme.seed}{theme.autoContrast ? " · 자동 보정" : ""}</span>
        </span>
        {checked && <Badge className="ml-auto shrink-0">사용 중</Badge>}
      </label>
      <DropdownMenu>
        <DropdownMenuTrigger render={<Button variant="ghost" size="icon-sm" aria-label={`${theme.name} 테마 옵션`} />}>
          <EllipsisVertical aria-hidden />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="min-w-44">
          <DropdownMenuItem onClick={onDuplicate}><Copy aria-hidden /> 복제</DropdownMenuItem>
          <DropdownMenuItem disabled={theme.builtIn} onClick={onRename}><Pencil aria-hidden /> 이름 변경</DropdownMenuItem>
          <DropdownMenuItem onClick={onExport}><Download aria-hidden /> JSON 내보내기</DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="destructive" disabled={theme.builtIn} onClick={onDelete}><Trash2 aria-hidden /> 삭제</DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </li>
  )
}

const renameSchema = z.object({
  name: z.string().trim().min(1, "테마 이름을 입력해 주세요.").max(40, "테마 이름은 40자 이하로 입력해 주세요."),
})

function RenameDialog({ theme, onClose }: { theme: ThemeDefinition | null; onClose: () => void }) {
  return (
    <Dialog open={theme !== null} onOpenChange={open => !open && onClose()}>
      <DialogContent>
        {theme && <RenameForm key={theme.id} theme={theme} onClose={onClose} />}
      </DialogContent>
    </Dialog>
  )
}

function RenameForm({ theme, onClose }: { theme: ThemeDefinition; onClose: () => void }) {
  const id = useId()
  const { register, handleSubmit, formState } = useForm<z.infer<typeof renameSchema>>({
    resolver: zodResolver(renameSchema),
    defaultValues: { name: theme.name },
  })
  const error = formState.errors.name?.message
  return (
    <form
      className="grid gap-4"
      onSubmit={handleSubmit(values => {
        themeActions.renameTheme(theme.id, values.name)
        toast.success("테마 이름을 바꿨어요.")
        onClose()
      })}
      noValidate
    >
      <DialogHeader>
        <DialogTitle>테마 이름 변경</DialogTitle>
        <DialogDescription>목록과 내보낸 파일에 표시될 이름이에요.</DialogDescription>
      </DialogHeader>
      <div className="grid gap-1.5">
        <Label htmlFor={id}>테마 이름</Label>
        <Input id={id} autoFocus maxLength={40} aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-error` : undefined} {...register("name")} />
        {error && <p id={`${id}-error`} role="alert" className="text-xs text-destructive">{error}</p>}
      </div>
      <DialogFooter>
        <DialogClose render={<Button type="button" variant="outline" />}>취소</DialogClose>
        <Button type="submit">저장</Button>
      </DialogFooter>
    </form>
  )
}
