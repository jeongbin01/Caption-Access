"use client"

import { useId } from "react"
import { Monitor, Moon, Sun } from "lucide-react"
import { SegmentedControl } from "@/components/common/segmented-control"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Switch } from "@/components/ui/switch"
import { useThemeStore } from "@/lib/theme/hooks"
import { resolveMode, themeActions } from "@/lib/theme/store"

export function DisplayModeCard() {
  const displayMode = useThemeStore(s => s.settings.displayMode)
  const reduceMotion = useThemeStore(s => s.settings.reduceMotion)
  const resolved = useThemeStore(resolveMode)
  const motionId = useId()

  return (
    <Card>
      <CardHeader>
        <CardTitle>화면 모드</CardTitle>
        <CardDescription>모드마다 색을 따로 편집할 수 있어요.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <SegmentedControl
          legend="화면 모드"
          hideLegend
          value={displayMode}
          onChange={value => themeActions.setDisplayMode(value)}
          options={[
            { value: "dark", label: "다크", icon: <Moon className="size-4" aria-hidden /> },
            { value: "light", label: "라이트", icon: <Sun className="size-4" aria-hidden /> },
            { value: "system", label: "시스템", icon: <Monitor className="size-4" aria-hidden />, description: "기기 설정을 따라요" },
          ]}
        />
        <p className="text-xs text-muted-foreground" aria-live="polite">
          지금 <strong className="text-foreground">{resolved === "dark" ? "다크" : "라이트"} 모드</strong> 색상을 편집하고 있어요.
        </p>
        <div className="flex items-start justify-between gap-4">
          <div>
            <label htmlFor={motionId} className="text-sm font-medium">움직임 줄이기</label>
            <p id={`${motionId}-desc`} className="mt-1 text-xs text-muted-foreground">전환 애니메이션을 줄여요.</p>
          </div>
          <Switch
            id={motionId}
            aria-describedby={`${motionId}-desc`}
            checked={reduceMotion === "reduce"}
            onCheckedChange={checked => themeActions.setReduceMotion(checked ? "reduce" : "system")}
          />
        </div>
      </CardContent>
    </Card>
  )
}
