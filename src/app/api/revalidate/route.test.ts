import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { NextRequest } from 'next/server'

const cache = vi.hoisted(() => ({
  revalidatePath: vi.fn(),
  revalidateTag: vi.fn(),
}))

vi.mock('next/cache', () => cache)

import { POST } from './route'

const ORIGINAL_SECRET = process.env.REVALIDATE_SECRET
const SECRET = 'test-revalidate-secret'

function makeRequest(
  options: {
    token?: string
    header?: 'authorization' | 'x-revalidate-secret'
    body?: string | object
  } = {}
) {
  const headers = new Headers()
  if (options.token !== undefined) {
    if (options.header === 'x-revalidate-secret') {
      headers.set('x-revalidate-secret', options.token)
    } else {
      headers.set('authorization', `Bearer ${options.token}`)
    }
  }
  const body =
    options.body === undefined
      ? undefined
      : typeof options.body === 'string'
        ? options.body
        : JSON.stringify(options.body)
  return new NextRequest('http://localhost/api/revalidate', {
    method: 'POST',
    headers,
    body,
  })
}

function revalidatedPaths(): string[] {
  return cache.revalidatePath.mock.calls.map(([path]) => path as string)
}

describe('POST /api/revalidate', () => {
  beforeEach(() => {
    process.env.REVALIDATE_SECRET = SECRET
    cache.revalidatePath.mockClear()
    cache.revalidateTag.mockClear()
  })

  afterEach(() => {
    if (ORIGINAL_SECRET === undefined) delete process.env.REVALIDATE_SECRET
    else process.env.REVALIDATE_SECRET = ORIGINAL_SECRET
  })

  it('REVALIDATE_SECRET이 비어 있으면 500으로 닫는다', async () => {
    process.env.REVALIDATE_SECRET = ''
    const res = await POST(makeRequest({ token: '' }))
    const body = await res.json()
    expect(res.status).toBe(500)
    expect(body.revalidated).toBe(false)
    expect(body.error).toBe('revalidate_secret_not_configured')
    expect(cache.revalidatePath).not.toHaveBeenCalled()
  })

  it('REVALIDATE_SECRET 자체가 없으면 500으로 닫는다', async () => {
    delete process.env.REVALIDATE_SECRET
    const res = await POST(makeRequest({ token: 'anything' }))
    expect(res.status).toBe(500)
    expect(cache.revalidatePath).not.toHaveBeenCalled()
  })

  it('토큰이 없으면 401', async () => {
    const res = await POST(makeRequest())
    const body = await res.json()
    expect(res.status).toBe(401)
    expect(body).toEqual({ revalidated: false, error: 'unauthorized' })
    expect(cache.revalidatePath).not.toHaveBeenCalled()
    expect(cache.revalidateTag).not.toHaveBeenCalled()
  })

  it('틀린 토큰은 401', async () => {
    const res = await POST(makeRequest({ token: 'wrong-secret' }))
    expect(res.status).toBe(401)
    expect(cache.revalidatePath).not.toHaveBeenCalled()
  })

  it('Bearer 토큰이 맞으면 핵심 경로와 데이터 태그를 갱신하고 200을 돌려준다', async () => {
    const res = await POST(makeRequest({ token: SECRET }))
    const body = await res.json()

    expect(res.status).toBe(200)
    expect(body.revalidated).toBe(true)
    expect(body.paths).toEqual(['/', '/keyword'])
    expect(revalidatedPaths()).toEqual(['/', '/keyword'])
    expect(Number.isNaN(Date.parse(body.timestamp))).toBe(false)

    expect(body.tags).toContain('card_news')
    for (const tag of body.tags as string[]) {
      expect(cache.revalidateTag).toHaveBeenCalledWith(tag, { expire: 0 })
    }
  })

  it('x-revalidate-secret 헤더도 토큰으로 받는다', async () => {
    const res = await POST(
      makeRequest({ token: SECRET, header: 'x-revalidate-secret' })
    )
    expect(res.status).toBe(200)
    expect(revalidatedPaths()).toEqual(['/', '/keyword'])
  })

  it('date가 있으면 핵심 경로와 그 날짜 지면 두 경로를 갱신한다', async () => {
    const res = await POST(
      makeRequest({ token: SECRET, body: { date: '2026-12-26' } })
    )
    const body = await res.json()

    expect(res.status).toBe(200)
    const expected = [
      '/',
      '/keyword',
      '/news/2026-12-26',
      '/news/2026-12-26/naver',
    ]
    expect(body.paths).toEqual(expected)
    expect(revalidatedPaths()).toEqual(expected)
  })

  it('date 형식이 틀리거나 달력에 없는 날짜면 400', async () => {
    for (const date of ['2026-12-2', '20261226', '2026-02-30', 20261226]) {
      const res = await POST(makeRequest({ token: SECRET, body: { date } }))
      const body = await res.json()
      expect(res.status).toBe(400)
      expect(body.error).toBe('invalid_date')
    }
    expect(cache.revalidatePath).not.toHaveBeenCalled()
    expect(cache.revalidateTag).not.toHaveBeenCalled()
  })

  it('허용 목록 밖의 path는 400으로 거절한다', async () => {
    const disallowed = [
      ['/api/subscribe'],
      ['/admin'],
      ['/news/2026-12-26/../admin'],
      ['/news/2026-02-30'],
      ['//evil.example.com'],
      ['/keyword/AI'],
    ]
    for (const paths of disallowed) {
      const res = await POST(makeRequest({ token: SECRET, body: { paths } }))
      const body = await res.json()
      expect(res.status).toBe(400)
      expect(body.error).toBe('invalid_paths')
    }
    expect(cache.revalidatePath).not.toHaveBeenCalled()
  })

  it('허용된 path는 핵심 경로와 함께 중복 없이 갱신한다', async () => {
    const res = await POST(
      makeRequest({
        token: SECRET,
        body: {
          date: '2026-12-26',
          paths: [
            '/news/2026-12-25',
            '/news/2026-12-26',
            '/api/naver-card/2026-12-26/0',
          ],
        },
      })
    )
    const body = await res.json()
    expect(res.status).toBe(200)
    expect(body.paths).toEqual([
      '/',
      '/keyword',
      '/news/2026-12-26',
      '/news/2026-12-26/naver',
      '/news/2026-12-25',
      '/api/naver-card/2026-12-26/0',
    ])
  })

  it('깨진 JSON·배열 본문은 400', async () => {
    for (const raw of ['{not json', '[]', '"text"', 'null']) {
      const res = await POST(makeRequest({ token: SECRET, body: raw }))
      expect(res.status).toBe(400)
      expect((await res.json()).error).toBe('invalid_body')
    }
    expect(cache.revalidatePath).not.toHaveBeenCalled()
  })

  it('paths가 배열이 아니거나 너무 많으면 400', async () => {
    const notArray = await POST(
      makeRequest({ token: SECRET, body: { paths: '/news/2026-12-26' } })
    )
    expect(notArray.status).toBe(400)

    const tooMany = await POST(
      makeRequest({
        token: SECRET,
        body: { paths: Array.from({ length: 21 }, () => '/') },
      })
    )
    expect(tooMany.status).toBe(400)

    const badItem = await POST(
      makeRequest({ token: SECRET, body: { paths: [123] } })
    )
    expect(badItem.status).toBe(400)
    expect(cache.revalidatePath).not.toHaveBeenCalled()
  })
})
