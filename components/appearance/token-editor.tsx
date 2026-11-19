"use client"

import { memo } from "react"
import { RotateCcw } from "lucide-react"
import { ColorPicker } from "@/components/color/color-picker"
import { ContrastBadge } from "@/components/color/contrast-badge"
import { ResponsivePopover } from "@/components/common/responsive-popover"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import type { ContrastResult } from "@/lib/theme/palette"
import { generatePalette } from "@/lib/theme/palette"
import { TOKEN_GROUPS, TOKEN_KEYS, TOKEN_META, type DisplayMode, type TokenKey } from "@/lib/theme/tokens"
import { editActions, useEditingTheme } from "./use-appearance"

export function TokenEditor() {
  const { theme, mode, tokens, results } = useEditingTheme()
  const generated = generatePalette(theme.seed, mode)
  const overrides = theme.overrides[mode]

  return (
    <div className="grid gap-6 @4xl:grid-cols-2">
      {TOKEN_GROUPS.map(group => (
        <Card key={group.id}>
          <CardHeader>
            <CardTitle>{group.label}</CardTitle>
            <CardDescription>{group.description}</CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="flex flex-col divide-y divide-border">
              {TOKEN_KEYS.filter(key => TOKEN_META[key].group === group.id).map(key => (
                <TokenRow
                  key={key}
                  tokenKey={key}
                  mode={mode}
                  value={tokens[key]}
                  original={overrides[key] ?? null}
                  generated={generated[key]}
                  worst={worstResult(results, key)}
                />
              ))}
            </ul>
          </CardContent>
        </Card>
      ))}
    </div>
  )
}

function worstResult(results: ContrastResult[], key: TokenKey) {
  const related = results.filter(result => result.fg === key || result.bg === key)
  if (!related.length) return null
  return related.reduce((worst, result) => (result.ratio / result.required < worst.ratio / worst.required ? result : worst))
}

const TokenRow = memo(function TokenRow({
  tokenKey,
  mode,
  value,
  original,
  generated,
  worst,
}: {
  tokenKey: TokenKey
  mode: DisplayMode
  value: string
  original: string | null
  generated: string
  worst: ContrastResult | null
}) {
  const meta = TOKEN_META[tokenKey]
  const shown = original ?? generated
  const autoAdjusted = value !== shown

  return (
    <li className="flex flex-wrap items-center gap-3 py-3 first:pt-0 last:pb-0">
      <ResponsivePopover
        title={meta.label}
        description={`${mode === "dark" ? "다크" : "라이트"} 모드에서 사용할 색상을 고르세요.`}
        trigger={
          <button
            type="button"
            aria-label={`${meta.label} 색상 편집, 현재 ${shown}`}
            className="size-10 shrink-0 rounded-lg border border-border shadow-soft transition-transform hover:scale-105 motion-reduce:hover:scale-100"
            style={{ backgroundColor: shown }}
          />
        }
      >
        <ColorPicker
          label={meta.label}
          value={shown}
          onChange={(hex, changeMeta) => editActions.setOverride(mode, tokenKey, hex, changeMeta)}
          resetValue={original ? generated : undefined}
          resetLabel="자동 생성 값으로"
        />
      </ResponsivePopover>

      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-sm font-medium">{meta.label}</span>
          <Badge variant={original ? "secondary" : "outline"} className="text-[11px]">{original ? "직접 설정" : "자동"}</Badge>
        </div>
        <p className="mt-0.5 font-mono text-xs text-muted-foreground uppercase">
          {shown}
          {autoAdjusted && <span className="normal-case"> → 보정 {value.toUpperCase()}</span>}
          {meta.hint && <span className="font-sans normal-case"> · {meta.hint}</span>}
        </p>
      </div>

      <div className="flex items-center gap-2">
        {worst && <ContrastBadge ratio={worst.ratio} required={worst.required} />}
        {original && (
          <Button variant="ghost" size="icon-sm" aria-label={`${meta.label} 자동 생성 값으로 되돌리기`} onClick={() => editActions.setOverride(mode, tokenKey, null)}>
            <RotateCcw aria-hidden />
          </Button>
        )}
      </div>
    </li>
  )
})
