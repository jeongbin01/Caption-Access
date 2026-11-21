"use client"

import Link from "next/link"
import { useId, useState } from "react"
import { useForm, type FieldError, type UseFormRegisterReturn } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { CircleOff, Eye, EyeOff, Loader2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { PASSWORD_MIN, auth, loginSchema, signupSchema, type LoginInput, type SignupInput } from "@/lib/auth/schema"

export function LoginForm() {
  const [serverError, setServerError] = useState<string | null>(null)
  const { register, handleSubmit, formState } = useForm<LoginInput>({ resolver: zodResolver(loginSchema), defaultValues: { email: "", password: "" } })

  const onSubmit = handleSubmit(async values => {
    setServerError(null)
    try {
      await auth.signIn(values)
    } catch (error) {
      setServerError(error instanceof Error ? error.message : "로그인하지 못했어요.")
    }
  })

  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
      <AuthStatus connected={auth.connected} />
      <Field label="이메일" error={formState.errors.email}>
        {props => <Input {...props} type="email" autoComplete="email" inputMode="email" {...register("email")} />}
      </Field>
      <PasswordField label="비밀번호" autoComplete="current-password" error={formState.errors.password} registration={register("password")} />
      {serverError && <ServerError message={serverError} />}
      <Button type="submit" size="lg" disabled={formState.isSubmitting}>
        {formState.isSubmitting && <Loader2 className="motion-safe:animate-spin" aria-hidden />} 로그인
      </Button>
      <GuestLink />
    </form>
  )
}

export function SignupForm() {
  const [serverError, setServerError] = useState<string | null>(null)
  const termsId = useId()
  const { register, handleSubmit, formState } = useForm<SignupInput>({
    resolver: zodResolver(signupSchema),
    defaultValues: { name: "", email: "", password: "", confirm: "", terms: false },
  })

  const onSubmit = handleSubmit(async ({ name, email, password }) => {
    setServerError(null)
    try {
      await auth.signUp({ name, email, password })
    } catch (error) {
      setServerError(error instanceof Error ? error.message : "가입하지 못했어요.")
    }
  })

  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
      <AuthStatus connected={auth.connected} />
      <Field label="이름" error={formState.errors.name}>
        {props => <Input {...props} autoComplete="name" {...register("name")} />}
      </Field>
      <Field label="이메일" error={formState.errors.email}>
        {props => <Input {...props} type="email" autoComplete="email" inputMode="email" {...register("email")} />}
      </Field>
      <PasswordField label="비밀번호" hint={`영문과 숫자를 포함해 ${PASSWORD_MIN}자 이상`} autoComplete="new-password" error={formState.errors.password} registration={register("password")} />
      <PasswordField label="비밀번호 확인" autoComplete="new-password" error={formState.errors.confirm} registration={register("confirm")} />
      <div className="flex flex-col gap-1">
        <label htmlFor={termsId} className="flex cursor-pointer items-start gap-2.5 text-sm">
          <input id={termsId} type="checkbox" className="mt-0.5 size-4 accent-(--primary)" aria-invalid={!!formState.errors.terms} aria-describedby={formState.errors.terms ? `${termsId}-error` : undefined} {...register("terms")} />
          <span>이용약관과 개인정보 처리방침에 동의해요. <span className="text-muted-foreground">(필수)</span></span>
        </label>
        {formState.errors.terms && <p id={`${termsId}-error`} className="text-sm text-destructive">{formState.errors.terms.message}</p>}
      </div>
      {serverError && <ServerError message={serverError} />}
      <Button type="submit" size="lg" disabled={formState.isSubmitting}>
        {formState.isSubmitting && <Loader2 className="motion-safe:animate-spin" aria-hidden />} 가입하기
      </Button>
      <GuestLink />
    </form>
  )
}

type FieldProps = { id: string; "aria-invalid": boolean; "aria-describedby"?: string; className: string }

function Field({ label, hint, error, children }: { label: string; hint?: string; error?: FieldError; children: (props: FieldProps) => React.ReactNode }) {
  const id = useId()
  const describedBy = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(" ") || undefined
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      {children({ id, "aria-invalid": !!error, "aria-describedby": describedBy, className: "h-11" })}
      {hint && <p id={`${id}-hint`} className="text-xs text-muted-foreground">{hint}</p>}
      {error && <p id={`${id}-error`} className="text-sm text-destructive">{error.message}</p>}
    </div>
  )
}

function PasswordField({ label, hint, autoComplete, error, registration }: { label: string; hint?: string; autoComplete: string; error?: FieldError; registration: UseFormRegisterReturn }) {
  const [visible, setVisible] = useState(false)
  return (
    <Field label={label} hint={hint} error={error}>
      {props => (
        <div className="relative">
          <Input {...props} type={visible ? "text" : "password"} autoComplete={autoComplete} className="h-11 pr-11" {...registration} />
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="absolute top-1/2 right-1 -translate-y-1/2"
            aria-label={visible ? `${label} 숨기기` : `${label} 보기`}
            aria-pressed={visible}
            onClick={() => setVisible(v => !v)}
          >
            {visible ? <EyeOff aria-hidden /> : <Eye aria-hidden />}
          </Button>
        </div>
      )}
    </Field>
  )
}

function AuthStatus({ connected }: { connected: boolean }) {
  if (connected) return null
  return (
    <p className="flex items-start gap-2 rounded-lg border border-border bg-surface p-3 text-sm text-muted-foreground">
      <CircleOff className="mt-0.5 size-4 shrink-0" aria-hidden />
      로그인 서비스 연결 전이에요. 게스트로 모든 기능을 쓸 수 있어요.
    </p>
  )
}

function ServerError({ message }: { message: string }) {
  return (
    <p role="alert" className="rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm">
      {message} 지금은 게스트로 계속 이용해 주세요.
    </p>
  )
}

function GuestLink() {
  return (
    <Button variant="outline" size="lg" nativeButton={false} render={<Link href="/dashboard" />}>게스트로 계속하기</Button>
  )
}
