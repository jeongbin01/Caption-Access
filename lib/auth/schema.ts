/**
 * Sign-in / sign-up forms. No auth service is connected: `auth` rejects every
 * call, and the UI says so instead of pretending the user is signed in.
 */
import { z } from "zod"

const email = z.string().trim().min(1, "이메일을 입력해 주세요.").email("올바른 이메일 주소를 입력해 주세요.")

export const loginSchema = z.object({
  email,
  password: z.string().min(1, "비밀번호를 입력해 주세요."),
})

export const PASSWORD_MIN = 8

export const signupSchema = z
  .object({
    name: z.string().trim().min(1, "이름을 입력해 주세요.").max(30, "이름은 30자 이하로 입력해 주세요."),
    email,
    password: z
      .string()
      .min(PASSWORD_MIN, `비밀번호는 ${PASSWORD_MIN}자 이상이어야 해요.`)
      .max(128, "비밀번호는 128자 이하로 입력해 주세요.")
      .regex(/[A-Za-z]/, "영문자를 하나 이상 넣어 주세요.")
      .regex(/[0-9]/, "숫자를 하나 이상 넣어 주세요."),
    confirm: z.string(),
    terms: z.boolean().refine(Boolean, "이용약관과 개인정보 처리방침에 동의해 주세요."),
  })
  .refine(data => data.password === data.confirm, { path: ["confirm"], message: "비밀번호가 서로 달라요." })

export type LoginInput = z.infer<typeof loginSchema>
export type SignupInput = z.infer<typeof signupSchema>

export class AuthNotConnectedError extends Error {
  readonly code = "not-connected" as const
  constructor() {
    super("로그인 서비스가 아직 연결되지 않았어요.")
  }
}

export interface AuthProvider {
  readonly connected: boolean
  signIn(input: LoginInput): Promise<void>
  signUp(input: Omit<SignupInput, "confirm" | "terms">): Promise<void>
}

export const notConnectedAuth: AuthProvider = {
  connected: false,
  signIn: () => Promise.reject(new AuthNotConnectedError()),
  signUp: () => Promise.reject(new AuthNotConnectedError()),
}

export const auth: AuthProvider = notConnectedAuth
