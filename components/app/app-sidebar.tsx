"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { UserRound } from "lucide-react"
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuBadge,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
  useSidebar,
} from "@/components/ui/sidebar"
import { NAV_SECTIONS } from "@/lib/navigation"
import { BrandLogo } from "./brand-logo"

export function AppSidebar() {
  const pathname = usePathname()
  const { setOpenMobile } = useSidebar()

  return (
    <Sidebar collapsible="icon" aria-label="주 메뉴">
      <SidebarHeader className="h-14 justify-center border-b border-sidebar-border px-3">
        <BrandLogo collapsible />
      </SidebarHeader>

      <SidebarContent>
        {NAV_SECTIONS.map(section => (
          <SidebarGroup key={section.label}>
            <SidebarGroupLabel>{section.label}</SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu>
                {section.items.map(item => {
                  const active = pathname === item.href || pathname.startsWith(`${item.href}/`)
                  const Icon = item.icon
                  if (item.status === "soon") {
                    return (
                      <SidebarMenuItem key={item.href}>
                        <SidebarMenuButton aria-disabled="true" tooltip={`${item.title} · 준비 중`} className="cursor-not-allowed opacity-60 hover:bg-transparent">
                          <Icon aria-hidden />
                          <span>{item.title}</span>
                          <span className="sr-only">(준비 중)</span>
                        </SidebarMenuButton>
                        <SidebarMenuBadge className="text-[10px] text-muted-foreground" aria-hidden>준비 중</SidebarMenuBadge>
                      </SidebarMenuItem>
                    )
                  }
                  return (
                    <SidebarMenuItem key={item.href}>
                      <SidebarMenuButton
                        isActive={active}
                        tooltip={item.title}
                        render={<Link href={item.href} aria-current={active ? "page" : undefined} onClick={() => setOpenMobile(false)} />}
                      >
                        <Icon aria-hidden />
                        <span>{item.title}</span>
                      </SidebarMenuButton>
                    </SidebarMenuItem>
                  )
                })}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        ))}
      </SidebarContent>

      <SidebarFooter className="border-t border-sidebar-border">
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton size="lg" tooltip="게스트 · 미리보기 모드" render={<Link href="/login" onClick={() => setOpenMobile(false)} />}>
              <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-accent text-accent-foreground">
                <UserRound className="size-4" aria-hidden />
              </span>
              <span className="flex min-w-0 flex-col leading-tight">
                <span className="truncate text-sm font-medium">게스트 사용자</span>
                <span className="truncate text-xs text-muted-foreground">로그인 연결 전 · 이 브라우저에만 저장</span>
              </span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}
