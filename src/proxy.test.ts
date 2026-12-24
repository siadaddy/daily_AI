import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { NextRequest } from 'next/server'

interface SupabaseCookieOptions {
  cookies: {
    getAll: () => { name: string; value: string }[]
    setAll: (
      cookies: {
        name: string
        value: string
        options?: Record<string, unknown>
      }[]
    ) => void
  }
}

const h = vi.hoisted(() => {
  const getUser = vi.fn(async () => ({ data: { user: null }, error: null }))
  const createServerClient = vi.fn<
    (
      url: string,
      key: string,
      options: SupabaseCookieOptions
    ) => { auth: { getUser: typeof getUser } }
  >(() => ({ auth: { getUser } }))
  return { getUser, createServerClient }
})

vi.mock('@supabase/ssr', () => ({
  createServerClient: h.createServerClient,
}))

import { proxy, hasSupabaseSessionCookie } from './proxy'

const SESSION_COOKIE = 'sb-rlaemixsrmhocxjhkjxl-auth-token'

function makeRequest(cookieHeader?: string) {
  return new NextRequest('http://localhost/news/2026-12-24', {
    headers: cookieHeader ? { cookie: cookieHeader } : undefined,
  })
}

describe('proxy — Supabase 세션 쿠키가 있을 때만 세션을 갱신한다', () => {
  beforeEach(() => {
    vi.stubEnv('NEXT_PUBLIC_SUPABASE_URL', 'https://placeholder.supabase.co')
    vi.stubEnv('NEXT_PUBLIC_SUPABASE_ANON_KEY', 'placeholder-anon-key')
    h.getUser.mockClear()
    h.createServerClient.mockClear()
  })

  afterEach(() => {
    vi.unstubAllEnvs()
  })

  it('쿠키가 없는 요청(크롤러·익명)은 클라이언트 생성과 getUser()를 건너뛴다', async () => {
    const request = makeRequest()
    expect(hasSupabaseSessionCookie(request)).toBe(false)

    const res = await proxy(request)

    expect(h.createServerClient).not.toHaveBeenCalled()
    expect(h.getUser).not.toHaveBeenCalled()
    expect(res.status).toBe(200)
  })

  it('sb-가 아닌 다른 쿠키만 있으면 역시 건너뛴다', async () => {
    const request = makeRequest('theme=dark; visited=1')
    expect(hasSupabaseSessionCookie(request)).toBe(false)

    await proxy(request)

    expect(h.createServerClient).not.toHaveBeenCalled()
    expect(h.getUser).not.toHaveBeenCalled()
  })

  it('세션 쿠키가 있으면 Supabase 클라이언트로 getUser()를 호출한다', async () => {
    const request = makeRequest(`${SESSION_COOKIE}=token-value`)
    expect(hasSupabaseSessionCookie(request)).toBe(true)

    await proxy(request)

    expect(h.createServerClient).toHaveBeenCalledTimes(1)
    expect(h.createServerClient).toHaveBeenCalledWith(
      'https://placeholder.supabase.co',
      'placeholder-anon-key',
      expect.objectContaining({ cookies: expect.any(Object) })
    )
    expect(h.getUser).toHaveBeenCalledTimes(1)
  })

  it('청크 쿠키(.0/.1)도 sb- 접두사로 세션 쿠키로 인식한다', async () => {
    const request = makeRequest(
      `${SESSION_COOKIE}.0=chunk-a; ${SESSION_COOKIE}.1=chunk-b`
    )
    expect(hasSupabaseSessionCookie(request)).toBe(true)

    await proxy(request)

    expect(h.getUser).toHaveBeenCalledTimes(1)
  })

  it('세션 갱신 시 setAll이 응답 쿠키에 새 값을 써 준다', async () => {
    const request = makeRequest(`${SESSION_COOKIE}=old-value`)
    const res = await proxy(request)

    const options = h.createServerClient.mock
      .calls[0][2] as SupabaseCookieOptions

    expect(options.cookies.getAll()).toEqual([
      { name: SESSION_COOKIE, value: 'old-value' },
    ])

    options.cookies.setAll([
      { name: SESSION_COOKIE, value: 'refreshed', options: { path: '/' } },
    ])

    expect(res.cookies.get(SESSION_COOKIE)?.value).toBe('refreshed')
    expect(request.cookies.get(SESSION_COOKIE)?.value).toBe('refreshed')
  })
})
