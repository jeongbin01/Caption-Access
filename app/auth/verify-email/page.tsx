import type { Metadata } from "next"
import Link from "next/link"
import { VerifyEmailStatus } from "@/components/auth/auth-forms"
import { AuthShell } from "@/components/auth/auth-shell"

export const metadata: Metadata = { title: "이메일 인증", referrer: "no-referrer" }

/** Reached from the verification email (`/auth/verify-email#token=…`). */
export default function VerifyEmailPage() {
  return (
    <AuthShell
      title="이메일 인증"
      description="가입한 이메일 주소를 확인하고 있어요."
      footer={<>문제가 있나요? <Link href="/login" className="rounded font-medium text-link hover:underline">로그인</Link></>}
    >
      <VerifyEmailStatus />
    </AuthShell>
  )
}
