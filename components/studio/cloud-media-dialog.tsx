"use client"

import { useEffect, useId, useRef, useState } from "react"
import { CloudUpload, FileAudio2, FileVideo2, Loader2, LockKeyhole, Play, RotateCcw, ShieldCheck, Trash2, X } from "lucide-react"
import { toast } from "sonner"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Progress } from "@/components/ui/progress"
import { Skeleton } from "@/components/ui/skeleton"
import type { ConsentType } from "@/lib/api/account"
import { checkUploadFile, daysLeft, MAX_UPLOAD_MB, MEDIA_ACCEPT, MEDIA_RETENTION_DAYS, type Media, type MediaKind } from "@/lib/api/media"
import { account } from "@/lib/api/use-me"
import { UPLOAD_CONSENT_VERSION } from "@/lib/auth/consent"
import { cloudFileName, cloudMedia, cloudMediaStore, useCloudMedia } from "@/lib/studio/cloud-media"

/** Dispatch on window to open this dialog from elsewhere in the studio (e.g. the AI request dialog). */
export const OPEN_CLOUD_MEDIA_EVENT = "caption-access:open-cloud-media"

const CONSENT_FOR: Record<MediaKind, ConsentType> = { audio: "ai_audio_upload", video: "ai_video_upload" }
const CONSENT_CODES = new Set(["consent_required", "consent_outdated"])

export const formatBytes = (bytes: number) =>
  bytes >= 1024 ** 3 ? `${(bytes / 1024 ** 3).toFixed(2)}GB` : bytes >= 1024 ** 2 ? `${(bytes / 1024 ** 2).toFixed(1)}MB` : `${Math.max(1, Math.round(bytes / 1024))}KB`

async function hasUploadConsent(kind: MediaKind) {
  const me = await account.getMe()
  const consent = me.consents[CONSENT_FOR[kind]]
  return Boolean(consent?.granted && consent.document_version === UPLOAD_CONSENT_VERSION)
}

/**
 * Account storage for the open project: upload (with consent, progress, cancel, retry),
 * the list of stored files with their retention, playback and deletion.
 * `localFile` is the video currently played from the user's device, offered as the default upload.
 */
export function CloudMediaDialog({ open, onOpenChange, available, localFile }: { open: boolean; onOpenChange: (open: boolean) => void; available: boolean; localFile: File | null }) {
  const projectId = useCloudMedia(s => s.projectId)
  const items = useCloudMedia(s => s.items)
  const listStatus = useCloudMedia(s => s.listStatus)
  const listError = useCloudMedia(s => s.listError)
  const upload = useCloudMedia(s => (s.upload?.projectId === s.projectId ? s.upload : null))
  const playing = useCloudMedia(s => s.playback?.mediaId ?? null)
  const [consentFor, setConsentFor] = useState<File | null>(null)
  const [checking, setChecking] = useState(false)
  const [deleting, setDeleting] = useState<Media | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const progressId = useId()

  useEffect(() => {
    if (open && available && projectId && listStatus === "idle") void cloudMedia.refresh()
  }, [open, available, projectId, listStatus])

  const begin = async (file?: File | null) => {
    if (!file) return
    const check = checkUploadFile(file)
    if (!check.ok) return void toast.error(check.message)
    setChecking(true)
    try {
      if (!(await hasUploadConsent(check.kind))) return setConsentFor(file)
    } catch {
      return void toast.error("계정 정보를 확인하지 못했어요. 잠시 후 다시 시도해 주세요.")
    } finally {
      setChecking(false)
    }
    void startUpload(file)
  }

  const startUpload = async (file: File) => {
    const stored = await cloudMedia.upload(file)
    // The server refused for lack of (current) consent: ask again instead of showing an error.
    const failed = cloudMediaStore.getState().upload
    if (!stored && failed?.status === "failed" && failed.code && CONSENT_CODES.has(failed.code)) {
      cloudMedia.dismissUpload()
      setConsentFor(file)
    }
    if (stored) toast.success(`‘${cloudFileName(stored)}’을 계정에 저장했어요.`, { description: `${MEDIA_RETENTION_DAYS}일 뒤 자동으로 삭제돼요.` })
  }

  const agree = async () => {
    const file = consentFor
    if (!file) return
    const check = checkUploadFile(file)
    if (!check.ok) return
    try {
      await account.addConsent(CONSENT_FOR[check.kind], true, UPLOAD_CONSENT_VERSION)
    } catch (error) {
      return void toast.error(error instanceof Error ? error.message : "동의를 저장하지 못했어요.")
    }
    setConsentFor(null)
    void startUpload(file)
  }

  const play = async (item: Media) => {
    const error = await cloudMedia.play(item)
    if (error) return void toast.error(error)
    onOpenChange(false)
  }

  const remove = async (item: Media) => {
    setDeleting(null)
    const error = await cloudMedia.remove(item.id)
    if (error) toast.error(error)
    else toast.success("파일을 삭제했어요.")
  }

  const uploading = upload?.status === "uploading"
  const percent = upload && upload.total > 0 ? Math.min(100, Math.round((upload.loaded / upload.total) * 100)) : 0
  const consentKind: MediaKind = consentFor?.type.startsWith("audio/") ? "audio" : "video"

  return (
    <>
      <Dialog open={open && consentFor === null && deleting === null} onOpenChange={onOpenChange}>
        <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2"><CloudUpload className="size-4 text-link" aria-hidden /> 클라우드 파일</DialogTitle>
            <DialogDescription>업로드한 파일은 {MEDIA_RETENTION_DAYS}일 동안 보관된 뒤 자동으로 삭제돼요.</DialogDescription>
          </DialogHeader>

          {!available ? (
            <p role="status" className="rounded-lg border border-border bg-surface p-3 text-sm text-muted-foreground">
              계정에 저장된 프로젝트에서만 파일을 올릴 수 있어요. 프로젝트 목록에서 ‘계정에 저장’을 먼저 해 주세요.
            </p>
          ) : (
            <>
              <section aria-labelledby={`${progressId}-up`} className="flex flex-col gap-2">
                <h2 id={`${progressId}-up`} className="text-sm font-medium">업로드</h2>
                {upload ? (
                  <div className="flex flex-col gap-2 rounded-lg border border-border p-3">
                    <div className="flex items-center gap-2 text-sm">
                      {upload.kind === "audio" ? <FileAudio2 className="size-4 shrink-0" aria-hidden /> : <FileVideo2 className="size-4 shrink-0" aria-hidden />}
                      <span className="min-w-0 flex-1 truncate font-medium">{upload.file.name}</span>
                      <span className="text-xs text-muted-foreground tabular-nums">{formatBytes(upload.file.size)}</span>
                    </div>
                    {uploading && (
                      <>
                        <Progress value={percent} aria-label={`업로드 진행률 ${percent}%`} />
                        <p className="text-xs text-muted-foreground tabular-nums" aria-live="polite">
                          {percent < 100 ? `${percent}% · ${formatBytes(upload.loaded)} / ${formatBytes(upload.total)}` : "서버에서 파일을 확인하는 중…"}
                        </p>
                      </>
                    )}
                    {upload.status === "failed" && <p role="alert" className="text-xs text-destructive">{upload.error}</p>}
                    {upload.status === "canceled" && <p role="status" className="text-xs text-muted-foreground">업로드를 취소했어요.</p>}
                    <div className="flex justify-end gap-2">
                      {uploading ? (
                        <Button size="sm" variant="outline" onClick={() => cloudMedia.cancelUpload()}><X aria-hidden /> 업로드 취소</Button>
                      ) : (
                        <>
                          <Button size="sm" variant="ghost" onClick={() => cloudMedia.dismissUpload()}>닫기</Button>
                          {upload.code !== "invalid_file" && upload.code !== "payload_too_large" && upload.code !== "unsupported_media_type" && (
                            <Button size="sm" onClick={() => void begin(upload.file)}><RotateCcw aria-hidden /> 다시 시도</Button>
                          )}
                        </>
                      )}
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-wrap gap-2">
                    {localFile && (
                      <Button disabled={checking} onClick={() => void begin(localFile)} className="max-w-full">
                        {checking ? <Loader2 className="animate-spin" aria-hidden /> : <CloudUpload aria-hidden />}
                        <span className="truncate">연결된 ‘{localFile.name}’ 올리기</span>
                      </Button>
                    )}
                    <Button variant={localFile ? "outline" : "default"} disabled={checking} onClick={() => fileRef.current?.click()}>
                      {checking && !localFile ? <Loader2 className="animate-spin" aria-hidden /> : <CloudUpload aria-hidden />} 파일 선택
                    </Button>
                  </div>
                )}
                <p className="text-xs text-muted-foreground">영상 MP4·MOV·WebM, 오디오 MP3·WAV·M4A 등 · 최대 {MAX_UPLOAD_MB}MB</p>
                <input ref={fileRef} type="file" accept={MEDIA_ACCEPT} className="sr-only" tabIndex={-1} aria-hidden onChange={event => { void begin(event.target.files?.[0]); event.target.value = "" }} />
              </section>

              <section aria-labelledby={`${progressId}-list`} className="flex flex-col gap-2">
                <h2 id={`${progressId}-list`} className="text-sm font-medium">저장된 파일</h2>
                {listStatus === "loading" && !items ? (
                  <Skeleton className="h-14 rounded-lg" />
                ) : listStatus === "error" ? (
                  <div role="alert" className="flex items-center justify-between gap-2 rounded-lg border border-border p-3 text-sm">
                    <span className="text-destructive">{listError}</span>
                    <Button size="sm" variant="outline" onClick={() => void cloudMedia.refresh()}><RotateCcw aria-hidden /> 다시 불러오기</Button>
                  </div>
                ) : items && items.length > 0 ? (
                  <ul className="flex flex-col gap-1.5">
                    {items.map(item => {
                      const left = daysLeft(item.expires_at)
                      const name = cloudFileName(item)
                      return (
                        <li key={item.id} className="flex items-center gap-2 rounded-lg border border-border p-2.5">
                          {item.kind === "audio" ? <FileAudio2 className="size-4 shrink-0 text-muted-foreground" aria-hidden /> : <FileVideo2 className="size-4 shrink-0 text-muted-foreground" aria-hidden />}
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-sm font-medium">{name}</p>
                            <p className="text-xs text-muted-foreground">
                              {formatBytes(item.size_bytes)} · <time dateTime={item.expires_at} title={new Date(item.expires_at).toLocaleString("ko-KR")}>{left === 0 ? "오늘 삭제 예정" : `${left}일 후 삭제`}</time>
                            </p>
                          </div>
                          {playing === item.id && <Badge variant="secondary">재생 중</Badge>}
                          <Button size="sm" variant="outline" onClick={() => void play(item)} aria-label={`${name} 재생`}><Play aria-hidden /> 재생</Button>
                          <Button size="icon" variant="ghost" onClick={() => setDeleting(item)} aria-label={`${name} 삭제`}><Trash2 aria-hidden /></Button>
                        </li>
                      )
                    })}
                  </ul>
                ) : (
                  <p className="rounded-lg border border-dashed border-border p-3 text-center text-sm text-muted-foreground">아직 올린 파일이 없어요.</p>
                )}
              </section>
            </>
          )}

          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>닫기</DialogClose>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={consentFor !== null} onOpenChange={value => !value && setConsentFor(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2"><LockKeyhole className="size-4 text-link" aria-hidden /> {consentKind === "audio" ? "음성" : "영상"} 업로드 동의</DialogTitle>
            <DialogDescription>‘{consentFor?.name}’을 계정 저장소에 올리기 전에 확인해 주세요.</DialogDescription>
          </DialogHeader>
          <ul className="list-disc space-y-1.5 pl-5 text-sm">
            <li>파일은 암호화된 연결로 전송되어 내 계정에만 저장되고, 다른 사람은 볼 수 없어요.</li>
            <li>올린 날부터 <strong>{MEDIA_RETENTION_DAYS}일 뒤 자동으로 삭제</strong>되며, 그 전에 언제든 직접 삭제할 수 있어요.</li>
            <li>재생 링크는 몇 분 동안만 유효하고, 만료되면 자동으로 새로 받아요.</li>
            <li>AI 자막 생성은 아직 준비 중이에요. 연결되면 이 파일의 {consentKind === "audio" ? "음성" : "영상과 음성"}을 자막 생성에 쓰기 전에 다시 알려 드려요.</li>
          </ul>
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><ShieldCheck className="size-3.5" aria-hidden /> 동의는 계정 설정에 기록되며 안내 버전 {UPLOAD_CONSENT_VERSION} 기준이에요.</p>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>취소</DialogClose>
            <Button onClick={() => void agree()}>동의하고 올리기</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={deleting !== null} onOpenChange={value => !value && setDeleting(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>파일을 삭제할까요?</DialogTitle>
            <DialogDescription>‘{deleting ? cloudFileName(deleting) : ""}’을 계정 저장소에서 지워요. 자막은 그대로 남아요.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>취소</DialogClose>
            <Button variant="destructive" onClick={() => deleting && void remove(deleting)}><Trash2 aria-hidden /> 삭제</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}
