"use client"

import { useId, useState } from "react"
import { useRouter } from "next/navigation"
import { CircleOff, Loader2, LogOut, RotateCw, Trash2, UserRound, WifiOff } from "lucide-react"
import { toast } from "sonner"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Skeleton } from "@/components/ui/skeleton"
import { ApiError } from "@/lib/api"
import { account, useMe } from "@/lib/api/use-me"
import { auth } from "@/lib/auth/provider"

type SessionUser = { id: string; email: string; name: string }

/** Profile for a signed-in user: server account when the API is connected, session info otherwise. */
export function SignedInProfileCard({ user }: { user: SessionUser }) {
  const router = useRouter()
  const { state, retry, replace } = useMe(true)
  const signOut = () => auth.signOut().then(() => router.refresh(), (error: Error) => toast.error(error.message))
  const name = state.status === "ready" ? state.me.display_name : user.name

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2"><UserRound className="size-4 text-link" aria-hidden /> 프로필 <Badge variant="outline">로그인됨</Badge></CardTitle>
        <CardDescription>{name} · {user.email}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <ServerState state={state} retry={retry} />
        {state.status === "ready" && <NameForm current={state.me.display_name} onSaved={replace} />}
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={signOut}><LogOut aria-hidden /> 로그아웃</Button>
          <DeleteAccount email={user.email} available={state.status === "ready"} />
        </div>
      </CardContent>
    </Card>
  )
}

function ServerState({ state, retry }: { state: ReturnType<typeof useMe>["state"]; retry: () => void }) {
  if (state.status === "ready") return null
  if (state.status === "loading") return <Skeleton className="h-11 rounded-lg" aria-label="계정 정보를 불러오는 중" />
  if (state.status === "not-configured") {
    return (
      <p className="flex items-start gap-2 rounded-lg border border-border bg-surface p-3 text-sm text-muted-foreground">
        <CircleOff className="mt-0.5 size-4 shrink-0" aria-hidden /> 계정 서버 연결 전이라 프로필 수정과 계정 삭제를 할 수 없어요.
      </p>
    )
  }
  const Icon = state.status === "offline" ? WifiOff : CircleOff
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm">
      <Icon className="size-4 shrink-0" aria-hidden />
      <span className="min-w-0 flex-1">{state.message}</span>
      {state.status !== "unauthorized" && <Button size="sm" variant="outline" onClick={retry}><RotateCw aria-hidden /> 다시 시도</Button>}
    </div>
  )
}

function NameForm({ current, onSaved }: { current: string; onSaved: (me: Awaited<ReturnType<typeof account.updateMe>>) => void }) {
  const id = useId()
  const [value, setValue] = useState(current)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const trimmed = value.trim()

  const save = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!trimmed || trimmed.length > 30) return setError("이름은 1~30자로 입력해 주세요.")
    setSaving(true)
    setError(null)
    try {
      onSaved(await account.updateMe({ display_name: trimmed }))
      toast.success("이름을 저장했어요.")
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "이름을 저장하지 못했어요.")
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={save} noValidate className="flex flex-col gap-1.5">
      <Label htmlFor={id}>표시 이름</Label>
      <div className="flex gap-2">
        <Input id={id} value={value} maxLength={30} autoComplete="nickname" onChange={e => setValue(e.target.value)} aria-invalid={!!error} aria-describedby={error ? `${id}-error` : undefined} className="max-w-xs" />
        <Button type="submit" variant="outline" disabled={saving || trimmed === current}>
          {saving && <Loader2 className="motion-safe:animate-spin" aria-hidden />} 저장
        </Button>
      </div>
      {error && <p id={`${id}-error`} className="text-sm text-destructive">{error}</p>}
    </form>
  )
}

function DeleteAccount({ email, available }: { email: string; available: boolean }) {
  const router = useRouter()
  const id = useId()
  const [open, setOpen] = useState(false)
  const [typed, setTyped] = useState("")
  const [password, setPassword] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const matches = typed.trim().toLowerCase() === email.toLowerCase()

  const remove = async () => {
    setBusy(true)
    setError(null)
    try {
      await account.deleteAccount(typed.trim(), password)
      await auth.signOutLocally()
      toast.success("계정과 서버에 저장된 데이터를 삭제했어요.")
      router.replace("/")
      router.refresh()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "계정을 삭제하지 못했어요.")
      setBusy(false)
    }
  }

  return (
    <>
      <Button variant="destructive" disabled={!available} onClick={() => setOpen(true)}><Trash2 aria-hidden /> 계정 삭제</Button>
      <Dialog open={open} onOpenChange={next => { if (!busy) { setOpen(next); setTyped(""); setPassword(""); setError(null) } }}>
        <DialogContent className="gap-5 sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="text-lg">계정을 삭제할까요?</DialogTitle>
            <DialogDescription className="leading-relaxed">삭제하면 되돌릴 수 없어요.</DialogDescription>
          </DialogHeader>
          <div className="flex flex-col gap-3 text-sm leading-relaxed">
            <section className="rounded-lg border border-destructive/40 bg-destructive/10 p-3">
              <h3 className="mb-1 font-semibold">영구 삭제돼요</h3>
              <ul className="list-disc space-y-0.5 pl-5">
                <li>계정 정보</li>
                <li>서버에 저장된 프로젝트·자막·설정</li>
              </ul>
            </section>
            <section className="rounded-lg border border-border bg-surface p-3">
              <h3 className="mb-1 font-semibold">이 브라우저에는 남아요</h3>
              <p className="text-muted-foreground">아래 &lsquo;이 브라우저의 데이터&rsquo;에서 따로 지울 수 있어요.</p>
            </section>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor={id} className="block leading-relaxed">확인을 위해 이메일을 입력해 주세요</Label>
            <p className="text-sm break-all text-muted-foreground">{email}</p>
            <Input id={id} type="email" autoComplete="off" placeholder={email} value={typed} onChange={e => setTyped(e.target.value)} aria-describedby={error ? `${id}-error` : undefined} />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor={`${id}-password`}>비밀번호</Label>
            <Input id={`${id}-password`} type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} aria-describedby={error ? `${id}-error` : undefined} />
            {error && <p id={`${id}-error`} role="alert" className="text-sm text-destructive">{error}</p>}
          </div>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" disabled={busy} />}>취소</DialogClose>
            <Button variant="destructive" disabled={!matches || !password || busy} onClick={remove}>
              {busy ? <Loader2 className="motion-safe:animate-spin" aria-hidden /> : <Trash2 aria-hidden />} 영구 삭제
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}
