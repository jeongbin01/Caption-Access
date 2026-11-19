"use client"

import { useId, type ReactNode } from "react"
import { cn } from "@/lib/utils"

type Option<T extends string> = { value: T; label: ReactNode; icon?: ReactNode; description?: string }

/**
 * Single-choice segmented control built on native radio inputs, so arrow-key
 * navigation and screen reader semantics ("라디오 버튼, 3개 중 1번째") come for free.
 */
export function SegmentedControl<T extends string>({
  legend,
  hideLegend = false,
  value,
  options,
  onChange,
  className,
  size = "default",
}: {
  legend: string
  hideLegend?: boolean
  value: T
  options: Option<T>[]
  onChange: (value: T) => void
  className?: string
  size?: "default" | "sm"
}) {
  const name = useId()
  return (
    <fieldset className={cn("min-w-0", className)}>
      <legend className={cn("mb-2 text-sm font-medium", hideLegend && "sr-only")}>{legend}</legend>
      <div className="flex flex-wrap gap-1 rounded-xl border border-border bg-surface p-1">
        {options.map(option => {
          const id = `${name}-${option.value}`
          return (
            <label
              key={option.value}
              htmlFor={id}
              className={cn(
                "relative flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-lg px-3 text-sm font-medium text-muted-foreground transition-colors select-none",
                "hover:text-foreground has-checked:bg-card has-checked:text-foreground has-checked:shadow-soft",
                "has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ring",
                size === "sm" ? "min-h-8" : "min-h-10",
              )}
            >
              <input
                id={id}
                type="radio"
                name={name}
                value={option.value}
                checked={value === option.value}
                onChange={() => onChange(option.value)}
                className="sr-only"
                aria-describedby={option.description ? `${id}-desc` : undefined}
              />
              {option.icon}
              <span>{option.label}</span>
              {option.description && <span id={`${id}-desc`} className="sr-only">{option.description}</span>}
            </label>
          )
        })}
      </div>
    </fieldset>
  )
}
