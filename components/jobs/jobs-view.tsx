"use client"

import Link from "next/link"
import { useState } from "react"
import { AlertCircle, CheckCircle2, CircleOff, Clock3, Eye, Loader2, RotateCw, Sparkles, X, XCircle } from "lucide-react"
import { toast } from "sonner"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { JOB_FLOW, featureLabels, formatSeconds, isActiveJob, jobGroup, jobProgressLabel, sortJobs, summarizeJobs } from "@/lib/ai/jobs"
import { JOB_STATUS_LABEL, type CaptionJob, type CaptionJobStatus } from "@/lib/ai/types"
import { useCaptionJobs } from "@/lib/ai/use-caption-jobs"
import { cn } from "@/lib/utils"

export function JobsView() {
  const { state, retry, service, signedIn, cancelJob, retryJob } = useCaptionJobs()

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-8 px-4 pt-4 pb-28 sm:px-6 lg:px-8 lg:pb-12">
      <header>
        <p className="text-xs font-semibold tracking-[0.14em] text-link uppercase">AI Jobs</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">AI 작업 상태</h1>
        <p className="mt-1 text-sm text-muted-foreground">AI 자막 요청의 진행 상황을 확인해요.</p>
      </header>

      <ConnectionCard connected={service?.available ?? false} name={service?.provider ?? ""} signedIn={signedIn} />

      <section aria-labelledby="jobs-heading" aria-busy={state.status === "loading"} className="flex flex-col gap-3">
        <h2 id="jobs-heading" className="text-lg font-semibold">내 작업</h2>
        {state.status === "loading" && (
          <div className="flex flex-col gap-3" aria-label="작업 목록 불러오는 중">
            <Skeleton className="h-24 rounded-2xl" />
            <Skeleton className="h-24 rounded-2xl" />
          </div>
        )}
        {state.status === "not-connected" && (
          <EmptyState icon={<CircleOff aria-hidden />} title="표시할 작업이 없어요" description="로그인하면 계정에서 요청한 AI 작업이 여기에 표시돼요." action={<Button variant="outline" nativeButton={false} render={<Link href="/login" />}>로그인</Button>} />
        )}
        {state.status === "error" && (
          <div role="alert" className="flex flex-col items-start gap-3 rounded-2xl border border-destructive/40 bg-destructive/5 p-5 sm:flex-row sm:items-center">
            <AlertCircle className="size-5 shrink-0 text-destructive" aria-hidden />
            <div className="flex-1">
              <p className="font-medium">작업 목록을 불러오지 못했어요</p>
              <p className="text-sm text-muted-foreground">{state.message}</p>
            </div>
            <Button variant="outline" onClick={retry}><RotateCw aria-hidden /> 다시 시도</Button>
          </div>
        )}
        {state.status === "ready" && (state.jobs.length === 0 ? (
          <EmptyState icon={<Sparkles aria-hidden />} title="아직 요청한 작업이 없어요" description="스튜디오에서 AI 자막 생성을 요청해 보세요." action={<Button nativeButton={false} render={<Link href="/studio" />}>스튜디오로 가기</Button>} />
        ) : (
          <JobList jobs={state.jobs} onCancel={cancelJob} onRetry={retryJob} />
        ))}
      </section>

      <section aria-labelledby="flow-heading" className="flex flex-col gap-3">
        <div>
          <h2 id="flow-heading" className="text-lg font-semibold">작업 진행 순서</h2>
          <p className="text-sm text-muted-foreground">AI 결과는 검토 후에만 자막에 반영돼요.</p>
        </div>
        <ol className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {JOB_FLOW.map((step, index) => (
            <li key={step.status} className="flex items-start gap-3 rounded-xl border border-border bg-card p-3">
              <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-accent text-xs font-semibold text-accent-foreground tabular-nums" aria-hidden>{index + 1}</span>
              <span className="min-w-0">
                <span className="flex items-center gap-1.5 text-sm font-medium"><StatusIcon status={step.status} />{JOB_STATUS_LABEL[step.status]}</span>
                <span className="block text-xs text-muted-foreground">{step.description}</span>
              </span>
            </li>
          ))}
        </ol>
        <p className="text-xs text-muted-foreground">실패하거나 취소된 작업은 사용량에 포함되지 않도록 서버에서 확인해요.</p>
      </section>
    </div>
  )
}

function ConnectionCard({ connected, name, signedIn }: { connected: boolean; name: string; signedIn: boolean }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          {connected ? <CheckCircle2 className="size-4 text-link" aria-hidden /> : <CircleOff className="size-4 text-muted-foreground" aria-hidden />}
          AI 자막 서비스
          <Badge variant={connected ? "default" : "outline"}>{connected ? "연결됨" : "준비 중"}</Badge>
        </CardTitle>
        <CardDescription>{connected ? `${name}에 연결돼 있어요.` : signedIn ? "음성 인식 모델이 아직 준비 중이라 요청할 수 없어요. 업로드와 작업 관리는 미리 준비돼 있어요." : "음성 인식 서버가 아직 연결되지 않아 요청할 수 없어요."}</CardDescription>
      </CardHeader>
      {!connected && (
        <CardContent className="flex flex-wrap gap-2">
          <Button variant="outline" nativeButton={false} render={<Link href="/studio" />}>직접 자막 만들기</Button>
          <Button variant="ghost" nativeButton={false} render={<Link href="/watch" />}>자막 파일로 감상하기</Button>
        </CardContent>
      )}
    </Card>
  )
}

type JobAction = (id: string) => Promise<string | null>

function JobList({ jobs, onCancel, onRetry }: { jobs: CaptionJob[]; onCancel: JobAction; onRetry: JobAction }) {
  const counts = summarizeJobs(jobs)
  return (
    <>
      <p className="text-sm text-muted-foreground" aria-live="polite">
        진행 중 <strong className="text-foreground tabular-nums">{counts.active}</strong> · 검토 필요 <strong className="text-foreground tabular-nums">{counts.review}</strong> · 종료 <strong className="text-foreground tabular-nums">{counts.done}</strong>
      </p>
      <ul className="flex flex-col gap-3">
        {sortJobs(jobs).map(job => <JobRow key={job.id} job={job} onCancel={onCancel} onRetry={onRetry} />)}
      </ul>
    </>
  )
}

function JobRow({ job, onCancel, onRetry }: { job: CaptionJob; onCancel: JobAction; onRetry: JobAction }) {
  const group = jobGroup(job.status)
  const [busy, setBusy] = useState(false)
  const run = async (action: JobAction, done: string) => {
    setBusy(true)
    const error = await action(job.id)
    setBusy(false)
    if (error) toast.error(error)
    else toast.success(done)
  }
  const canRetry = (job.status === "failed" || job.status === "canceled") && (job.attempts ?? 0) < (job.maxAttempts ?? 1)
  const measurable = (job.status === "uploading" || job.status === "processing") && typeof job.progress === "number"
  return (
    <li className={cn("flex flex-col gap-3 rounded-2xl border bg-card p-4", group === "review" ? "border-ring" : "border-border")}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 font-medium"><StatusIcon status={job.status} />{jobProgressLabel(job)}</p>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {featureLabels(job).join(" · ")} · {job.sourceLanguage}{job.targetLanguages.length ? ` → ${job.targetLanguages.join(", ")}` : ""}
          </p>
        </div>
        <span className="text-xs text-muted-foreground">{new Date(job.createdAt).toLocaleString("ko-KR", { dateStyle: "medium", timeStyle: "short" })}</span>
      </div>
      {measurable && (
        <div role="progressbar" aria-label="작업 진행률" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((job.progress ?? 0) * 100)} className="h-1.5 overflow-hidden rounded-full bg-muted">
          <div className="h-full rounded-full bg-progress transition-[width]" style={{ width: `${Math.round((job.progress ?? 0) * 100)}%` }} />
        </div>
      )}
      {job.error && <p className="flex items-start gap-1.5 text-sm text-destructive"><AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden />{job.error.message}</p>}
      <div className="flex flex-wrap items-center gap-2">
        {job.status === "needs-review" && <Button size="sm" nativeButton={false} render={<Link href={`/studio/${job.projectId}`} />}><Eye aria-hidden /> 검토하기</Button>}
        <Button size="sm" variant="ghost" nativeButton={false} render={<Link href={`/studio/${job.projectId}`} />}>프로젝트 열기</Button>
        {isActiveJob(job) && <Button size="sm" variant="outline" disabled={busy} onClick={() => void run(onCancel, "작업을 취소했어요.")}><X aria-hidden /> 취소</Button>}
        {canRetry && <Button size="sm" variant="outline" disabled={busy} onClick={() => void run(onRetry, "작업을 다시 요청했어요.")}><RotateCw aria-hidden /> 다시 시도</Button>}
        {typeof job.billedSeconds === "number" && <span className="ml-auto text-xs text-muted-foreground tabular-nums">사용량 {formatSeconds(job.billedSeconds)}</span>}
      </div>
    </li>
  )
}

function StatusIcon({ status }: { status: CaptionJobStatus }) {
  const className = "size-4 shrink-0"
  if (status === "completed") return <CheckCircle2 className={cn(className, "text-link")} aria-hidden />
  if (status === "failed") return <XCircle className={cn(className, "text-destructive")} aria-hidden />
  if (status === "canceled") return <CircleOff className={cn(className, "text-muted-foreground")} aria-hidden />
  if (status === "needs-review") return <Eye className={cn(className, "text-link")} aria-hidden />
  if (status === "uploading" || status === "processing") return <Loader2 className={cn(className, "text-link motion-safe:animate-spin")} aria-hidden />
  return <Clock3 className={cn(className, "text-muted-foreground")} aria-hidden />
}

function EmptyState({ icon, title, description, action }: { icon: React.ReactNode; title: string; description: string; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-2xl border border-dashed border-border p-8 text-center">
      <span className="flex size-10 items-center justify-center rounded-full bg-accent text-accent-foreground [&_svg]:size-5">{icon}</span>
      <p className="font-medium">{title}</p>
      <p className="text-sm text-muted-foreground">{description}</p>
      {action && <div className="mt-2">{action}</div>}
    </div>
  )
}
