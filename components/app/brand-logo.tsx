import Link from "next/link"
import { Captions } from "lucide-react"
import { cn } from "@/lib/utils"

export function BrandLogo({ className, collapsible = false }: { className?: string; collapsible?: boolean }) {
  return (
    <Link href="/" aria-label="Caption Access 홈" className={cn("flex min-w-0 items-center gap-2.5 rounded-lg", className)}>
      <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-soft">
        <Captions className="size-[18px]" aria-hidden strokeWidth={2.2} />
      </span>
      <span className={cn("truncate text-[15px] tracking-tight", collapsible && "group-data-[collapsible=icon]:hidden")}>
        Caption <b className="font-semibold">Access</b>
      </span>
    </Link>
  )
}
