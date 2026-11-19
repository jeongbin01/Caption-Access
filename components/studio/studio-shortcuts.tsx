"use client"

import { Kbd } from "@/components/common/kbd"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"

export const STUDIO_SHORTCUTS: [keys: string[], action: string][] = [
  [["Space"], "재생 / 일시정지 (입력 중이 아닐 때)"],
  [["Ctrl", "Z"], "실행 취소"],
  [["Ctrl", "Shift", "Z"], "다시 실행 (Ctrl+Y도 가능)"],
  [["Alt", "↑ / ↓"], "이전 / 다음 자막 선택"],
  [["Alt", "← / →"], "선택한 자막을 0.1초 이동 (Shift와 함께 1초)"],
  [["Alt", "["], "재생 위치를 자막 시작으로"],
  [["Alt", "]"], "재생 위치를 자막 끝으로"],
  [["Alt", "S"], "재생 위치에서 자막 나누기"],
  [["Alt", "M"], "다음 자막과 합치기"],
  [["Alt", "1 / 2 / 3"], "대사 / 효과음 / 음악 추가"],
  [["Delete"], "목록에서 선택한 자막 삭제"],
  [["?"], "단축키 보기"],
]

export function StudioShortcutsDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>스튜디오 단축키</DialogTitle>
          <DialogDescription>Mac에서는 Ctrl 대신 ⌘, Alt 대신 ⌥를 사용하세요.</DialogDescription>
        </DialogHeader>
        <dl className="grid grid-cols-[auto_1fr] items-center gap-x-4 gap-y-2 text-sm">
          {STUDIO_SHORTCUTS.map(([keys, action]) => (
            <div key={action} className="contents">
              <dt className="flex gap-1">{keys.map(key => <Kbd key={key} className="ml-0">{key}</Kbd>)}</dt>
              <dd className="text-muted-foreground">{action}</dd>
            </div>
          ))}
        </dl>
      </DialogContent>
    </Dialog>
  )
}
