"use client"

import { parseApiBaseUrl } from "@/lib/api/client"
import { apiAuth } from "./api-auth"
import { notConnectedAuth, type AuthProvider } from "./schema"

/** The provider used by the app: the Caption Access API when configured, otherwise guest-only. */
export const auth: AuthProvider = parseApiBaseUrl(process.env.NEXT_PUBLIC_API_URL) ? apiAuth : notConnectedAuth
