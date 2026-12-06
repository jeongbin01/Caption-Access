import type { Metadata } from "next"
import Link from "next/link"
import { LoginForm } from "@/components/auth/auth-forms"
import { AuthShell } from "@/components/auth/auth-shell"

export const metadata: Metadata = { title: "로그인" }

const ERRORS: Record<string, string> = { confirm: "이메일 인증 링크가 만료되었거나 올바르지 않아요. 다시 가입하거나 로그인해 주세요." }

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams
  return (
    <AuthShell
      title="다시 만나 반가워요"
      description="로그인하고 이어서 감상하세요."
      footer={<>계정이 없나요? <Link href="/signup" className="rounded font-medium text-link hover:underline">회원가입</Link></>}
    >
      <LoginForm initialError={error ? ERRORS[error] ?? null : null} />
    </AuthShell>
  )
}
