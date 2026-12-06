"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useId, useState } from "react"
import { Clapperboard, FileText, Globe2, LockKeyhole, Play, Plus, Search, Sparkles, Trash2, X } from "lucide-react"
import { toast } from "sonner"
import { SegmentedControl } from "@/components/common/segmented-control"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { findDemoMedia } from "@/lib/demo/media"
import { queryLibrary, type DemoLibraryItem, type LibraryFilter, type LibrarySort, type ProjectLibraryItem } from "@/lib/library/items"
import { newCueId } from "@/lib/studio/editor"
import { createProject } from "@/lib/studio/projects"
import { getProjectRepository } from "@/lib/studio/repository"
import { useLibraryItems, useMounted } from "./use-library"

const SORT_OPTIONS: { value: LibrarySort; label: string }[] = [
  { value: "recent", label: "최근 순" },
  { value: "title", label: "이름 순" },
]

export function LibraryView() {
  const mounted = useMounted()
  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-4 pt-4 pb-28 sm:px-6 lg:px-8 lg:pb-12">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-semibold tracking-[0.14em] text-link uppercase">Library</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">라이브러리</h1>
          <p className="mt-1 text-sm text-muted-foreground">샘플 영상과 내 자막 프로젝트를 한곳에서 관리해요.</p>
        </div>
        <Button nativeButton={false} render={<Link href="/studio" />}><Plus aria-hidden /> 새 프로젝트</Button>
      </header>
      {mounted ? <LibraryContent /> : <Skeleton className="h-96 rounded-2xl" />}
    </div>
  )
}

function LibraryContent() {
  const router = useRouter()
  const { items: loaded, refresh } = useLibraryItems()
  const items = loaded ?? []
  const [filter, setFilter] = useState<LibraryFilter>("all")
  const [search, setSearch] = useState("")
  const [sort, setSort] = useState<LibrarySort>("recent")
  const [deleting, setDeleting] = useState<ProjectLibraryItem | null>(null)
  const searchId = useId()
  const sortId = useId()

  const shown = queryLibrary(items, { filter, search, sort })
  const projectCount = items.filter(i => i.kind === "project").length
  const demoCount = items.length - projectCount

  const removeProject = async (id: string) => {
    const result = await getProjectRepository().remove(id)
    if (!result.ok) return void toast.error(result.error.message)
    await refresh()
    toast.success("프로젝트를 삭제했어요.")
  }

  const editDemo = async (item: DemoLibraryItem) => {
    const media = findDemoMedia(item.id)
    if (!media) return
    const project = createProject({ title: `${media.title} 자막 (샘플 초안)`, media: { kind: "demo", id: media.id }, cues: media.tracks[0].cues.map(cue => ({ ...cue, id: newCueId() })), language: media.tracks[0].language })
    const result = await getProjectRepository().save(project, { demoTitle: media.title })
    if (!result.ok) return void toast.error(result.error.message)
    router.push(`/studio/${project.id}`)
  }

  if (!loaded) return <Skeleton className="h-96 rounded-2xl" aria-label="라이브러리를 불러오는 중" />

  return (
    <>
      <div className="flex flex-col gap-3 lg:flex-row lg:items-end">
        <SegmentedControl
          legend="보기"
          hideLegend
          size="sm"
          className="lg:w-96"
          value={filter}
          onChange={setFilter}
          options={[
            { value: "all", label: `전체 ${items.length}` },
            { value: "project", label: `내 프로젝트 ${projectCount}` },
            { value: "demo", label: `샘플 ${demoCount}` },
          ]}
        />
        <div className="flex flex-1 gap-2 lg:justify-end">
          <div className="relative min-w-0 flex-1 lg:max-w-72">
            <Label htmlFor={searchId} className="sr-only">라이브러리 검색</Label>
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
            <Input id={searchId} type="search" value={search} onChange={e => setSearch(e.target.value)} placeholder="제목, 영상 이름 검색" className="h-10 pr-9 pl-8" />
            {search && (
              <Button variant="ghost" size="icon-sm" className="absolute top-1/2 right-1 -translate-y-1/2" aria-label="검색어 지우기" onClick={() => setSearch("")}><X aria-hidden /></Button>
            )}
          </div>
          <Label htmlFor={sortId} className="sr-only">정렬</Label>
          <Select items={SORT_OPTIONS} value={sort} onValueChange={value => value && setSort(value as LibrarySort)}>
            <SelectTrigger id={sortId} className="h-10 w-28"><SelectValue /></SelectTrigger>
            <SelectContent>{SORT_OPTIONS.map(o => <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>)}</SelectContent>
          </Select>
        </div>
      </div>

      <h2 className="sr-only">라이브러리 항목</h2>
      <p className="sr-only" aria-live="polite">{shown.length}개 항목</p>

      {shown.length === 0 ? (
        <div className="flex flex-col items-center gap-2 rounded-2xl border border-dashed border-border p-10 text-center">
          <p className="font-medium">{search ? `‘${search}’에 맞는 항목이 없어요` : "아직 자막 프로젝트가 없어요"}</p>
          {search ? (
            <Button variant="outline" size="sm" onClick={() => setSearch("")}>검색 지우기</Button>
          ) : (
            <Button size="sm" nativeButton={false} render={<Link href="/studio" />}>스튜디오에서 시작하기</Button>
          )}
        </div>
      ) : (
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {shown.map(item => (
            <li key={`${item.kind}-${item.id}`} className="flex">
              {item.kind === "demo" ? <DemoCard item={item} onEdit={() => void editDemo(item)} /> : <ProjectCard item={item} onDelete={() => setDeleting(item)} />}
            </li>
          ))}
        </ul>
      )}

      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span className="flex items-center gap-1"><LockKeyhole className="size-3.5" aria-hidden /> 이 브라우저에만 저장돼요</span>
        <span className="flex items-center gap-1"><Sparkles className="size-3.5" aria-hidden /> AI 자막 생성은 서버 연결 후 제공돼요</span>
      </div>

      <Dialog open={deleting !== null} onOpenChange={value => !value && setDeleting(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>‘{deleting?.title}’ 프로젝트를 삭제할까요?</DialogTitle>
            <DialogDescription>자막 {deleting?.cueCount}개가 이 브라우저에서 영구 삭제돼요.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>취소</DialogClose>
            <Button variant="destructive" onClick={() => { if (deleting) void removeProject(deleting.id); setDeleting(null) }}>
              <Trash2 aria-hidden /> 삭제
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

export function DemoCard({ item, onEdit }: { item: DemoLibraryItem; onEdit?: () => void }) {
  const percent = Math.round(item.progress * 100)
  return (
    <article className="flex w-full flex-col overflow-hidden rounded-2xl border border-border bg-card transition-colors hover:border-ring">
      <Link href={`/watch/${item.id}`} className="group relative block aspect-video bg-cover bg-center" style={{ backgroundImage: `url('${item.image}')` }} aria-label={`${item.title} ${percent > 0 ? "이어보기" : "재생"}`}>
        <span className="absolute inset-0 bg-gradient-to-t from-black/70 to-transparent" aria-hidden />
        <Badge variant="secondary" className="absolute top-2 left-2">DEMO</Badge>
        <span className="absolute inset-0 flex items-center justify-center opacity-80 transition-opacity group-hover:opacity-100" aria-hidden>
          <span className="flex size-11 items-center justify-center rounded-full bg-primary text-primary-foreground"><Play className="size-4 translate-x-px fill-current" /></span>
        </span>
        <span className="absolute right-2 bottom-2.5 rounded bg-black/70 px-1.5 py-0.5 text-[11px] text-white" aria-hidden>{item.runtimeLabel}</span>
        {percent > 0 && (
          <span className="absolute inset-x-0 bottom-0 h-1 bg-white/25" aria-hidden>
            <span className="block h-full bg-progress" style={{ width: `${percent}%` }} />
          </span>
        )}
      </Link>
      <div className="flex flex-1 flex-col gap-1 p-3">
        <h3 className="font-medium">{item.title}</h3>
        <p className="text-xs text-muted-foreground">{item.subtitle}{percent > 0 && ` · ${percent >= 98 ? "다 봤어요" : `${percent}% 시청`}`}</p>
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><Globe2 className="size-3.5" aria-hidden /> {item.languages.join(" · ")} CC</p>
        {onEdit && (
          <div className="mt-auto pt-2">
            <Button variant="outline" size="sm" onClick={onEdit}><Clapperboard aria-hidden /> 자막 편집해 보기</Button>
          </div>
        )}
      </div>
    </article>
  )
}

export function ProjectCard({ item, onDelete }: { item: ProjectLibraryItem; onDelete?: () => void }) {
  return (
    <article className="flex w-full items-start gap-3 rounded-2xl border border-border bg-card p-4 transition-colors hover:border-ring">
      <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-accent text-accent-foreground" aria-hidden><FileText className="size-5" /></span>
      <Link href={`/studio/${item.id}`} className="min-w-0 flex-1 rounded-md">
        <h3 className="truncate font-medium">{item.title}</h3>
        <span className="mt-0.5 block truncate text-xs text-muted-foreground">{item.subtitle}</span>
        <span className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
          <Badge variant="secondary">자막 {item.cueCount}개</Badge>
          {new Date(item.updatedAt).toLocaleString("ko-KR", { dateStyle: "medium", timeStyle: "short" })} 수정
        </span>
      </Link>
      {onDelete && <Button variant="ghost" size="icon-sm" aria-label={`${item.title} 삭제`} onClick={onDelete}><Trash2 aria-hidden /></Button>}
    </article>
  )
}
