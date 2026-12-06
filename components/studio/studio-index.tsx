"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useCallback, useEffect, useId, useRef, useState, useSyncExternalStore } from "react"
import { Clapperboard, FilePlus2, FileText, FileVideo2, LockKeyhole, Sparkles, Trash2 } from "lucide-react"
import { toast } from "sonner"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { parseSubtitles } from "@/lib/captions/format"
import { DEMO_MEDIA, findDemoMedia } from "@/lib/demo/media"
import { MAX_SUBTITLE_BYTES, SUBTITLE_ACCEPT } from "@/lib/player/local-media"
import { newCueId } from "@/lib/studio/editor"
import { setPendingMedia } from "@/lib/studio/pending-media"
import { createProject, type ProjectSummary, type StudioProject } from "@/lib/studio/projects"
import { getProjectRepository } from "@/lib/studio/repository"

const noopSubscribe = () => () => {}

export function StudioIndex() {
  const mounted = useSyncExternalStore(noopSubscribe, () => true, () => false)
  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-8 px-4 pt-4 pb-28 sm:px-6 lg:px-8 lg:pb-12">
      <header>
        <p className="text-xs font-semibold tracking-[0.14em] text-link uppercase">AI Caption Studio</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">자막 스튜디오</h1>
        <p className="mt-1 text-sm text-muted-foreground">CC 자막을 만들고 SRT·VTT로 내보내세요.</p>
      </header>
      {mounted ? <StudioHome /> : <Skeleton className="h-96 rounded-2xl" />}
    </div>
  )
}

function StudioHome() {
  const router = useRouter()
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null)
  const refresh = useCallback(() => getProjectRepository().list().then(result => {
    if (result.ok) return setProjects(result.value)
    setProjects([])
    toast.error(result.error.message)
  }), [])
  useEffect(() => {
    let active = true
    getProjectRepository().list().then(result => {
      if (!active) return
      setProjects(result.ok ? result.value : [])
      if (!result.ok) toast.error(result.error.message)
    })
    return () => { active = false }
  }, [])
  const [deleting, setDeleting] = useState<ProjectSummary | null>(null)
  const [demoId, setDemoId] = useState(DEMO_MEDIA[0].id)
  const subRef = useRef<HTMLInputElement>(null)
  const videoRef = useRef<HTMLInputElement>(null)
  const demoSelectId = useId()

  const open = async (project: StudioProject, file?: File) => {
    const demoTitle = project.media.kind === "demo" ? findDemoMedia(project.media.id)?.title : undefined
    const result = await getProjectRepository().save(project, { demoTitle })
    if (!result.ok) return void toast.error(result.error.message)
    if (file) setPendingMedia(project.id, file)
    router.push(`/studio/${project.id}`)
  }

  const removeProject = async (id: string) => {
    const result = await getProjectRepository().remove(id)
    if (!result.ok) return void toast.error(result.error.message)
    await refresh()
    toast.success("프로젝트를 삭제했어요.")
  }

  const fromDemo = (withDraft: boolean) => {
    const media = findDemoMedia(demoId)!
    const cues = withDraft ? media.tracks[0].cues.map(cue => ({ ...cue, id: newCueId() })) : []
    void open(createProject({ title: `${media.title} 자막${withDraft ? " (샘플 초안)" : ""}`, media: { kind: "demo", id: media.id }, cues, language: media.tracks[0].language }))
  }

  const fromSubtitle = async (file?: File) => {
    if (!file) return
    if (file.size > MAX_SUBTITLE_BYTES) return void toast.error("자막 파일이 너무 커요. 5MB 이하의 SRT 또는 VTT 파일을 선택해 주세요.")
    const lower = file.name.toLowerCase()
    const result = parseSubtitles(await file.text(), lower.endsWith(".vtt") ? "vtt" : lower.endsWith(".srt") ? "srt" : undefined)
    if (!result.cues.length) return void toast.error(result.warnings.at(-1) ?? "자막을 읽지 못했어요.")
    if (result.warnings.length) toast.warning(result.warnings[0])
    void open(createProject({ title: file.name.replace(/\.[^.]+$/, ""), media: { kind: "none" }, cues: result.cues }))
  }

  const fromVideo = (file?: File) => {
    if (!file) return
    if (!file.type.startsWith("video/")) return void toast.error("동영상 파일을 선택해 주세요.")
    void open(createProject({ title: file.name.replace(/\.[^.]+$/, ""), media: { kind: "local", name: file.name, size: file.size } }), file)
  }

  return (
    <>
      <section aria-labelledby="new-heading" className="flex flex-col gap-3">
        <h2 id="new-heading" className="text-lg font-semibold">새 프로젝트</h2>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <StartCard icon={<FileVideo2 aria-hidden />} title="내 영상으로 시작" description="업로드 없이 바로 편집해요.">
            <Button className="w-full" onClick={() => videoRef.current?.click()}>영상 선택</Button>
          </StartCard>
          <StartCard icon={<FileText aria-hidden />} title="자막 파일 가져오기" description="화자·효과음을 자동으로 구분해요.">
            <Button variant="outline" className="w-full" onClick={() => subRef.current?.click()}>파일 선택</Button>
          </StartCard>
          <StartCard icon={<Clapperboard aria-hidden />} title="샘플 영상으로 연습" description="샘플 초안으로 체험해요.">
            <Label htmlFor={demoSelectId} className="sr-only">샘플 영상</Label>
            <Select items={DEMO_MEDIA.map(m => ({ value: m.id, label: m.title }))} value={demoId} onValueChange={value => value && setDemoId(value)}>
              <SelectTrigger id={demoSelectId} className="h-9 w-full"><SelectValue /></SelectTrigger>
              <SelectContent>{DEMO_MEDIA.map(m => <SelectItem key={m.id} value={m.id}>{m.title}</SelectItem>)}</SelectContent>
            </Select>
            <div className="grid grid-cols-2 gap-2">
              <Button variant="outline" size="sm" onClick={() => fromDemo(true)}>초안 포함</Button>
              <Button variant="ghost" size="sm" onClick={() => fromDemo(false)}>빈 자막</Button>
            </div>
          </StartCard>
          <StartCard icon={<FilePlus2 aria-hidden />} title="빈 프로젝트" description="자막부터 쓰고 영상은 나중에 연결해요.">
            <Button variant="outline" className="w-full" onClick={() => void open(createProject({ title: "새 자막 프로젝트", media: { kind: "none" } }))}>만들기</Button>
          </StartCard>
        </div>
        <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
          <Sparkles className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          AI 자막 생성은 서버 연결 후 제공돼요.
        </p>
        <input ref={videoRef} type="file" accept="video/*" className="sr-only" tabIndex={-1} aria-hidden onChange={event => { fromVideo(event.target.files?.[0]); event.target.value = "" }} />
        <input ref={subRef} type="file" accept={SUBTITLE_ACCEPT} className="sr-only" tabIndex={-1} aria-hidden onChange={event => { void fromSubtitle(event.target.files?.[0]); event.target.value = "" }} />
      </section>

      <section aria-labelledby="projects-heading" className="flex flex-col gap-3">
        <div className="flex items-end justify-between gap-3">
          <h2 id="projects-heading" className="text-lg font-semibold">내 프로젝트 <span className="text-sm font-normal text-muted-foreground tabular-nums">{projects?.length}</span></h2>
          <p className="flex items-center gap-1 text-xs text-muted-foreground"><LockKeyhole className="size-3.5" aria-hidden /> 이 브라우저에만 저장돼요</p>
        </div>
        {projects === null ? (
          <Skeleton className="h-28 rounded-2xl" aria-label="프로젝트 목록을 불러오는 중" />
        ) : projects.length === 0 ? (
          <p className="rounded-2xl border border-dashed border-border p-8 text-center text-sm text-muted-foreground">아직 프로젝트가 없어요. 위에서 시작 방법을 골라 보세요.</p>
        ) : (
          <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {projects.map(project => (
              <li key={project.id} className="flex items-start gap-3 rounded-2xl border border-border bg-card p-4 transition-colors hover:border-ring">
                <Link href={`/studio/${project.id}`} className="min-w-0 flex-1 rounded-md">
                  <span className="block truncate font-medium">{project.title}</span>
                  <span className="mt-0.5 block truncate text-xs text-muted-foreground">{project.mediaLabel}</span>
                  <span className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                    <Badge variant="secondary">자막 {project.cueCount}개</Badge>
                    {new Date(project.updatedAt).toLocaleString("ko-KR", { dateStyle: "medium", timeStyle: "short" })} 수정
                  </span>
                </Link>
                <Button variant="ghost" size="icon-sm" aria-label={`${project.title} 삭제`} onClick={() => setDeleting(project)}><Trash2 aria-hidden /></Button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <Dialog open={deleting !== null} onOpenChange={value => !value && setDeleting(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>‘{deleting?.title}’ 프로젝트를 삭제할까요?</DialogTitle>
            <DialogDescription>자막 {deleting?.cueCount}개가 이 브라우저에서 영구 삭제돼요. 필요하면 먼저 스튜디오에서 SRT·VTT로 내보내 두세요.</DialogDescription>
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

function StartCard({ icon, title, description, children }: { icon: React.ReactNode; title: string; description: string; children: React.ReactNode }) {
  return (
    <Card className="gap-3">
      <CardHeader>
        <span className="mb-1 flex size-9 items-center justify-center rounded-lg bg-accent text-accent-foreground [&_svg]:size-4.5">{icon}</span>
        <CardTitle className="text-base">{title}</CardTitle>
        <CardDescription className="text-xs">{description}</CardDescription>
      </CardHeader>
      <CardContent className="mt-auto flex flex-col gap-2">{children}</CardContent>
    </Card>
  )
}
