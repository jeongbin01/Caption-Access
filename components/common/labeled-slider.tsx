"use client"

import { useId } from "react"
import { Slider } from "@/components/ui/slider"
import { cn } from "@/lib/utils"

/** Slider with a visible label and value; the value text is also announced to screen readers. */
export function LabeledSlider({
  label,
  value,
  min,
  max,
  step = 1,
  format = String,
  onChange,
  disabled,
  hint,
  className,
}: {
  label: string
  value: number
  min: number
  max: number
  step?: number
  format?: (value: number) => string
  onChange: (value: number) => void
  disabled?: boolean
  hint?: string
  className?: string
}) {
  const id = useId()
  return (
    <div className={cn("flex flex-col gap-1.5", disabled && "opacity-60", className)}>
      <div className="flex items-baseline justify-between gap-3">
        <span id={id} className="text-sm font-medium">{label}</span>
        <output aria-hidden className="font-mono text-sm text-muted-foreground tabular-nums">{format(value)}</output>
      </div>
      <Slider
        value={value}
        min={min}
        max={max}
        step={step}
        disabled={disabled}
        thumbLabel={label}
        getValueText={(_, v) => format(v)}
        onValueChange={next => onChange(typeof next === "number" ? next : next[0])}
      />
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  )
}
