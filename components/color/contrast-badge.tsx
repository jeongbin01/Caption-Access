import { CircleAlert, CircleCheck } from "lucide-react"
import { formatRatio } from "@/lib/color/contrast"
import { cn } from "@/lib/utils"

/** Pass/fail is conveyed by icon + text, never by color alone. */
export function ContrastBadge({ ratio, required, className }: { ratio: number; required: number; className?: string }) {
  const pass = ratio + 1e-6 >= required
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium tabular-nums",
        pass ? "border-border text-foreground" : "border-destructive/60 bg-destructive/10 text-foreground",
        className,
      )}
    >
      {pass ? <CircleCheck className="size-3.5" aria-hidden /> : <CircleAlert className="size-3.5 text-destructive" aria-hidden />}
      <span>{formatRatio(ratio)}</span>
      <span className="sr-only">대비,</span>
      <span>{pass ? "통과" : `부족 · 최소 ${required}:1`}</span>
    </span>
  )
}
