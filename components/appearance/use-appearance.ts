"use client"

import { useMemo } from "react"
import type { ColorChangeMeta } from "@/components/color/color-picker"
import { checkContrast } from "@/lib/theme/palette"
import type { ThemeDefinition } from "@/lib/theme/schema"
import { useThemeStore } from "@/lib/theme/hooks"
import { activeTheme, computeTokens, displayedTheme, resolveMode, themeActions } from "@/lib/theme/store"
import type { TokenKey } from "@/lib/theme/tokens"

const sameTheme = (a: ThemeDefinition, b: ThemeDefinition) =>
  a.seed === b.seed && a.autoContrast === b.autoContrast && a.name === b.name && JSON.stringify(a.overrides) === JSON.stringify(b.overrides)

/** The theme being edited, the mode being edited, and derived tokens/contrast. */
export function useEditingTheme() {
  const theme = useThemeStore(displayedTheme)
  const mode = useThemeStore(resolveMode)
  const derived = useMemo(() => {
    const computed = computeTokens(theme, mode)
    return { ...computed, results: checkContrast(computed.tokens), baseResults: checkContrast(computed.base) }
  }, [theme, mode])
  return { theme, mode, ...derived }
}

export function useIsDirty() {
  return useThemeStore(s => (s.draft ? !sameTheme(s.draft, activeTheme(s)) : false))
}

export const editActions = {
  setSeed(hex: string, meta: ColorChangeMeta = { transient: false }) {
    themeActions.updateDraft(theme => ({ ...theme, seed: hex }), { coalesce: meta.transient })
  },
  setOverride(mode: "dark" | "light", key: TokenKey, hex: string | null, meta: ColorChangeMeta = { transient: false }) {
    themeActions.updateDraft(
      theme => {
        const current = { ...theme.overrides[mode] }
        if (hex) current[key] = hex
        else delete current[key]
        return { ...theme, overrides: { ...theme.overrides, [mode]: current } }
      },
      { coalesce: meta.transient },
    )
  },
  clearOverrides(mode: "dark" | "light") {
    themeActions.updateDraft(theme => ({ ...theme, overrides: { ...theme.overrides, [mode]: {} } }))
  },
  setAutoContrast(enabled: boolean) {
    themeActions.updateDraft(theme => ({ ...theme, autoContrast: enabled }))
  },
}
