"use client"

import { auth } from "@/lib/auth/provider"
import { createApiClient, parseApiBaseUrl } from "./client"

/** The backend client used by the app. Unconfigured → every call fails with `api_not_configured`. */
export const api = createApiClient({
  // Read literally so Next.js can inline it at build time.
  baseUrl: parseApiBaseUrl(process.env.NEXT_PUBLIC_API_URL),
  auth,
})

export { ApiError, API_MESSAGES, isUnauthorized } from "./client"
