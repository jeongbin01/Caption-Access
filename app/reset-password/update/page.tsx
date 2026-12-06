import type { Metadata } from "next"
import Link from "next/link"
import { NewPasswordForm } from "@/components/auth/auth-forms"
import { AuthShell } from "@/components/auth/auth-shell"

export const metadata: Metadata = { title: "새 비밀번호" }

/** Reached from the reset email via /auth/confirm, which opens a short recovery session. */
export default function NewPasswordPage() {
  return (
    <AuthShell
      title="새 비밀번호 정하기"
      description="다음 로그인부터 새 비밀번호를 사용해요."
      footer={<><Link href="/login" className="rounded font-medium text-link hover:underline">로그인으로 돌아가기</Link></>}
    >
      <NewPasswordForm />
    </AuthShell>
  )
}
