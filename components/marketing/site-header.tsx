"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { useEffect, useId, useState } from "react"
import { Menu, X } from "lucide-react"
import { BrandLogo } from "@/components/app/brand-logo"
import { ThemeToggle } from "@/components/app/theme-toggle"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

const LINKS = [
  { href: "/#features", label: "기능" },
  { href: "/#personalize", label: "자막 맞춤 설정" },
  { href: "/#privacy", label: "개인정보" },
  { href: "/pricing", label: "요금제" },
]

export function SiteHeader() {
  const pathname = usePathname()
  const [open, setOpen] = useState(false)
  const menuId = useId()

  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && setOpen(false)
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [open])

  return (
    <header className="sticky top-0 z-40 border-b border-border bg-header/85 backdrop-blur supports-[backdrop-filter]:bg-header/70">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-4 px-4 sm:px-6 lg:px-8">
        <BrandLogo />
        <nav aria-label="사이트 메뉴" className="ml-4 hidden md:block">
          <ul className="flex items-center gap-1">
            {LINKS.map(link => (
              <li key={link.href}>
                <Link
                  href={link.href}
                  aria-current={pathname === link.href ? "page" : undefined}
                  className={cn("rounded-md px-3 py-2 text-sm text-muted-foreground transition-colors hover:text-foreground", pathname === link.href && "text-foreground")}
                >
                  {link.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <div className="ml-auto flex items-center gap-1 sm:gap-2">
          <ThemeToggle />
          <Button variant="ghost" className="hidden sm:inline-flex" nativeButton={false} render={<Link href="/login" />}>로그인</Button>
          <Button nativeButton={false} render={<Link href="/dashboard" />}>바로 시작하기</Button>
          <Button
            variant="ghost"
            size="icon-lg"
            className="md:hidden"
            aria-label={open ? "메뉴 닫기" : "메뉴 열기"}
            aria-expanded={open}
            aria-controls={menuId}
            onClick={() => setOpen(v => !v)}
          >
            {open ? <X aria-hidden /> : <Menu aria-hidden />}
          </Button>
        </div>
      </div>
      {open && (
        <nav id={menuId} aria-label="사이트 메뉴" className="border-t border-border px-4 pb-4 md:hidden">
          <ul className="flex flex-col pt-2">
            {[...LINKS, { href: "/login", label: "로그인" }].map(link => (
              <li key={link.href}>
                <Link href={link.href} onClick={() => setOpen(false)} className="flex min-h-11 items-center rounded-md px-2 text-base hover:bg-accent">
                  {link.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      )}
    </header>
  )
}
