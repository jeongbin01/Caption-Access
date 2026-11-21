import type { Metadata } from "next"
import Link from "next/link"
import { LoginForm } from "@/components/auth/auth-forms"
import { AuthShell } from "@/components/auth/auth-shell"

export const metadata: Metadata = { title: "로그인" }

export default function LoginPage() {
  return (
    <AuthShell
      title="다시 만나 반가워요"
      description="로그인하고 이어서 감상하세요."
      footer={<>계정이 없나요? <Link href="/signup" className="rounded font-medium text-link hover:underline">회원가입</Link></>}
    >
      <LoginForm />
    </AuthShell>
  )
}
