import { Captions, CreditCard, Film, LayoutDashboard, ListChecks, Palette, PlayCircle, Sparkles, Tag, type LucideIcon } from "lucide-react"

export type NavItem = {
  title: string
  href: string
  icon: LucideIcon
  /** `soon` items are shown (so users can see what is coming) but are not navigable yet. */
  status: "ready" | "soon"
  /** Milestone that will deliver it, shown in the UI as "준비 중". */
  description?: string
}

export const NAV_SECTIONS: { label: string; items: NavItem[] }[] = [
  {
    label: "작업 공간",
    items: [
      { title: "대시보드", href: "/dashboard", icon: LayoutDashboard, status: "ready" },
      { title: "라이브러리", href: "/library", icon: Film, status: "ready" },
      { title: "영상 보기", href: "/watch", icon: PlayCircle, status: "ready" },
      { title: "AI Caption Studio", href: "/studio", icon: Sparkles, status: "ready" },
      { title: "AI 작업 상태", href: "/jobs", icon: ListChecks, status: "ready" },
    ],
  },
  {
    label: "설정",
    items: [
      { title: "외관 설정", href: "/settings/appearance", icon: Palette, status: "ready" },
      { title: "자막 설정", href: "/settings/captions", icon: Captions, status: "ready" },
      { title: "계정과 결제", href: "/account", icon: CreditCard, status: "ready" },
    ],
  },
  {
    label: "서비스",
    items: [{ title: "요금제", href: "/pricing", icon: Tag, status: "ready" }],
  },
]

export const ALL_NAV_ITEMS = NAV_SECTIONS.flatMap(section => section.items)

export function findNavItem(pathname: string) {
  return ALL_NAV_ITEMS.find(item => pathname === item.href || pathname.startsWith(`${item.href}/`))
}
