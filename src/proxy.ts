import { createServerClient } from '@supabase/ssr'
import { NextResponse } from 'next/server'
import type { NextRequest } from 'next/server'

/**
 * Supabase 세션 쿠키(@supabase/ssr 기본값 `sb-<project-ref>-auth-token`, 청크는 `.0`·`.1`…)가
 * 있을 때만 세션을 갱신한다. 쿠키가 없는 요청(크롤러·익명 방문)은 갱신할 세션 자체가 없으므로
 * Supabase SSR 클라이언트 생성과 `auth.getUser()` 네트워크 왕복을 건너뛴다.
 */
export function hasSupabaseSessionCookie(request: NextRequest): boolean {
  return request.cookies.getAll().some(({ name }) => name.startsWith('sb-'))
}

export async function proxy(request: NextRequest) {
  const response = NextResponse.next({ request })

  if (!hasSupabaseSessionCookie(request)) return response

  const supabase = createServerClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!,
    {
      cookies: {
        getAll() {
          return request.cookies.getAll()
        },
        setAll(cookiesToSet) {
          cookiesToSet.forEach(({ name, value }) =>
            request.cookies.set(name, value)
          )
          cookiesToSet.forEach(({ name, value, options }) =>
            response.cookies.set(name, value, options)
          )
        },
      },
    }
  )

  // 세션 갱신 — 만료된 액세스 토큰을 리프레시 토큰으로 갱신
  await supabase.auth.getUser()

  return response
}

export const config = {
  matcher: [
    '/((?!_next/static|_next/image|favicon.ico|opengraph-image|twitter-image|.*\\.(?:svg|png|jpg|jpeg|gif|webp)$).*)',
  ],
}
