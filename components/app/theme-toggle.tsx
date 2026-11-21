"use client"

import { Moon, Sun } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { useThemeStore } from "@/lib/theme/hooks"
import { resolveMode, themeActions } from "@/lib/theme/store"

export function ThemeToggle() {
  const mode = useThemeStore(resolveMode)
  const next = mode === "dark" ? "light" : "dark"
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <Button
            variant="ghost"
            size="icon-lg"
            aria-label={next === "light" ? "라이트 모드로 전환" : "다크 모드로 전환"}
            onClick={() => themeActions.setDisplayMode(next)}
          />
        }
      >
        {mode === "dark" ? <Sun aria-hidden /> : <Moon aria-hidden />}
      </TooltipTrigger>
      <TooltipContent>{next === "light" ? "라이트 모드" : "다크 모드"}</TooltipContent>
    </Tooltip>
  )
}
