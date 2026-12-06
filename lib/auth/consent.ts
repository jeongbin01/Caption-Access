/**
 * Versions of the documents a user agrees to at signup. Must match the backend
 * settings (TERMS_VERSION / PRIVACY_VERSION); `/api/v1/me` reports anything outdated
 * in `pending_consents` so the user can be asked again.
 */
export const CONSENT_VERSIONS = { terms: "2026-11-01", privacy: "2026-11-01" } as const

/**
 * Version of the AI audio/video upload notice (consents `ai_audio_upload` / `ai_video_upload`).
 * Must match the backend `UPLOAD_CONSENT_VERSION`: an upload with an older consent is refused
 * (`consent_outdated`) and the upload consent dialog is shown again.
 */
export const UPLOAD_CONSENT_VERSION = "2026-11-01"
