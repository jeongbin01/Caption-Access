import { cn } from "@/lib/utils"

/** Keyboard shortcut hint. */
export function Kbd({ className, ...props }: React.ComponentProps<"kbd">) {
  return (
    <kbd
      className={cn("ml-1 inline-flex h-5 items-center rounded border border-border bg-surface px-1.5 font-mono text-[11px] font-medium text-muted-foreground", className)}
      {...props}
    />
  )
}
