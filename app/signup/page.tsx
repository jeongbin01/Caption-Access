import type { Metadata } from "next"
import Link from "next/link"
import { SignupForm } from "@/components/auth/auth-forms"
import { AuthShell } from "@/components/auth/auth-shell"

export const metadata: Metadata = { title: "회원가입" }

export default function SignupPage() {
  return (
    <AuthShell
      title="함께 시작해 볼까요?"
      description="계정을 만들고 나만의 자막 경험을 시작하세요."
      footer={<>이미 계정이 있나요? <Link href="/login" className="rounded font-medium text-link hover:underline">로그인</Link></>}
    >
      <SignupForm />
    </AuthShell>
  )
}
