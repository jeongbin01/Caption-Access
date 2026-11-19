"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { Moon, Sun } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Separator } from "@/components/ui/separator"
import { SidebarTrigger } from "@/components/ui/sidebar"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { findNavItem } from "@/lib/navigation"
import { useThemeStore } from "@/lib/theme/hooks"
import { resolveMode, themeActions } from "@/lib/theme/store"

export function AppHeader() {
  const pathname = usePathname()
  const current = findNavItem(pathname)
  const mode = useThemeStore(resolveMode)
  const next = mode === "dark" ? "light" : "dark"

  return (
    <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 border-b border-border bg-header/90 px-3 backdrop-blur supports-[backdrop-filter]:bg-header/75 sm:px-4">
      <SidebarTrigger className="size-9" />
      <Separator orientation="vertical" className="mx-1 h-5" />
      <nav aria-label="현재 위치" className="min-w-0 flex-1">
        <ol className="flex min-w-0 items-center gap-1.5 text-sm">
          <li className="hidden text-muted-foreground sm:block">
            <Link href="/library" className="rounded hover:text-foreground">작업 공간</Link>
          </li>
          <li aria-hidden className="hidden text-muted-foreground sm:block">/</li>
          <li className="truncate font-medium" aria-current="page">{current?.title ?? "Caption Access"}</li>
        </ol>
      </nav>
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
    </header>
  )
}
