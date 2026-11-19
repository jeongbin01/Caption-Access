"use client"

import { useEffect } from "react"
import { toast } from "sonner"
import { captionActions, captionStore } from "@/lib/captions/store"
import { STORAGE_KEYS } from "@/lib/storage/local"
import { themeActions, themeStore } from "@/lib/theme/store"

/**
 * Hydrates the theme store, keeps it in sync with the OS color scheme and other
 * tabs, and surfaces storage problems. Renders nothing.
 */
export function ThemeRuntime() {
  useEffect(() => {
    themeActions.hydrate()
    captionActions.hydrate()
    if (captionStore.getState().corrupt) {
      toast.warning("저장된 자막 스타일 일부를 읽을 수 없어 복원했어요.", { description: "읽을 수 없는 스타일은 목록에서 제외했어요." })
      captionActions.acknowledgeCorrupt()
    }

    const issues = themeStore.getState().storageIssues
    if (issues.includes("corrupt")) {
      toast.warning("저장된 외관 설정 일부를 읽을 수 없어 기본값으로 복원했어요.", { description: "손상된 데이터는 브라우저에 백업해 두었어요." })
    } else if (issues.includes("unavailable")) {
      toast.info("이 브라우저에서는 설정을 저장할 수 없어요.", { description: "개인정보 보호 모드에서는 새로고침하면 설정이 초기화될 수 있어요." })
    }
    if (issues.length) themeActions.dismissStorageIssues()

    const media = window.matchMedia("(prefers-color-scheme: light)")
    const onScheme = () => themeActions.setSystemMode(media.matches ? "light" : "dark")
    media.addEventListener("change", onScheme)

    const watched = new Set<string>([STORAGE_KEYS.ui, STORAGE_KEYS.themes, STORAGE_KEYS.palettes])
    const onStorage = (event: StorageEvent) => {
      if (event.key === null || watched.has(event.key)) themeActions.syncFromStorage()
      if (event.key === null || event.key === STORAGE_KEYS.captionStyles) captionActions.syncFromStorage()
    }
    window.addEventListener("storage", onStorage)

    return () => {
      media.removeEventListener("change", onScheme)
      window.removeEventListener("storage", onStorage)
    }
  }, [])

  return null
}

/**
 * Inline script that paints the last saved theme before React hydrates (prevents a
 * flash of the default colors). Only well-formed `--name: #hex` pairs are applied.
 */
export const THEME_BOOT_SCRIPT = `(function(){try{var c=JSON.parse(localStorage.getItem(${JSON.stringify(STORAGE_KEYS.themeCache)})||"null");if(!c||!c.vars)return;var r=document.documentElement,v=c.vars;for(var k in v){if(/^--[a-z0-9-]+$/.test(k)&&/^#[0-9a-f]{6}$/i.test(v[k]))r.style.setProperty(k,v[k])}if(c.mode==="light"||c.mode==="dark"){r.classList.toggle("dark",c.mode==="dark");r.classList.toggle("light",c.mode==="light");r.style.colorScheme=c.mode}}catch(e){}})();`
