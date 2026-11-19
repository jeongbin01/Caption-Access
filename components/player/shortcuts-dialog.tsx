"use client"

import { Kbd } from "@/components/common/kbd"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"

const SHORTCUTS: [keys: string[], action: string][] = [
  [["Space", "K"], "재생 / 일시정지"],
  [["←", "→"], "5초 뒤로 / 앞으로"],
  [["J", "L"], "10초 뒤로 / 앞으로"],
  [["↑", "↓"], "볼륨 높이기 / 낮추기"],
  [["M"], "음소거"],
  [["C"], "자막 켜기 / 끄기"],
  [["F"], "전체 화면"],
  [["<", ">"], "재생 속도 낮추기 / 높이기"],
  [["0", "–", "9"], "영상의 0~90% 지점으로 이동"],
  [["Home", "End"], "처음 / 끝으로 이동"],
  [["?"], "단축키 보기"],
]

export function ShortcutsDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>플레이어 단축키</DialogTitle>
          <DialogDescription>플레이어를 선택(포커스)한 상태에서 사용할 수 있어요. 입력창에 입력 중일 때는 동작하지 않아요.</DialogDescription>
        </DialogHeader>
        <dl className="grid grid-cols-[auto_1fr] items-center gap-x-4 gap-y-2.5 text-sm">
          {SHORTCUTS.map(([keys, action]) => (
            <div key={action} className="contents">
              <dt className="flex gap-1">{keys.map(key => key === "–" ? <span key={key} className="text-muted-foreground">~</span> : <Kbd key={key} className="ml-0">{key}</Kbd>)}</dt>
              <dd className="text-muted-foreground">{action}</dd>
            </div>
          ))}
        </dl>
      </DialogContent>
    </Dialog>
  )
}
