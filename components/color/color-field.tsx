"use client"

import type { ReactNode } from "react"
import { ColorPicker, type ColorChangeMeta } from "@/components/color/color-picker"
import { ResponsivePopover } from "@/components/common/responsive-popover"
import { cn } from "@/lib/utils"

/** A labelled color swatch that opens the full color picker (popover / mobile drawer). */
export function ColorField({
  label,
  description,
  value,
  onChange,
  resetValue,
  trailing,
  className,
}: {
  label: string
  description?: string
  value: string
  onChange: (hex: string, meta: ColorChangeMeta) => void
  resetValue?: string
  trailing?: ReactNode
  className?: string
}) {
  return (
    <div className={cn("flex flex-wrap items-center gap-3", className)}>
      <ResponsivePopover
        title={label}
        description={description}
        trigger={
          <button
            type="button"
            aria-label={`${label} 색상 편집, 현재 ${value}`}
            className="size-10 shrink-0 rounded-lg border border-border shadow-soft transition-transform hover:scale-105 motion-reduce:hover:scale-100"
            style={{ backgroundColor: value }}
          />
        }
      >
        <ColorPicker label={label} value={value} onChange={onChange} resetValue={resetValue} />
      </ResponsivePopover>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium">{label}</p>
        <p className="font-mono text-xs text-muted-foreground uppercase">{value}</p>
      </div>
      {trailing}
    </div>
  )
}
