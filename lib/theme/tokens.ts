/**
 * UI theme token catalog.
 * Each token is a semantic color the user can override. Tokens map onto
 * shadcn/ui CSS variables (plus app-specific ones) in `toCssVariables`.
 */
import type { ContrastLevel } from "@/lib/color/contrast"

export const TOKEN_KEYS = [
  "background",
  "surface",
  "card",
  "sidebar",
  "header",
  "foreground",
  "mutedForeground",
  "border",
  "input",
  "primary",
  "primaryForeground",
  "primaryHover",
  "primaryActive",
  "secondary",
  "secondaryForeground",
  "accent",
  "accentForeground",
  "link",
  "ring",
  "timeline",
  "progress",
] as const

export type TokenKey = (typeof TOKEN_KEYS)[number]
export type ThemeTokens = Record<TokenKey, string>
export type DisplayMode = "dark" | "light"

export type TokenGroup = "surfaces" | "text" | "actions" | "forms" | "media"

export const TOKEN_GROUPS: { id: TokenGroup; label: string; description: string }[] = [
  { id: "surfaces", label: "배경과 영역", description: "페이지, 카드, 사이드바, 헤더의 바탕색" },
  { id: "text", label: "텍스트", description: "본문과 보조 설명 글자색" },
  { id: "actions", label: "버튼과 강조", description: "기본·보조 버튼, 강조, 링크" },
  { id: "forms", label: "입력과 포커스", description: "입력창, 테두리, 선택 및 포커스 표시" },
  { id: "media", label: "영상 도구", description: "자막 타임라인과 재생 진행률" },
]

export const TOKEN_META: Record<TokenKey, { label: string; group: TokenGroup; hint?: string }> = {
  background: { label: "전체 배경색", group: "surfaces" },
  surface: { label: "보조 영역 배경", group: "surfaces", hint: "섹션 구분, 비활성 영역" },
  card: { label: "카드 배경색", group: "surfaces", hint: "카드, 팝오버, 대화상자" },
  sidebar: { label: "사이드바 배경색", group: "surfaces" },
  header: { label: "헤더 배경색", group: "surfaces" },
  foreground: { label: "기본 텍스트", group: "text" },
  mutedForeground: { label: "보조 텍스트", group: "text" },
  primary: { label: "기본 버튼", group: "actions" },
  primaryForeground: { label: "기본 버튼 텍스트", group: "actions" },
  primaryHover: { label: "버튼 호버", group: "actions" },
  primaryActive: { label: "버튼 눌림", group: "actions" },
  secondary: { label: "보조 버튼", group: "actions" },
  secondaryForeground: { label: "보조 버튼 텍스트", group: "actions" },
  accent: { label: "강조 배경", group: "actions", hint: "선택된 메뉴, 호버 배경" },
  accentForeground: { label: "강조 텍스트", group: "actions" },
  link: { label: "링크 색상", group: "actions" },
  input: { label: "입력창 배경색", group: "forms" },
  border: { label: "테두리 색상", group: "forms" },
  ring: { label: "선택 및 포커스", group: "forms", hint: "키보드 포커스 링, 선택 표시" },
  timeline: { label: "타임라인 색상", group: "media", hint: "자막 구간 블록" },
  progress: { label: "재생 진행률", group: "media" },
}

/** Contrast pairs checked on every change (foreground token on background token). */
export const CONTRAST_CHECKS: { id: string; fg: TokenKey; bg: TokenKey; level: ContrastLevel; label: string }[] = [
  { id: "text-bg", fg: "foreground", bg: "background", level: "text", label: "기본 텍스트 / 전체 배경" },
  { id: "text-card", fg: "foreground", bg: "card", level: "text", label: "기본 텍스트 / 카드" },
  { id: "text-sidebar", fg: "foreground", bg: "sidebar", level: "text", label: "기본 텍스트 / 사이드바" },
  { id: "text-header", fg: "foreground", bg: "header", level: "text", label: "기본 텍스트 / 헤더" },
  { id: "muted-bg", fg: "mutedForeground", bg: "background", level: "text", label: "보조 텍스트 / 전체 배경" },
  { id: "muted-card", fg: "mutedForeground", bg: "card", level: "text", label: "보조 텍스트 / 카드" },
  { id: "muted-surface", fg: "mutedForeground", bg: "surface", level: "text", label: "보조 텍스트 / 보조 영역 (탭, 입력 묶음)" },
  { id: "primary", fg: "primaryForeground", bg: "primary", level: "text", label: "기본 버튼 텍스트 / 기본 버튼" },
  { id: "primary-hover", fg: "primaryForeground", bg: "primaryHover", level: "text", label: "기본 버튼 텍스트 / 버튼 호버" },
  { id: "secondary", fg: "secondaryForeground", bg: "secondary", level: "text", label: "보조 버튼 텍스트 / 보조 버튼" },
  { id: "accent", fg: "accentForeground", bg: "accent", level: "text", label: "강조 텍스트 / 강조 배경" },
  { id: "link-bg", fg: "link", bg: "background", level: "text", label: "링크 / 전체 배경" },
  { id: "link-card", fg: "link", bg: "card", level: "text", label: "링크 / 카드" },
  { id: "text-input", fg: "foreground", bg: "input", level: "text", label: "입력 텍스트 / 입력창" },
  { id: "ring-bg", fg: "ring", bg: "background", level: "ui", label: "포커스 표시 / 전체 배경" },
  { id: "ring-card", fg: "ring", bg: "card", level: "ui", label: "포커스 표시 / 카드" },
  { id: "progress-bg", fg: "progress", bg: "timeline", level: "ui", label: "재생 진행률 / 타임라인" },
]

/** Tokens the auto-contrast layer is allowed to adjust (foreground-like roles only). */
export const ADJUSTABLE_FOREGROUNDS: ReadonlySet<TokenKey> = new Set([
  "foreground",
  "mutedForeground",
  "primaryForeground",
  "secondaryForeground",
  "accentForeground",
  "link",
  "ring",
  "progress",
])
