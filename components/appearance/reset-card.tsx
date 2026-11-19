"use client"

import { useId, useState } from "react"
import { RotateCcw } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { themeActions } from "@/lib/theme/store"

export function ResetCard() {
  const [removeThemes, setRemoveThemes] = useState(false)
  const [open, setOpen] = useState(false)
  const checkboxId = useId()

  return (
    <Card>
      <CardHeader>
        <CardTitle>기본 설정 복원</CardTitle>
        <CardDescription>화면 모드와 적용 테마를 처음 상태로 되돌려요. 자막 스타일은 영향을 받지 않아요.</CardDescription>
      </CardHeader>
      <CardContent>
        <Dialog open={open} onOpenChange={next => { setOpen(next); if (!next) setRemoveThemes(false) }}>
          <DialogTrigger render={<Button variant="outline" />}><RotateCcw aria-hidden /> 외관 설정 초기화</DialogTrigger>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>외관 설정을 초기화할까요?</DialogTitle>
              <DialogDescription>Caption Access 기본 테마와 다크 모드로 돌아가요.</DialogDescription>
            </DialogHeader>
            <label htmlFor={checkboxId} className="flex items-start gap-2.5 rounded-lg border border-border p-3 text-sm">
              <input id={checkboxId} type="checkbox" className="mt-0.5 size-4 accent-(--destructive)" checked={removeThemes} onChange={event => setRemoveThemes(event.target.checked)} />
              <span>
                내가 만든 테마도 모두 삭제
                <span className="mt-0.5 block text-xs text-muted-foreground">선택하지 않으면 사용자 테마는 목록에 그대로 남아요.</span>
              </span>
            </label>
            <DialogFooter>
              <DialogClose render={<Button variant="outline" />}>취소</DialogClose>
              <Button
                variant={removeThemes ? "destructive" : "default"}
                onClick={() => {
                  themeActions.resetAppearance({ removeThemes })
                  toast.success(removeThemes ? "외관 설정을 초기화하고 사용자 테마를 삭제했어요." : "외관 설정을 기본값으로 되돌렸어요.")
                  setOpen(false)
                }}
              >
                초기화
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </CardContent>
    </Card>
  )
}
