import { memo, type CSSProperties } from "react"
import { captionCssVariables, speakerColor, type CaptionStyle } from "@/lib/captions/style"
import type { Cue } from "@/lib/captions/types"
import { cn } from "@/lib/utils"

export type CaptionPlacement = { position: CaptionStyle["position"]; offset: number }

/**
 * Renders caption cues over a video. The parent must establish an inline-size
 * container (`@container`) so caption size scales with the player, not the window.
 * Speakers are always named in text; color is an additional cue only.
 */
export const CaptionOverlay = memo(function CaptionOverlay({
  cues,
  style,
  placement,
  reservedBottom = 0,
  lang = "ko",
  className,
}: {
  cues: Cue[]
  style: CaptionStyle
  /** Per-video override of the style's position. */
  placement?: CaptionPlacement | null
  /** Pixels kept free at the bottom (e.g. visible player controls). */
  reservedBottom?: number
  lang?: string
  className?: string
}) {
  const position = placement?.position ?? style.position
  const offset = placement?.offset ?? style.offset
  const vars = captionCssVariables(style) as CSSProperties

  const placementStyle: CSSProperties =
    position === "top"
      ? { top: `${offset}%` }
      : position === "middle"
        ? { top: "50%", transform: "translateY(-50%)" }
        : { bottom: `calc(${offset}% + ${reservedBottom}px)` }

  const justify = style.textAlign === "left" ? "items-start" : style.textAlign === "right" ? "items-end" : "items-center"

  return (
    <div
      aria-live="off"
      lang={lang}
      className={cn("pointer-events-none absolute inset-x-0 z-10 flex flex-col px-[4%] transition-[bottom,top] duration-200 motion-reduce:transition-none", justify, className)}
      style={{ ...vars, ...placementStyle }}
    >
      {cues.length > 0 && (
        <div
          className={cn("flex max-w-(--caption-max-width) flex-col gap-[0.15em]", justify, style.backgroundMode === "block" && "rounded-[0.25em] bg-(--caption-background) px-[0.6em] py-[0.3em]")}
          style={{
            fontFamily: "var(--caption-font)",
            fontWeight: "var(--caption-weight)" as unknown as number,
            fontSize: "max(13px, calc(var(--caption-scale) * (2.1cqw + 5px)))",
            lineHeight: "var(--caption-line-height)",
            letterSpacing: "var(--caption-letter-spacing)",
            textAlign: style.textAlign,
            color: "var(--caption-text)",
            textShadow: "var(--caption-shadow)",
            WebkitTextStroke: style.outlineWidth > 0 ? "calc(var(--caption-outline-width) * 2) var(--caption-outline)" : undefined,
            paintOrder: "stroke fill",
          }}
        >
          {cues.map(cue => (
            <CueLines key={cue.id} cue={cue} style={style} />
          ))}
        </div>
      )}
    </div>
  )
})

function CueLines({ cue, style }: { cue: Cue; style: CaptionStyle }) {
  const lines = cue.text.split("\n")
  const lineClass = cn(style.backgroundMode === "line" && "rounded-[0.15em] bg-(--caption-background) px-[0.35em] py-[0.05em] [box-decoration-break:clone]")

  if (cue.kind === "effect") {
    return <p className="m-0"><span className={lineClass} style={{ color: "var(--caption-effect)" }}>[{cue.text.replace(/\n/g, " ")}]</span></p>
  }
  if (cue.kind === "music") {
    return <p className="m-0"><span className={lineClass} style={{ color: "var(--caption-music)" }}>♪ {cue.text.replace(/\n/g, " ")} ♪</span></p>
  }
  return (
    <p className="m-0">
      {lines.map((line, index) => (
        <span key={index} className="block">
          <span className={lineClass}>
            {index === 0 && cue.speaker && style.showSpeaker && (
              <span style={{ color: speakerColor(style, cue.speaker) }}>[{cue.speaker}] </span>
            )}
            {line}
          </span>
        </span>
      ))}
    </p>
  )
}
