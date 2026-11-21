import Link from "next/link"
import { BrandLogo } from "@/components/app/brand-logo"

const GROUPS = [
  { title: "서비스", links: [{ href: "/watch", label: "영상 보기" }, { href: "/studio", label: "자막 스튜디오" }, { href: "/pricing", label: "요금제" }] },
  { title: "설정", links: [{ href: "/settings/captions", label: "자막 설정" }, { href: "/settings/appearance", label: "외관 설정" }, { href: "/account", label: "계정과 결제" }] },
]

export function SiteFooter() {
  return (
    <footer className="border-t border-border bg-surface">
      <div className="mx-auto grid max-w-6xl gap-8 px-4 py-10 sm:px-6 md:grid-cols-[1fr_auto_auto] lg:px-8">
        <div className="flex flex-col gap-3">
          <BrandLogo />
          <p className="max-w-xs text-sm text-muted-foreground">소리가 들리지 않아도, 모든 이야기를 이해할 수 있도록.</p>
        </div>
        {GROUPS.map(group => (
          <nav key={group.title} aria-label={group.title}>
            <h2 className="mb-2 text-sm font-semibold">{group.title}</h2>
            <ul className="flex flex-col gap-1.5 text-sm text-muted-foreground">
              {group.links.map(link => <li key={link.href}><Link href={link.href} className="inline-flex min-h-6 items-center rounded hover:text-foreground">{link.label}</Link></li>)}
            </ul>
          </nav>
        ))}
      </div>
      <p className="border-t border-border px-4 py-4 text-center text-xs text-muted-foreground">© 2026 Caption Access · 출시 전 미리보기</p>
    </footer>
  )
}
