"use client"

import { useId, useState } from "react"
import { useForm } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import { Check, EllipsisVertical, Pencil, RefreshCw, Save, Trash2 } from "lucide-react"
import { toast } from "sonner"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { captionActions, useCaptionStore } from "@/lib/captions/store"
import { CAPTION_FONTS, CAPTION_PRESETS, hexWithAlpha, type CaptionStyle, type SavedCaptionStyle } from "@/lib/captions/style"
import { cn } from "@/lib/utils"

const sameStyle = (a: CaptionStyle, b: CaptionStyle) => JSON.stringify(a) === JSON.stringify(b)

function StyleSwatch({ style }: { style: CaptionStyle }) {
  return (
    <span aria-hidden className="flex h-12 w-full items-end justify-center overflow-hidden rounded-lg bg-[linear-gradient(135deg,#262a36,#4b5163_50%,#1a1d26)] pb-1.5">
      <span
        className="rounded-[3px] px-1.5 text-xs leading-snug"
        style={{
          fontFamily: CAPTION_FONTS[style.fontFamily].stack,
          fontWeight: style.fontWeight,
          color: style.textColor,
          backgroundColor: hexWithAlpha(style.backgroundColor, style.backgroundOpacity),
          WebkitTextStroke: style.outlineWidth ? `${Math.min(style.outlineWidth, 2)}px ${style.outlineColor}` : undefined,
          paintOrder: "stroke fill",
          fontSize: `${Math.min(1.3, 0.75 + style.fontScale * 0.18)}rem`,
        }}
      >
        가나 Aa
      </span>
    </span>
  )
}

export function StyleLibrary() {
  const current = useCaptionStore(s => s.current)
  const baseId = useCaptionStore(s => s.baseId)
  const saved = useCaptionStore(s => s.saved)
  const [dialog, setDialog] = useState<{ kind: "save" } | { kind: "rename"; entry: SavedCaptionStyle } | { kind: "delete"; entry: SavedCaptionStyle } | null>(null)

  const base = [...CAPTION_PRESETS, ...saved].find(item => item.id === baseId)
  const modified = base ? !sameStyle(base.style, current) : true

  return (
    <Card>
      <CardHeader>
        <CardTitle>자막 스타일</CardTitle>
        <CardDescription>
          {base ? <>현재 <strong className="text-foreground">{base.name}</strong> 기반{modified && " · 수정됨"}</> : "직접 만든 스타일을 사용 중이에요."}
          {" "}· 스타일은 개수 제한 없이 이름을 붙여 저장할 수 있어요.
        </CardDescription>
        <CardAction>
          <Button size="sm" onClick={() => setDialog({ kind: "save" })}><Save aria-hidden /> 현재 스타일 저장</Button>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <section aria-labelledby="preset-heading" className="flex flex-col gap-2">
          <h3 id="preset-heading" className="text-sm font-medium text-muted-foreground">기본 제공 프리셋</h3>
          <ul className="grid grid-cols-2 gap-2 @xl:grid-cols-3 @4xl:grid-cols-6">
            {CAPTION_PRESETS.map(preset => {
              const active = baseId === preset.id && !modified
              return (
                <li key={preset.id}>
                  <button
                    type="button"
                    aria-pressed={active}
                    className={cn("flex w-full flex-col gap-2 rounded-xl border border-border bg-surface p-2 text-left transition-colors hover:border-ring", active && "border-ring bg-card")}
                    onClick={() => { captionActions.apply(preset.style, preset.id); toast.success(`‘${preset.name}’ 프리셋을 적용했어요.`) }}
                  >
                    <StyleSwatch style={preset.style} />
                    <span className="flex items-center gap-1 px-0.5 text-sm font-medium">{active && <Check className="size-3.5" aria-hidden />}{preset.name}</span>
                    <span className="px-0.5 text-[11px] leading-snug text-muted-foreground">{preset.description}</span>
                  </button>
                </li>
              )
            })}
          </ul>
        </section>

        <section aria-labelledby="saved-heading" className="flex flex-col gap-2">
          <h3 id="saved-heading" className="text-sm font-medium text-muted-foreground">내가 저장한 스타일 {saved.length > 0 && <span className="tabular-nums">({saved.length})</span>}</h3>
          {saved.length === 0 ? (
            <p className="rounded-lg border border-dashed border-border px-3 py-4 text-sm text-muted-foreground">아직 저장한 스타일이 없어요. 원하는 대로 조정한 뒤 ‘현재 스타일 저장’을 눌러 보세요.</p>
          ) : (
            <ul className="grid gap-2 @xl:grid-cols-2">
              {saved.map(entry => {
                const isBase = baseId === entry.id
                return (
                  <li key={entry.id} className={cn("flex items-center gap-3 rounded-xl border border-border bg-surface p-2", isBase && "border-ring")}>
                    <div className="w-24 shrink-0"><StyleSwatch style={entry.style} /></div>
                    <div className="min-w-0 flex-1">
                      <p className="flex items-center gap-1.5 truncate text-sm font-medium">
                        {entry.name}
                        {isBase && <Badge variant={modified ? "outline" : "default"} className="text-[10px]">{modified ? "사용 중 · 수정됨" : "사용 중"}</Badge>}
                      </p>
                      <p className="text-xs text-muted-foreground">{new Date(entry.updatedAt).toLocaleDateString("ko-KR")} 저장</p>
                    </div>
                    <Button size="sm" variant="outline" onClick={() => { captionActions.apply(entry.style, entry.id); toast.success(`‘${entry.name}’ 스타일을 적용했어요.`) }}>적용</Button>
                    <DropdownMenu>
                      <DropdownMenuTrigger render={<Button variant="ghost" size="icon-sm" aria-label={`${entry.name} 스타일 옵션`} />}>
                        <EllipsisVertical aria-hidden />
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end" className="min-w-52">
                        <DropdownMenuItem onClick={() => { captionActions.overwrite(entry.id); toast.success(`‘${entry.name}’을 현재 설정으로 업데이트했어요.`) }}>
                          <RefreshCw aria-hidden /> 현재 설정으로 업데이트
                        </DropdownMenuItem>
                        <DropdownMenuItem onClick={() => setDialog({ kind: "rename", entry })}><Pencil aria-hidden /> 이름 변경</DropdownMenuItem>
                        <DropdownMenuSeparator />
                        <DropdownMenuItem variant="destructive" onClick={() => setDialog({ kind: "delete", entry })}><Trash2 aria-hidden /> 삭제</DropdownMenuItem>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  </li>
                )
              })}
            </ul>
          )}
        </section>
      </CardContent>

      <Dialog open={dialog?.kind === "save" || dialog?.kind === "rename"} onOpenChange={open => !open && setDialog(null)}>
        <DialogContent>
          {dialog?.kind === "save" && (
            <NameForm
              key="save"
              title="자막 스타일 저장"
              description="지금 미리보기에 보이는 설정을 이름을 붙여 저장해요."
              defaultName={modified || !base ? "내 자막 스타일" : `${base.name} 사본`}
              submitLabel="저장"
              onSubmit={name => { const entry = captionActions.saveAs(name); toast.success(`‘${entry.name}’ 스타일을 저장했어요.`); setDialog(null) }}
            />
          )}
          {dialog?.kind === "rename" && (
            <NameForm
              key={dialog.entry.id}
              title="스타일 이름 변경"
              defaultName={dialog.entry.name}
              submitLabel="변경"
              onSubmit={name => { captionActions.rename(dialog.entry.id, name); toast.success("스타일 이름을 바꿨어요."); setDialog(null) }}
            />
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={dialog?.kind === "delete"} onOpenChange={open => !open && setDialog(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>‘{dialog?.kind === "delete" ? dialog.entry.name : ""}’ 스타일을 삭제할까요?</DialogTitle>
            <DialogDescription>삭제해도 지금 영상에 적용된 자막 모양은 그대로 유지돼요.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>취소</DialogClose>
            <Button variant="destructive" onClick={() => { if (dialog?.kind === "delete") { captionActions.remove(dialog.entry.id); toast.success("스타일을 삭제했어요.") } setDialog(null) }}>
              <Trash2 aria-hidden /> 삭제
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  )
}

const nameSchema = z.object({ name: z.string().trim().min(1, "스타일 이름을 입력해 주세요.").max(40, "스타일 이름은 40자 이하로 입력해 주세요.") })

function NameForm({ title, description, defaultName, submitLabel, onSubmit }: { title: string; description?: string; defaultName: string; submitLabel: string; onSubmit: (name: string) => void }) {
  const id = useId()
  const { register, handleSubmit, formState } = useForm<z.infer<typeof nameSchema>>({ resolver: zodResolver(nameSchema), defaultValues: { name: defaultName } })
  const error = formState.errors.name?.message
  return (
    <form className="grid gap-4" noValidate onSubmit={handleSubmit(values => onSubmit(values.name))}>
      <DialogHeader>
        <DialogTitle>{title}</DialogTitle>
        {description && <DialogDescription>{description}</DialogDescription>}
      </DialogHeader>
      <div className="grid gap-1.5">
        <Label htmlFor={id}>스타일 이름</Label>
        <Input id={id} autoFocus maxLength={40} aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-error` : undefined} {...register("name")} />
        {error && <p id={`${id}-error`} role="alert" className="text-xs text-destructive">{error}</p>}
      </div>
      <DialogFooter>
        <DialogClose render={<Button type="button" variant="outline" />}>취소</DialogClose>
        <Button type="submit">{submitLabel}</Button>
      </DialogFooter>
    </form>
  )
}
