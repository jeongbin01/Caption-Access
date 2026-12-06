"use client"

import Link from "next/link"
import { ArrowRight, Captions, CircleOff, Clapperboard, FileText, Palette, PlayCircle, Sparkles } from "lucide-react"
import { DemoCard, ProjectCard } from "@/components/library/library-view"
import { useLibraryItems, useMounted } from "@/components/library/use-library"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { summarizeJobs } from "@/lib/ai/jobs"
import { useCaptionJobs } from "@/lib/ai/use-caption-jobs"
import { useAuthUser } from "@/lib/auth/use-auth-user"
import { continueWatching, type ProjectLibraryItem } from "@/lib/library/items"

const QUICK_ACTIONS = [
  { href: "/watch", icon: PlayCircle, title: "영상 보기", description: "내 자막 스타일로 감상" },
  { href: "/studio", icon: Clapperboard, title: "자막 만들기", description: "스튜디오에서 편집" },
  { href: "/settings/captions", icon: Captions, title: "자막 설정", description: "글꼴·크기·배경" },
  { href: "/settings/appearance", icon: Palette, title: "외관 설정", description: "나만의 테마 색" },
]

export function DashboardView() {
  const mounted = useMounted()
  const session = useAuthUser()
  // Signed-in users are greeted by name; no name while the session is still being checked.
  const greeting = session.status === "signed-in" ? `반가워요, ${session.user.name}님` : session.status === "guest" ? "반가워요, 게스트님" : "반가워요"
  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-8 px-4 pt-4 pb-28 sm:px-6 lg:px-8 lg:pb-12">
      <header>
        <p className="text-xs font-semibold tracking-[0.14em] text-link uppercase">Dashboard</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">{greeting}</h1>
        <p className="mt-1 text-sm text-muted-foreground">보던 영상과 작업을 이어서 해 보세요.</p>
      </header>

      <nav aria-label="바로 가기">
        <ul className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {QUICK_ACTIONS.map(action => {
            const Icon = action.icon
            return (
              <li key={action.href}>
                <Link href={action.href} className="flex h-full items-center gap-3 rounded-2xl border border-border bg-card p-3 transition-colors hover:border-ring sm:p-4">
                  <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-accent text-accent-foreground" aria-hidden><Icon className="size-5" /></span>
                  <span className="min-w-0">
                    <span className="block text-sm font-medium">{action.title}</span>
                    <span className="hidden truncate text-xs text-muted-foreground sm:block">{action.description}</span>
                  </span>
                </Link>
              </li>
            )
          })}
        </ul>
      </nav>

      {mounted ? <DashboardContent /> : <Skeleton className="h-96 rounded-2xl" />}
    </div>
  )
}

function DashboardContent() {
  const { items } = useLibraryItems()
  if (!items) return <Skeleton className="h-96 rounded-2xl" aria-label="불러오는 중" />
  const resume = continueWatching(items)
  const projects = items.filter((i): i is ProjectLibraryItem => i.kind === "project").sort((a, b) => b.updatedAt - a.updatedAt)
  const cueTotal = projects.reduce((sum, p) => sum + p.cueCount, 0)

  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="flex min-w-0 flex-col gap-8">
        <Section id="resume" title="이어보기" href="/library" linkLabel="라이브러리">
          {resume.length ? (
            <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {resume.map(item => <li key={item.id} className="flex"><DemoCard item={item} /></li>)}
            </ul>
          ) : (
            <Empty text="보던 영상이 없어요." action={<Button variant="outline" size="sm" nativeButton={false} render={<Link href="/watch" />}>영상 고르기</Button>} />
          )}
        </Section>

        <Section id="recent" title="최근 프로젝트" href="/library" linkLabel="전체 보기">
          {projects.length ? (
            <ul className="grid gap-3 md:grid-cols-2">
              {projects.slice(0, 4).map(item => <li key={item.id} className="flex"><ProjectCard item={item} /></li>)}
            </ul>
          ) : (
            <Empty text="아직 자막 프로젝트가 없어요." action={<Button size="sm" nativeButton={false} render={<Link href="/studio" />}>새 프로젝트</Button>} />
          )}
        </Section>
      </div>

      <aside className="flex flex-col gap-4" aria-label="상태 요약">
        <AiStatusCard />
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base"><FileText className="size-4 text-link" aria-hidden /> 내 작업</CardTitle>
            <CardDescription>이 브라우저에 저장된 내용이에요.</CardDescription>
          </CardHeader>
          <CardContent>
            <dl className="grid grid-cols-2 gap-3">
              <Stat label="자막 프로젝트" value={projects.length} />
              <Stat label="자막 줄" value={cueTotal} />
            </dl>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center gap-2 text-base">요금제 <Badge variant="outline">미연결</Badge></CardTitle>
            <CardDescription>결제와 사용량은 계정 연결 후 표시돼요.</CardDescription>
          </CardHeader>
        </Card>
      </aside>
    </div>
  )
}

function AiStatusCard() {
  const { state, service } = useCaptionJobs()
  const connected = service?.available ?? false
  const counts = state.status === "ready" ? summarizeJobs(state.jobs) : null
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          {connected ? <Sparkles className="size-4 text-link" aria-hidden /> : <CircleOff className="size-4 text-muted-foreground" aria-hidden />}
          AI 작업
          <Badge variant={connected ? "default" : "outline"}>{connected ? "연결됨" : "준비 중"}</Badge>
        </CardTitle>
        <CardDescription>
          {state.status === "not-connected" && "로그인하면 AI 작업 상태를 볼 수 있어요."}
          {state.status === "loading" && "작업을 불러오는 중이에요."}
          {state.status === "error" && "작업 목록을 불러오지 못했어요."}
          {counts && `진행 중 ${counts.active} · 검토 필요 ${counts.review}`}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <Button variant="outline" size="sm" className="w-full" nativeButton={false} render={<Link href="/jobs" />}>작업 상태 보기 <ArrowRight aria-hidden /></Button>
      </CardContent>
    </Card>
  )
}

function Section({ id, title, href, linkLabel, children }: { id: string; title: string; href: string; linkLabel: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={`${id}-heading`} className="flex flex-col gap-3">
      <div className="flex items-end justify-between gap-3">
        <h2 id={`${id}-heading`} className="text-lg font-semibold">{title}</h2>
        <Link href={href} className="flex min-h-8 items-center gap-1 rounded text-sm text-link hover:underline">{linkLabel} <ArrowRight className="size-3.5" aria-hidden /></Link>
      </div>
      {children}
    </section>
  )
}

function Empty({ text, action }: { text: string; action: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-2xl border border-dashed border-border p-6 text-center text-sm text-muted-foreground sm:flex-row sm:justify-between sm:text-left">
      <p>{text}</p>
      {action}
    </div>
  )
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-xl bg-surface p-3">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-xl font-semibold tabular-nums">{value.toLocaleString("ko-KR")}</dd>
    </div>
  )
}
