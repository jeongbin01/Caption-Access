"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { useEffect, useId, useRef, useState } from "react"
import { useForm, type FieldError, type UseFormRegisterReturn } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { CircleCheck, CircleOff, Eye, EyeOff, Loader2, MailCheck } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { AuthServiceError, formatWait } from "@/lib/auth/errors"
import { auth } from "@/lib/auth/provider"
import { clearHashToken, useHashToken } from "@/lib/auth/use-hash-token"
import {
  PASSWORD_MIN,
  loginSchema,
  newPasswordSchema,
  resetRequestSchema,
  signupSchema,
  type LoginInput,
  type NewPasswordInput,
  type ResetRequestInput,
  type SignupInput,
} from "@/lib/auth/schema"

export function LoginForm({ initialError = null }: { initialError?: string | null }) {
  const router = useRouter()
  const [serverError, setServerError] = useState<string | null>(initialError)
  const [unverifiedEmail, setUnverifiedEmail] = useState<string | null>(null)
  const { register, handleSubmit, formState } = useForm<LoginInput>({ resolver: zodResolver(loginSchema), defaultValues: { email: "", password: "" } })

  const onSubmit = handleSubmit(async values => {
    setServerError(null)
    setUnverifiedEmail(null)
    try {
      await auth.signIn(values)
      router.replace("/dashboard")
      router.refresh()
    } catch (error) {
      setServerError(error instanceof Error ? error.message : "로그인하지 못했어요.")
      if (error instanceof AuthServiceError && error.code === "email_not_verified") setUnverifiedEmail(values.email)
    }
  })

  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
      <AuthStatus connected={auth.connected} />
      <Field label="이메일" error={formState.errors.email}>
        {props => <Input {...props} type="email" autoComplete="email" inputMode="email" {...register("email")} />}
      </Field>
      <PasswordField label="비밀번호" autoComplete="current-password" error={formState.errors.password} registration={register("password")} />
      <Link href="/reset-password" className="-mt-2 self-end rounded text-sm text-link hover:underline">비밀번호를 잊으셨나요?</Link>
      {serverError && <ServerError message={serverError} />}
      {unverifiedEmail && <ResendVerification email={unverifiedEmail} />}
      <Button type="submit" size="lg" disabled={formState.isSubmitting}>
        {formState.isSubmitting && <Loader2 className="motion-safe:animate-spin" aria-hidden />} 로그인
      </Button>
      <GuestLink />
    </form>
  )
}

export function SignupForm() {
  const router = useRouter()
  const [serverError, setServerError] = useState<string | null>(null)
  const [confirmEmail, setConfirmEmail] = useState<string | null>(null)
  const termsId = useId()
  const { register, handleSubmit, formState } = useForm<SignupInput>({
    resolver: zodResolver(signupSchema),
    defaultValues: { name: "", email: "", password: "", confirm: "", terms: false },
  })

  const onSubmit = handleSubmit(async ({ name, email, password }) => {
    setServerError(null)
    setConfirmEmail(null)
    try {
      const result = await auth.signUp({ name, email, password })
      if (result.status === "confirm-email") return setConfirmEmail(email)
      router.replace("/dashboard")
      router.refresh()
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
      {confirmEmail && (
        <>
          <SentNotice>{confirmEmail}로 인증 메일을 보냈어요. 메일의 버튼을 눌러 가입을 마쳐 주세요.</SentNotice>
          <ResendVerification email={confirmEmail} initialCooldown={RESEND_COOLDOWN} />
        </>
      )}
      <Button type="submit" size="lg" disabled={formState.isSubmitting}>
        {formState.isSubmitting && <Loader2 className="motion-safe:animate-spin" aria-hidden />} 가입하기
      </Button>
      <GuestLink />
    </form>
  )
}

export function ResetRequestForm({ initialError = null }: { initialError?: string | null }) {
  const [serverError, setServerError] = useState<string | null>(initialError)
  const [sentTo, setSentTo] = useState<string | null>(null)
  const [wait, startWait] = useCooldown()
  const { register, handleSubmit, formState } = useForm<ResetRequestInput>({ resolver: zodResolver(resetRequestSchema), defaultValues: { email: "" } })

  const onSubmit = handleSubmit(async ({ email }) => {
    setServerError(null)
    setSentTo(null)
    try {
      await auth.requestPasswordReset(email)
      setSentTo(email)
      startWait(RESEND_COOLDOWN)
    } catch (error) {
      setServerError(error instanceof Error ? error.message : "재설정 메일을 보내지 못했어요.")
      if (error instanceof AuthServiceError && error.retryAfter) startWait(error.retryAfter)
    }
  })

  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
      <AuthStatus connected={auth.connected} />
      <Field label="가입한 이메일" error={formState.errors.email}>
        {props => <Input {...props} type="email" autoComplete="email" inputMode="email" {...register("email")} />}
      </Field>
      {serverError && <ServerError message={serverError} />}
      {sentTo && <SentNotice>{sentTo}이(가) 가입된 이메일이면 재설정 링크를 보냈어요. 링크는 30분 동안 한 번만 쓸 수 있어요.</SentNotice>}
      <Button type="submit" size="lg" disabled={formState.isSubmitting || !auth.connected || wait > 0}>
        {formState.isSubmitting && <Loader2 className="motion-safe:animate-spin" aria-hidden />}
        {wait > 0 ? `${formatWait(wait)} 후 다시 받을 수 있어요` : sentTo ? "재설정 링크 다시 받기" : "재설정 링크 받기"}
      </Button>
    </form>
  )
}

export function NewPasswordForm() {
  const router = useRouter()
  // undefined = not read yet (first render matches the server), null = no valid token in the link.
  const token = useHashToken()
  const [serverError, setServerError] = useState<string | null>(null)
  const [done, setDone] = useState(false)
  const { register, handleSubmit, formState } = useForm<NewPasswordInput>({ resolver: zodResolver(newPasswordSchema), defaultValues: { password: "", confirm: "" } })

  const onSubmit = handleSubmit(async ({ password }) => {
    if (!token) return
    setServerError(null)
    try {
      await auth.resetPassword(token, password)
      clearHashToken()
      setDone(true)
    } catch (error) {
      setServerError(error instanceof Error ? error.message : "비밀번호를 바꾸지 못했어요.")
    }
  })

  if (done) {
    return (
      <div className="flex flex-col gap-4">
        <div role="status" className="flex items-start gap-2 rounded-lg border border-border bg-surface p-3 text-sm">
          <CircleCheck className="mt-0.5 size-4 shrink-0 text-link" aria-hidden />
          <div>
            <p className="font-medium">비밀번호를 바꿨어요</p>
            <p className="mt-1 text-muted-foreground">안전을 위해 모든 기기에서 로그아웃했고, 변경 안내 메일을 보냈어요. 새 비밀번호로 로그인해 주세요.</p>
          </div>
        </div>
        <Button size="lg" onClick={() => router.replace("/login")}>로그인</Button>
      </div>
    )
  }
  if (token === undefined) {
    return <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 motion-safe:animate-spin" aria-hidden /> 재설정 링크를 확인하고 있어요.</p>
  }
  if (token === null) {
    return (
      <div className="flex flex-col gap-4">
        <p role="alert" className="rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm">재설정 링크가 만료되었거나 이미 사용되었어요. 링크를 다시 받아 주세요.</p>
        <Button size="lg" nativeButton={false} render={<Link href="/reset-password" />}>재설정 링크 다시 받기</Button>
      </div>
    )
  }
  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">새 비밀번호를 정해 주세요. 바꾸면 모든 기기에서 로그아웃돼요.</p>
      <PasswordField label="새 비밀번호" hint={`영문과 숫자를 포함해 ${PASSWORD_MIN}자 이상`} autoComplete="new-password" error={formState.errors.password} registration={register("password")} />
      <PasswordField label="새 비밀번호 확인" autoComplete="new-password" error={formState.errors.confirm} registration={register("confirm")} />
      {serverError && <ServerError message={serverError} />}
      <Button type="submit" size="lg" disabled={formState.isSubmitting}>
        {formState.isSubmitting && <Loader2 className="motion-safe:animate-spin" aria-hidden />} 비밀번호 바꾸기
      </Button>
    </form>
  )
}

/** Landing page of the verification email: confirms the one-time token from the link. */
export function VerifyEmailStatus() {
  const token = useHashToken()
  // A result belongs to the token it was checked for, so a newer link opened in the same tab starts over.
  const [result, setResult] = useState<{ token: string; status: "done" | "failed"; message: string | null } | null>(null)
  const started = useRef<string | null>(null)

  useEffect(() => {
    if (!token || started.current === token) return // StrictMode runs effects twice; the token works only once
    started.current = token
    auth.verifyEmail(token).then(
      () => {
        clearHashToken()
        setResult({ token, status: "done", message: null })
      },
      (error: Error) => setResult({ token, status: "failed", message: error.message }),
    )
  }, [token])

  // After a success the token is forgotten (null): the result, not the missing token, decides what is shown.
  const current = result && (token === null || result.token === token) ? result : null
  const status = current?.status ?? (token === null ? "failed" : "checking")
  const message = current?.message ?? null
  if (status === "checking") {
    return <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 motion-safe:animate-spin" aria-hidden /> 인증 링크를 확인하고 있어요.</p>
  }
  if (status === "done") {
    return (
      <div className="flex flex-col gap-4">
        <p role="status" className="flex items-start gap-2 rounded-lg border border-border bg-surface p-3 text-sm">
          <CircleCheck className="mt-0.5 size-4 shrink-0 text-link" aria-hidden /> 이메일 인증을 마쳤어요. 로그인해 주세요.
        </p>
        <Button size="lg" nativeButton={false} render={<Link href="/login" />}>로그인</Button>
      </div>
    )
  }
  return (
    <div className="flex flex-col gap-4">
      <p role="alert" className="rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm">
        {message ?? "인증 링크가 만료되었거나 이미 사용되었어요."} 로그인 화면에서 인증 메일을 다시 받을 수 있어요.
      </p>
      <Button size="lg" nativeButton={false} render={<Link href="/login" />}>로그인으로 이동</Button>
    </div>
  )
}

/** Server-side the same address can get one email per minute (and 3 per hour). */
const RESEND_COOLDOWN = 60

/** Seconds left before the next request is allowed; counts down once per second. */
function useCooldown(initial = 0): [number, (seconds: number) => void] {
  const [until, setUntil] = useState(() => (initial > 0 ? Date.now() + initial * 1000 : 0))
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (until <= now) return
    const timer = setTimeout(() => setNow(Date.now()), 1000)
    return () => clearTimeout(timer)
  }, [until, now])
  const start = (seconds: number) => {
    setNow(Date.now())
    setUntil(Date.now() + seconds * 1000)
  }
  return [Math.max(0, Math.ceil((until - now) / 1000)), start]
}

function ResendVerification({ email, initialCooldown = 0 }: { email: string; initialCooldown?: number }) {
  const [state, setState] = useState<"idle" | "sending" | "sent" | "error">("idle")
  const [error, setError] = useState<string | null>(null)
  const [wait, startWait] = useCooldown(initialCooldown)
  const resend = () => {
    setState("sending")
    setError(null)
    auth.resendVerification(email).then(
      () => {
        setState("sent")
        startWait(RESEND_COOLDOWN)
      },
      (err: unknown) => {
        setState("error")
        setError(err instanceof Error ? err.message : "인증 메일을 다시 보내지 못했어요.")
        if (err instanceof AuthServiceError && err.retryAfter) startWait(err.retryAfter)
      },
    )
  }
  return (
    <div className="flex flex-col gap-2">
      {state === "sent" && <SentNotice>인증 메일을 다시 보냈어요. 이전에 받은 링크는 더 이상 쓸 수 없어요.</SentNotice>}
      {state === "error" && error && <ServerError message={error} />}
      <Button type="button" variant="outline" onClick={resend} disabled={state === "sending" || wait > 0} aria-live="polite">
        {state === "sending" && <Loader2 className="motion-safe:animate-spin" aria-hidden />}
        {wait > 0 ? `${formatWait(wait)} 후 다시 받을 수 있어요` : "인증 메일 다시 받기"}
      </Button>
    </div>
  )
}

/** "Email sent" notice with the inbox / spam folder hint. */
function SentNotice({ children }: { children: React.ReactNode }) {
  return (
    <div role="status" className="flex items-start gap-2 rounded-lg border border-border bg-surface p-3 text-sm">
      <MailCheck className="mt-0.5 size-4 shrink-0 text-link" aria-hidden />
      <div className="min-w-0">
        <p>{children}</p>
        <p className="mt-1 text-xs text-muted-foreground">메일이 몇 분 안에 오지 않으면 스팸함·프로모션함을 확인해 주세요. 보내는 사람은 Caption Access예요.</p>
        <DevMailboxLink />
      </div>
    </div>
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
      {message}{!auth.connected && " 지금은 게스트로 계속 이용해 주세요."}
    </p>
  )
}

function GuestLink() {
  return (
    <Button variant="outline" size="lg" nativeButton={false} render={<Link href="/dashboard" />}>게스트로 계속하기</Button>
  )
}

/**
 * Local Mailpit inbox link: only when NEXT_PUBLIC_DEV_MAILBOX_URL is set (MAIL_PROVIDER=mailpit)
 * and never in a production build. With real SMTP it stays hidden.
 */
const DEV_MAILBOX_URL = process.env.NODE_ENV === "production" ? undefined : process.env.NEXT_PUBLIC_DEV_MAILBOX_URL

function DevMailboxLink() {
  if (!DEV_MAILBOX_URL) return null
  return (
    <a href={DEV_MAILBOX_URL} target="_blank" rel="noreferrer" className="mt-1 block text-xs text-link underline underline-offset-2">
      개발용 메일함 열기
    </a>
  )
}
