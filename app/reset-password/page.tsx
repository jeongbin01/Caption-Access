import type { Metadata } from "next"
import Link from "next/link"
import { ResetRequestForm } from "@/components/auth/auth-forms"
import { AuthShell } from "@/components/auth/auth-shell"

export const metadata: Metadata = { title: "비밀번호 재설정" }

const ERRORS: Record<string, string> = { link: "재설정 링크가 만료되었거나 올바르지 않아요. 링크를 다시 받아 주세요." }

export default async function ResetPasswordPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams
  return (
    <AuthShell
      title="비밀번호를 잊으셨나요?"
      description="가입한 이메일로 재설정 링크를 보내 드려요."
      footer={<>비밀번호가 기억났나요? <Link href="/login" className="rounded font-medium text-link hover:underline">로그인</Link></>}
    >
      <ResetRequestForm initialError={error ? ERRORS[error] ?? null : null} />
    </AuthShell>
  )
}
