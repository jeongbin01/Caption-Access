"use client"

import type { ReactElement, ReactNode } from "react"
import { Drawer, DrawerContent, DrawerDescription, DrawerHeader, DrawerTitle, DrawerTrigger } from "@/components/ui/drawer"
import { Popover, PopoverContent, PopoverDescription, PopoverHeader, PopoverTitle, PopoverTrigger } from "@/components/ui/popover"
import { useIsMobile } from "@/hooks/use-mobile"
import { cn } from "@/lib/utils"

/**
 * Popover on tablet/desktop, bottom drawer on phones (touch-friendly, full width).
 * `trigger` must be a single element; it receives the open/close behavior via `render`.
 */
export function ResponsivePopover({
  trigger,
  title,
  description,
  children,
  open,
  onOpenChange,
  contentClassName,
  align = "start",
}: {
  trigger: ReactElement
  title: string
  description?: string
  children: ReactNode
  open?: boolean
  onOpenChange?: (open: boolean) => void
  contentClassName?: string
  align?: "start" | "center" | "end"
}) {
  const isMobile = useIsMobile()

  if (isMobile) {
    return (
      <Drawer open={open} onOpenChange={onOpenChange}>
        <DrawerTrigger render={trigger} />
        <DrawerContent className="max-h-[92dvh]">
          <DrawerHeader className="text-left">
            <DrawerTitle>{title}</DrawerTitle>
            {description && <DrawerDescription>{description}</DrawerDescription>}
          </DrawerHeader>
          <div className={cn("overflow-y-auto px-4 pb-[max(1rem,env(safe-area-inset-bottom))] select-text", contentClassName)}>{children}</div>
        </DrawerContent>
      </Drawer>
    )
  }

  return (
    <Popover open={open} onOpenChange={onOpenChange}>
      <PopoverTrigger render={trigger} />
      <PopoverContent align={align} className={cn("w-80 gap-3 p-4", contentClassName)}>
        <PopoverHeader>
          <PopoverTitle className="text-sm font-semibold">{title}</PopoverTitle>
          {description && <PopoverDescription className="text-xs">{description}</PopoverDescription>}
        </PopoverHeader>
        {children}
      </PopoverContent>
    </Popover>
  )
}
