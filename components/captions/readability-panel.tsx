"use client"

import { CircleAlert, CircleCheck, ShieldCheck } from "lucide-react"
import { ContrastBadge } from "@/components/color/contrast-badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { checkCaptionReadability, minimumBackgroundOpacity, type ReadabilityResult } from "@/lib/captions/readability"
import { captionActions, useCaptionStore } from "@/lib/captions/store"
import type { CaptionStyle } from "@/lib/captions/style"

function applySuggestion(style: CaptionStyle, result: ReadabilityResult) {
  if (!result.suggestion) return
  if (result.key.startsWith("speaker:")) {
    const name = result.key.slice("speaker:".length)
    captionActions.update({ speakerColors: style.speakerColors.map(entry => (entry.name === name ? { ...entry, color: result.suggestion! } : entry)) })
  } else {
    captionActions.update({ [result.key]: result.suggestion } as Partial<CaptionStyle>)
  }
}

export function ReadabilityPanel() {
  const style = useCaptionStore(s => s.current)
  const results = checkCaptionReadability(style)
  const failing = results.filter(result => !result.pass && !result.supportedByOutline)
  const minimumOpacity = failing.length ? minimumBackgroundOpacity(style) : null

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><ShieldCheck className="size-4 text-link" aria-hidden /> 자막 가독성 검사</CardTitle>
        <CardDescription>반투명 배경은 영상과 섞여 보이기 때문에 어두운 장면·중간 밝기·밝은 장면을 모두 계산해 가장 어려운 경우를 보여 줘요. 기준은 4.5:1이에요.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <p role="status" aria-live="polite" className="flex items-start gap-2 rounded-lg border border-border bg-surface px-3 py-2 text-sm">
          {failing.length === 0 ? <CircleCheck className="mt-0.5 size-4 shrink-0" aria-hidden /> : <CircleAlert className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />}
          <span>
            {failing.length === 0
              ? "모든 자막 색상이 어떤 장면에서도 잘 보여요."
              : `${failing.length}개 색상이 일부 장면에서 잘 보이지 않을 수 있어요.`}
          </span>
        </p>

        {minimumOpacity !== null && (
          <div className="flex flex-col gap-2 rounded-lg border border-border p-3 text-sm sm:flex-row sm:items-center sm:justify-between">
            <p>배경 불투명도를 <strong>{Math.round(minimumOpacity * 100)}%</strong>로 올리면 모든 색상이 기준을 통과해요.</p>
            <Button size="sm" variant="outline" onClick={() => captionActions.update({ backgroundOpacity: minimumOpacity })}>불투명도 올리기</Button>
          </div>
        )}

        <ul className="flex flex-col gap-2">
          {results.map(result => (
            <li key={result.id} className="flex flex-wrap items-center gap-3 rounded-lg border border-border p-3">
              <span className="size-5 shrink-0 rounded border border-border" style={{ backgroundColor: result.color }} aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium">{result.label}</p>
                <p className="text-xs text-muted-foreground">
                  가장 어려운 경우: {result.worstBackdrop}
                  {result.supportedByOutline && " · 외곽선/그림자가 글자 경계를 보완하고 있어요"}
                </p>
              </div>
              <ContrastBadge ratio={result.worstRatio} required={4.5} />
              {!result.pass && result.suggestion && (
                <Button size="sm" variant="outline" aria-label={`${result.label}을 추천 색 ${result.suggestion}로 변경`} onClick={() => applySuggestion(style, result)}>
                  <span className="size-3.5 rounded-sm border border-border" style={{ backgroundColor: result.suggestion }} aria-hidden />
                  추천 색 적용
                </Button>
              )}
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}
