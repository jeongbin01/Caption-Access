"use client"

import { useId } from "react"
import { ShieldCheck, Sparkles } from "lucide-react"
import { ContrastBadge } from "@/components/color/contrast-badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Switch } from "@/components/ui/switch"
import { formatRatio } from "@/lib/color/contrast"
import { TOKEN_META } from "@/lib/theme/tokens"
import { editActions, useEditingTheme } from "./use-appearance"

export function ContrastPanel() {
  const { theme, mode, tokens, results, baseResults, adjusted } = useEditingTheme()
  const switchId = useId()
  const failing = results.filter(result => !result.pass)
  const baseFailing = baseResults.filter(result => !result.pass)
  const sorted = [...results].sort((a, b) => Number(a.pass) - Number(b.pass) || a.ratio / a.required - b.ratio / b.required)

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><ShieldCheck className="size-4 text-link" aria-hidden /> 접근성 대비 검사</CardTitle>
        <CardDescription>
          WCAG 2.2 AA · 텍스트 4.5:1, UI 요소 3:1
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <p role="status" aria-live="polite" className="rounded-lg border border-border bg-surface px-3 py-2 text-sm">
          {failing.length === 0
            ? `${results.length}개 조합 모두 기준을 통과해요.`
            : `${results.length}개 조합 중 ${failing.length}개가 기준보다 낮아요.`}
          {theme.autoContrast && adjusted.length > 0 && ` 자동 보정으로 ${adjusted.length}개 색상을 화면에만 조정하고 있어요.`}
        </p>

        <div className="flex items-start justify-between gap-4 rounded-lg border border-border p-3">
          <div className="min-w-0">
            <label htmlFor={switchId} className="flex items-center gap-1.5 text-sm font-medium">
              <Sparkles className="size-4" aria-hidden /> 자동 대비 보정
            </label>
            <p id={`${switchId}-desc`} className="mt-1 text-xs text-muted-foreground">
              원본은 그대로 두고 화면에서만 보정해요.
            </p>
          </div>
          <Switch id={switchId} aria-describedby={`${switchId}-desc`} checked={theme.autoContrast} onCheckedChange={checked => editActions.setAutoContrast(checked)} />
        </div>

        <ul className="flex flex-col gap-2">
          {sorted.map(result => {
            const original = baseResults.find(item => item.id === result.id)!
            const corrected = !original.pass && result.pass
            return (
              <li key={result.id} className="flex flex-col gap-2 rounded-lg border border-border p-3 sm:flex-row sm:items-center">
                <span
                  aria-hidden
                  className="flex h-10 w-full shrink-0 items-center justify-center rounded-md border border-border text-sm font-semibold sm:w-20"
                  style={{ backgroundColor: tokens[result.bg], color: tokens[result.fg] }}
                >
                  {/* UI pairs (3:1) are drawn as a shape, text pairs (4.5:1) as text — the sample matches what is measured. */}
                  {result.required < 4.5 ? <span className="h-1.5 w-12 rounded-full bg-current" /> : "가 Aa"}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium">{result.label}</p>
                  {corrected && (
                    <p className="text-xs text-muted-foreground">원본 {formatRatio(original.ratio)} → 자동 보정 {formatRatio(result.ratio)}</p>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <ContrastBadge ratio={result.ratio} required={result.required} />
                  {!result.pass && result.suggestion && (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => editActions.setOverride(mode, result.fg, result.suggestion)}
                      aria-label={`${TOKEN_META[result.fg].label}을 추천 색 ${result.suggestion}로 변경`}
                    >
                      <span className="size-3.5 rounded-sm border border-border" style={{ backgroundColor: result.suggestion }} aria-hidden />
                      추천 색 적용
                    </Button>
                  )}
                </div>
              </li>
            )
          })}
        </ul>
        {baseFailing.length > 0 && !theme.autoContrast && (
          <p className="text-xs text-muted-foreground">추천 색은 같은 계열에서 기준을 넘는 가장 가까운 색이에요.</p>
        )}
      </CardContent>
    </Card>
  )
}
