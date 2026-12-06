/** `/api/v1/me` — the signed-in user's account. Shapes mirror backend/app/schemas/account.py. */
import type { ApiClient } from "./client"

export type ConsentType = "terms" | "privacy" | "ai_audio_upload" | "ai_video_upload"
export type ConsentStatus = { granted: boolean; document_version: string; recorded_at: string }

export type Me = {
  id: string
  email: string | null
  email_verified: boolean
  display_name: string
  locale: string
  created_at: string
  consents: Partial<Record<ConsentType, ConsentStatus | null>>
  pending_consents: ("terms" | "privacy")[]
}

export type MeUpdate = { display_name?: string; locale?: string }

export const accountApi = (client: ApiClient) => ({
  getMe: (signal?: AbortSignal) => client.request<Me>("/api/v1/me", { signal }),
  updateMe: (patch: MeUpdate) => client.request<Me>("/api/v1/me", { method: "PATCH", body: patch }),
  deleteAccount: (confirmEmail: string, password: string) =>
    client.request<void>("/api/v1/me", { method: "DELETE", body: { confirm_email: confirmEmail, password } }),
  addConsent: (consent_type: ConsentType, granted: boolean, document_version: string) =>
    client.request("/api/v1/me/consents", { method: "POST", body: { consent_type, granted, document_version } }),
})
