"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { Separator } from "@/components/ui/separator"
import { SidebarTrigger } from "@/components/ui/sidebar"
import { findNavItem } from "@/lib/navigation"
import { ThemeToggle } from "./theme-toggle"

export function AppHeader() {
  const pathname = usePathname()
  const current = findNavItem(pathname)

  return (
    <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 border-b border-border bg-header/90 px-3 backdrop-blur supports-[backdrop-filter]:bg-header/75 sm:px-4">
      <SidebarTrigger className="size-9" />
      <Separator orientation="vertical" className="mx-1 h-5" />
      <nav aria-label="현재 위치" className="min-w-0 flex-1">
        <ol className="flex min-w-0 items-center gap-1.5 text-sm">
          <li className="hidden text-muted-foreground sm:block">
            <Link href="/dashboard" className="rounded hover:text-foreground">작업 공간</Link>
          </li>
          <li aria-hidden className="hidden text-muted-foreground sm:block">/</li>
          <li className="truncate font-medium" aria-current="page">{current?.title ?? "Caption Access"}</li>
        </ol>
      </nav>
      <ThemeToggle />
    </header>
  )
}
