import { describe, it, expect, vi, beforeEach } from 'vitest'
import { NextRequest } from 'next/server'
import { SUBSCRIBE_MESSAGES } from '@/lib/utils/newsletter'

const h = vi.hoisted(() => {
  const state = {
    selectResult: { data: null as unknown, error: null as unknown },
    insertResult: { error: null as unknown },
  }
  const from = () => ({
    select: () => ({
      eq: () => ({
        maybeSingle: async () => state.selectResult,
      }),
    }),
    insert: async () => state.insertResult,
  })
  return { state, from }
})

vi.mock('@/lib/supabase/admin', () => ({
  createAdminClient: () => ({ from: h.from }),
}))

import { POST } from './route'

function makeRequest(body: string | object) {
  return new NextRequest('http://localhost/api/subscribe', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: typeof body === 'string' ? body : JSON.stringify(body),
  })
}

describe('POST /api/subscribe', () => {
  beforeEach(() => {
    h.state.selectResult = { data: null, error: null }
    h.state.insertResult = { error: null }
  })

  it('새 이메일은 소문자로 저장하고 구독 완료를 돌려준다', async () => {
    const res = await POST(makeRequest({ email: '  New@Example.COM ' }))
    const body = await res.json()
    expect(res.status).toBe(201)
    expect(body).toEqual({
      ok: true,
      status: 'subscribed',
      message: SUBSCRIBE_MESSAGES.subscribed,
    })
  })

  it('이미 구독한 이메일은 중복 오류 대신 already로 응답한다', async () => {
    h.state.selectResult = { data: { id: 1 }, error: null }
    const res = await POST(makeRequest({ email: 'again@example.com' }))
    const body = await res.json()
    expect(res.status).toBe(200)
    expect(body.ok).toBe(true)
    expect(body.status).toBe('already')
    expect(body.message).toBe(SUBSCRIBE_MESSAGES.already)
  })

  it('동시 신청으로 유니크 위반(23505)이 나도 already로 처리한다', async () => {
    h.state.insertResult = { error: { code: '23505', message: 'duplicate' } }
    const res = await POST(makeRequest({ email: 'race@example.com' }))
    const body = await res.json()
    expect(res.status).toBe(200)
    expect(body.status).toBe('already')
  })

  it('형식이 틀린 이메일은 400과 친근한 오류를 돌려준다', async () => {
    const res = await POST(makeRequest({ email: 'not-an-email' }))
    const body = await res.json()
    expect(res.status).toBe(400)
    expect(body.ok).toBe(false)
    expect(body.code).toBe('invalid_email')
    expect(body.error).toBe(SUBSCRIBE_MESSAGES.invalid)
  })

  it('빈 이메일·깨진 JSON도 400으로 처리한다', async () => {
    const empty = await POST(makeRequest({ email: '   ' }))
    expect(empty.status).toBe(400)
    expect((await empty.json()).error).toBe(SUBSCRIBE_MESSAGES.empty)

    const broken = await POST(makeRequest('{not json'))
    expect(broken.status).toBe(400)
    expect((await broken.json()).error).toBe(SUBSCRIBE_MESSAGES.empty)
  })

  it('DB 오류가 나면 원문을 숨기고 일반 오류 메시지를 돌려준다', async () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {})
    try {
      h.state.insertResult = {
        error: { code: 'XX000', message: 'internal detail' },
      }
      const res = await POST(makeRequest({ email: 'db@example.com' }))
      const body = await res.json()
      expect(res.status).toBe(500)
      expect(body.ok).toBe(false)
      expect(body.error).toBe(SUBSCRIBE_MESSAGES.serverError)
      expect(JSON.stringify(body)).not.toContain('internal detail')
    } finally {
      spy.mockRestore()
    }
  })
})
