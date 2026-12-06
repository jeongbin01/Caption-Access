"use client"

import Link from "next/link"
import { useState } from "react"
import { CircleOff, CreditCard, Download, HardDrive, LogIn, ReceiptText, Trash2, UserRound } from "lucide-react"
import { toast } from "sonner"
import { SignedInProfileCard } from "@/components/account/signed-in-profile"
import { useMounted } from "@/components/library/use-library"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Skeleton } from "@/components/ui/skeleton"
import { clearAppData, exportAppData, formatBytes, summarizeAppData } from "@/lib/account/local-data"
import { auth } from "@/lib/auth/provider"
import { useAuthUser } from "@/lib/auth/use-auth-user"
import { billing, findPlan, formatKrw } from "@/lib/billing/plans"
import { downloadText } from "@/lib/download"

export function AccountView() {
  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-6 px-4 pt-4 pb-28 sm:px-6 lg:px-8 lg:pb-12">
      <header>
        <p className="text-xs font-semibold tracking-[0.14em] text-link uppercase">Account</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">계정과 결제</h1>
        <p className="mt-1 text-sm text-muted-foreground">계정, 요금제, 이 브라우저의 데이터를 관리해요.</p>
      </header>
      <ProfileCard />
      <PlanCard />
      <BillingCard />
      <DataCard />
    </div>
  )
}

function ProfileCard() {
  const session = useAuthUser()
  if (session.status === "signed-in") return <SignedInProfileCard user={session.user} />
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2"><UserRound className="size-4 text-link" aria-hidden /> 프로필 <Badge variant="outline">게스트</Badge></CardTitle>
        <CardDescription>{auth.connected ? "게스트로 이용 중이에요. 프로젝트는 아직 이 브라우저에만 저장돼요." : "로그인 서비스 연결 전이라 게스트로 이용 중이에요."}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap gap-2">
        <Button variant="outline" nativeButton={false} render={<Link href="/login" />}><LogIn aria-hidden /> 로그인</Button>
        <Button variant="ghost" nativeButton={false} render={<Link href="/signup" />}>회원가입</Button>
      </CardContent>
    </Card>
  )
}

function PlanCard() {
  const plan = findPlan("free")
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2"><CreditCard className="size-4 text-link" aria-hidden /> 요금제</CardTitle>
        <CardDescription>요금제 가격은 출시 전 임시 가격이에요.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-surface p-4">
          <div>
            <p className="text-sm text-muted-foreground">현재 요금제</p>
            <p className="text-lg font-semibold">{plan.name} <span className="text-sm font-normal text-muted-foreground">{formatKrw(plan.monthlyKrw)}</span></p>
          </div>
          <Button nativeButton={false} render={<Link href="/pricing" />}>요금제 비교</Button>
        </div>
        <dl className="grid gap-3 sm:grid-cols-2">
          <Item label="AI 사용량" value="서버 연결 후 표시" />
          <Item label="다음 결제일" value="없음" />
        </dl>
      </CardContent>
    </Card>
  )
}

function BillingCard() {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          <ReceiptText className="size-4 text-link" aria-hidden /> 결제 수단과 내역
          <Badge variant="outline">{billing.connected ? "연결됨" : "미연결"}</Badge>
        </CardTitle>
        <CardDescription>결제 서비스 연결 전이라 등록된 결제 수단과 청구 내역이 없어요.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <p className="flex items-center gap-2 rounded-xl border border-dashed border-border p-4 text-sm text-muted-foreground">
          <CircleOff className="size-4 shrink-0" aria-hidden /> 청구 내역 없음
        </p>
        <div className="flex flex-col items-start gap-1">
          <Button variant="outline" disabled aria-describedby="billing-hint">결제 수단 추가</Button>
          <p id="billing-hint" className="text-xs text-muted-foreground">결제 연결 후 사용할 수 있어요.</p>
        </div>
      </CardContent>
    </Card>
  )
}

function DataCard() {
  const mounted = useMounted()
  const [confirming, setConfirming] = useState(false)
  const summary = mounted ? summarizeLocal() : null

  const exportData = () => {
    try {
      downloadText(`caption-access-backup-${new Date().toISOString().slice(0, 10)}.json`, exportAppData(window.localStorage))
      toast.success("백업 파일을 저장했어요.")
    } catch {
      toast.error("브라우저 저장소에 접근할 수 없어요.")
    }
  }

  const clearData = () => {
    try {
      clearAppData(window.localStorage)
    } catch {
      toast.error("브라우저 저장소에 접근할 수 없어요.")
      return setConfirming(false)
    }
    // In-memory stores would write the old values back, so start fresh.
    window.location.reload()
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><HardDrive className="size-4 text-link" aria-hidden /> 이 브라우저의 데이터</CardTitle>
        <CardDescription>테마, 자막 스타일, 프로젝트가 이 브라우저에만 저장돼요.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {summary ? (
          <dl className="grid gap-3 sm:grid-cols-3">
            <Item label="저장 항목" value={`${summary.keys}개`} />
            <Item label="자막 프로젝트" value={`${summary.projects}개`} />
            <Item label="사용 용량" value={formatBytes(summary.bytes)} />
          </dl>
        ) : (
          <Skeleton className="h-16 rounded-xl" />
        )}
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={exportData}><Download aria-hidden /> 백업 내려받기 (JSON)</Button>
          <Button variant="destructive" onClick={() => setConfirming(true)} disabled={summary?.keys === 0}><Trash2 aria-hidden /> 모두 삭제</Button>
        </div>
      </CardContent>

      <Dialog open={confirming} onOpenChange={setConfirming}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>이 브라우저의 데이터를 모두 삭제할까요?</DialogTitle>
            <DialogDescription>테마, 자막 스타일, 프로젝트 {summary?.projects ?? 0}개가 영구 삭제되고 페이지를 새로 불러와요. 먼저 백업을 내려받아 두세요.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>취소</DialogClose>
            <Button variant="destructive" onClick={clearData}><Trash2 aria-hidden /> 삭제</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  )
}

function summarizeLocal() {
  try {
    return summarizeAppData(window.localStorage)
  } catch {
    return { keys: 0, bytes: 0, projects: 0 }
  }
}

function Item({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl bg-surface p-3">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 font-medium">{value}</dd>
    </div>
  )
}
