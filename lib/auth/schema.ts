/**
 * Sign-in / sign-up forms and the auth interface. The active provider lives in
 * `lib/auth/provider.ts`: the Caption Access API when NEXT_PUBLIC_API_URL is set, otherwise
 * `notConnectedAuth`, which rejects every call so the UI never pretends the user is signed in.
 */
import { z } from "zod"

const email = z.string().trim().min(1, "이메일을 입력해 주세요.").email("올바른 이메일 주소를 입력해 주세요.")

export const loginSchema = z.object({
  email,
  password: z.string().min(1, "비밀번호를 입력해 주세요."),
})

export const PASSWORD_MIN = 8

const newPassword = z
  .string()
  .min(PASSWORD_MIN, `비밀번호는 ${PASSWORD_MIN}자 이상이어야 해요.`)
  .max(128, "비밀번호는 128자 이하로 입력해 주세요.")
  .regex(/[A-Za-z]/, "영문자를 하나 이상 넣어 주세요.")
  .regex(/[0-9]/, "숫자를 하나 이상 넣어 주세요.")

export const signupSchema = z
  .object({
    name: z.string().trim().min(1, "이름을 입력해 주세요.").max(30, "이름은 30자 이하로 입력해 주세요."),
    email,
    password: newPassword,
    confirm: z.string(),
    terms: z.boolean().refine(Boolean, "이용약관과 개인정보 처리방침에 동의해 주세요."),
  })
  .refine(data => data.password === data.confirm, { path: ["confirm"], message: "비밀번호가 서로 달라요." })

export const resetRequestSchema = z.object({ email })

export const newPasswordSchema = z
  .object({ password: newPassword, confirm: z.string() })
  .refine(data => data.password === data.confirm, { path: ["confirm"], message: "비밀번호가 서로 달라요." })

export type LoginInput = z.infer<typeof loginSchema>
export type SignupInput = z.infer<typeof signupSchema>
export type ResetRequestInput = z.infer<typeof resetRequestSchema>
export type NewPasswordInput = z.infer<typeof newPasswordSchema>

export class AuthNotConnectedError extends Error {
  readonly code = "not-connected" as const
  constructor() {
    super("로그인 서비스가 아직 연결되지 않았어요.")
  }
}

/** "signed-in": a session exists. "confirm-email": the account waits for email verification. */
export type SignUpResult = { status: "signed-in" | "confirm-email" }

/**
 * Sessions live in HttpOnly cookies set by the API; page code never sees a token.
 * The only value kept in memory is the CSRF token sent with state-changing requests.
 */
export interface AuthProvider {
  readonly connected: boolean
  signIn(input: LoginInput): Promise<void>
  signUp(input: Omit<SignupInput, "confirm" | "terms">): Promise<SignUpResult>
  signOut(): Promise<void>
  /** Sends a reset link. Resolves even for unknown emails (no account enumeration). */
  requestPasswordReset(email: string): Promise<void>
  /** Sets a new password with the one-time token from the reset email. Signs out everywhere. */
  resetPassword(token: string, password: string): Promise<void>
  /** Confirms the address with the one-time token from the verification email. */
  verifyEmail(token: string): Promise<void>
  /** Sends a new verification link. Resolves even for unknown emails. */
  resendVerification(email: string): Promise<void>
  /** CSRF token of the current session, or null when signed out. */
  getCsrfToken(): Promise<string | null>
  /** Rotates the session cookies. False when the session is gone; throws on network errors. */
  refreshSession(): Promise<boolean>
  /** Forgets the session in this browser (used when the server rejects an expired login). */
  signOutLocally(): Promise<void>
}

export const notConnectedAuth: AuthProvider = {
  connected: false,
  signIn: () => Promise.reject(new AuthNotConnectedError()),
  signUp: () => Promise.reject(new AuthNotConnectedError()),
  signOut: () => Promise.resolve(),
  requestPasswordReset: () => Promise.reject(new AuthNotConnectedError()),
  resetPassword: () => Promise.reject(new AuthNotConnectedError()),
  verifyEmail: () => Promise.reject(new AuthNotConnectedError()),
  resendVerification: () => Promise.reject(new AuthNotConnectedError()),
  getCsrfToken: () => Promise.resolve(null),
  refreshSession: () => Promise.resolve(false),
  signOutLocally: () => Promise.resolve(),
}

export const auth: AuthProvider = notConnectedAuth
