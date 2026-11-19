"use client"

import { Eraser, Wand2 } from "lucide-react"
import { ColorPicker } from "@/components/color/color-picker"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { DEFAULT_SEED } from "@/lib/theme/schema"
import { TOKEN_META, type TokenKey } from "@/lib/theme/tokens"
import { editActions, useEditingTheme } from "./use-appearance"

/** Starting points only — any color can be chosen with the picker. */
const QUICK_SEEDS = [
  { hex: "#6d4fe0", name: "바이올렛" },
  { hex: "#2563eb", name: "블루" },
  { hex: "#0891b2", name: "시안" },
  { hex: "#0f9f6e", name: "에메랄드" },
  { hex: "#65a30d", name: "라임" },
  { hex: "#d97706", name: "앰버" },
  { hex: "#e11d48", name: "로즈" },
  { hex: "#db2777", name: "핑크" },
  { hex: "#64748b", name: "슬레이트" },
  { hex: "#a16207", name: "브론즈" },
]

const PREVIEW_KEYS: TokenKey[] = ["background", "card", "sidebar", "primary", "primaryHover", "secondary", "accent", "link", "ring", "border", "foreground", "mutedForeground", "timeline", "progress"]

export function SeedEditor() {
  const { theme, mode, tokens } = useEditingTheme()
  const overrideCount = Object.keys(theme.overrides[mode]).length

  return (
    <div className="grid gap-6 @4xl:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2"><Wand2 className="size-4 text-link" aria-hidden /> 대표 색상</CardTitle>
          <CardDescription>색상 하나를 고르면 배경, 버튼, 포커스, 타임라인까지 어울리는 팔레트를 만들어요. 버튼 글자 대비는 자동으로 4.5:1 이상을 유지해요.</CardDescription>
        </CardHeader>
        <CardContent>
          <ColorPicker className="mx-auto max-w-md" label="대표 색상" value={theme.seed} onChange={(hex, meta) => editActions.setSeed(hex, meta)} resetValue={DEFAULT_SEED} resetLabel="기본 바이올렛으로" />
        </CardContent>
      </Card>

      <div className="flex min-w-0 flex-col gap-6">
        <Card>
          <CardHeader>
            <CardTitle>빠른 시작 색상</CardTitle>
            <CardDescription>추천 출발점이에요. 선택한 뒤 대표 색상 선택기에서 원하는 만큼 세밀하게 조정할 수 있어요.</CardDescription>
          </CardHeader>
          <CardContent className="@container">
            <ul className="grid grid-cols-5 gap-2 @xl:grid-cols-10" aria-label="빠른 시작 색상">
              {QUICK_SEEDS.map(seed => (
                <li key={seed.hex}>
                  <button
                    type="button"
                    aria-label={`${seed.name} ${seed.hex}로 팔레트 생성`}
                    aria-pressed={theme.seed === seed.hex}
                    title={seed.name}
                    className="aspect-square w-full rounded-xl border border-border shadow-soft transition-transform hover:-translate-y-0.5 aria-pressed:outline-2 aria-pressed:outline-offset-2 aria-pressed:outline-foreground motion-reduce:hover:translate-y-0"
                    style={{ backgroundColor: seed.hex }}
                    onClick={() => { editActions.setSeed(seed.hex) }}
                  />
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>생성된 팔레트</CardTitle>
            <CardDescription>{mode === "dark" ? "다크" : "라이트"} 모드 기준이에요. 고급 설정에서 직접 바꾼 항목은 ‘직접 설정’으로 표시돼요.</CardDescription>
          </CardHeader>
          <CardContent className="@container flex flex-col gap-4">
            <ul className="grid grid-cols-1 gap-2 @sm:grid-cols-2 @xl:grid-cols-3 @3xl:grid-cols-4">
              {PREVIEW_KEYS.map(key => (
                <li key={key} className="flex items-center gap-2.5 rounded-lg border border-border bg-surface p-2">
                  <span className="size-8 shrink-0 rounded-md border border-border" style={{ backgroundColor: tokens[key] }} aria-hidden />
                  <span className="min-w-0">
                    <span className="block truncate text-xs font-medium">{TOKEN_META[key].label}</span>
                    <span className="block font-mono text-[11px] text-muted-foreground uppercase">
                      {tokens[key]}{theme.overrides[mode][key] ? " · 직접 설정" : ""}
                    </span>
                  </span>
                </li>
              ))}
            </ul>
            {overrideCount > 0 && (
              <div className="flex flex-col gap-2 rounded-lg border border-border bg-surface p-3 text-sm sm:flex-row sm:items-center sm:justify-between">
                <p>직접 설정한 색상 {overrideCount}개가 자동 생성 값보다 우선 적용되고 있어요.</p>
                <Button variant="outline" size="sm" onClick={() => editActions.clearOverrides(mode)}>
                  <Eraser aria-hidden /> 직접 설정 모두 해제
                </Button>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
