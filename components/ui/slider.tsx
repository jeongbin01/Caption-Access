import { Slider as SliderPrimitive } from "@base-ui/react/slider"
import { cn } from "cn"

type SliderProps = SliderPrimitive.Root.Props & {
  /** Accessible name announced for each thumb (required when there is no visible <label>). */
  thumbLabel?: string | ((index: number) => string)
  /** Human readable value, e.g. "120%" or "02:34". */
  getValueText?: (formattedValue: string, value: number, index: number) => string
  trackClassName?: string
  rangeClassName?: string
  thumbClassName?: string
}

function Slider({
  className,
  defaultValue,
  value,
  min = 0,
  max = 100,
  thumbLabel,
  getValueText,
  trackClassName,
  rangeClassName,
  thumbClassName,
  ...props
}: SliderProps) {
  const _values = Array.isArray(value)
    ? value
    : Array.isArray(defaultValue)
      ? defaultValue
      : [min, max].slice(0, value === undefined && defaultValue === undefined ? 2 : 1)

  return (
    <SliderPrimitive.Root
      className={cn("data-horizontal:w-full data-vertical:h-full", className)}
      data-slot="slider"
      defaultValue={defaultValue}
      value={value}
      min={min}
      max={max}
      thumbAlignment="edge"
      {...props}
    >
      <SliderPrimitive.Control className="relative flex w-full touch-none items-center py-2 select-none data-disabled:opacity-50 data-vertical:h-full data-vertical:min-h-40 data-vertical:w-auto data-vertical:flex-col">
        <SliderPrimitive.Track
          data-slot="slider-track"
          className={cn(
            "relative grow overflow-hidden rounded-full bg-secondary select-none data-horizontal:h-1.5 data-horizontal:w-full data-vertical:h-full data-vertical:w-1.5",
            trackClassName,
          )}
        >
          <SliderPrimitive.Indicator
            data-slot="slider-range"
            className={cn("bg-primary select-none data-horizontal:h-full data-vertical:w-full", rangeClassName)}
          />
        </SliderPrimitive.Track>
        {Array.from({ length: _values.length }, (_, index) => (
          <SliderPrimitive.Thumb
            data-slot="slider-thumb"
            key={index}
            getAriaLabel={thumbLabel ? () => (typeof thumbLabel === "function" ? thumbLabel(index) : thumbLabel) : undefined}
            getAriaValueText={getValueText ? (formatted, thumbValue, thumbIndex) => getValueText(formatted, thumbValue, thumbIndex) : undefined}
            className={cn(
              "relative block size-4 shrink-0 rounded-full border-2 border-primary bg-background shadow-sm ring-ring/40 transition-[box-shadow] select-none after:absolute after:-inset-3 hover:ring-4 has-focus-visible:ring-4 has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ring active:ring-4 disabled:pointer-events-none disabled:opacity-50",
              thumbClassName,
            )}
          />
        ))}
      </SliderPrimitive.Control>
    </SliderPrimitive.Root>
  )
}

export { Slider }
