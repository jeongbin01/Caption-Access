"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { Captions, Film, LayoutDashboard, Menu, PlayCircle } from "lucide-react"
import { useSidebar } from "@/components/ui/sidebar"
import { cn } from "@/lib/utils"

const ITEMS = [
  { title: "대시보드", href: "/dashboard", icon: LayoutDashboard, ready: true },
  { title: "라이브러리", href: "/library", icon: Film, ready: true },
  { title: "영상 보기", href: "/watch", icon: PlayCircle, ready: true },
  { title: "자막 설정", href: "/settings/captions", icon: Captions, ready: true },
]

/** Phone-only bottom navigation; the full menu stays available via "전체 메뉴". */
export function MobileBottomNav() {
  const pathname = usePathname()
  const { setOpenMobile } = useSidebar()
  const itemClass = "flex min-h-14 flex-1 flex-col items-center justify-center gap-1 text-[11px] font-medium"

  return (
    <nav aria-label="하단 메뉴" className="fixed inset-x-0 bottom-0 z-40 border-t border-border bg-header/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden">
      <ul className="flex">
        {ITEMS.map(item => {
          const Icon = item.icon
          const active = pathname.startsWith(item.href)
          return (
            <li key={item.href} className="flex flex-1">
              {item.ready ? (
                <Link href={item.href} aria-current={active ? "page" : undefined} className={cn(itemClass, active ? "text-link" : "text-muted-foreground")}>
                  <Icon className="size-5" aria-hidden />
                  {item.title}
                </Link>
              ) : (
                <span aria-disabled="true" className={cn(itemClass, "text-muted-foreground opacity-60")}>
                  <Icon className="size-5" aria-hidden />
                  {item.title}
                  <span className="sr-only">(준비 중)</span>
                </span>
              )}
            </li>
          )
        })}
        <li className="flex flex-1">
          <button type="button" className={cn(itemClass, "text-muted-foreground")} onClick={() => setOpenMobile(true)}>
            <Menu className="size-5" aria-hidden />
            전체 메뉴
          </button>
        </li>
      </ul>
    </nav>
  )
}
