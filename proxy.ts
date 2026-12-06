import { NextResponse } from "next/server"

/**
 * Pages opened from emailed links carry a one-time token in the URL fragment.
 * Keep them out of caches and never send their URL as a Referer.
 * (Sessions are HttpOnly cookies managed by the API; nothing to refresh here.)
 */
export function proxy() {
  const response = NextResponse.next()
  response.headers.set("Referrer-Policy", "no-referrer")
  response.headers.set("Cache-Control", "private, no-store")
  return response
}

export const config = {
  matcher: ["/auth/:path*", "/reset-password/:path*"],
}
