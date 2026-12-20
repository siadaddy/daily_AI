import { NextRequest, NextResponse } from 'next/server'
import { createAdminClient } from '@/lib/supabase/admin'
import {
  SUBSCRIBE_MESSAGES,
  validateSubscribeEmail,
} from '@/lib/utils/newsletter'

/**
 * 이메일 뉴스레터 구독 신청.
 * - 입력 검증은 클라이언트와 같은 validateSubscribeEmail() 로 서버에서 한 번 더 한다.
 * - newsletter_subscribers 는 RLS 정책 없이 서비스 롤(admin)만 쓰므로 여기서만 insert 한다.
 * - 이미 구독한 이메일은 조용히 성공(already)으로 응답해 중복 오류를 노출하지 않는다.
 */
export async function POST(req: NextRequest) {
  const contentLength = Number(req.headers.get('content-length') ?? 0)
  if (contentLength > 4096) {
    return NextResponse.json(
      { ok: false, code: 'invalid_email', error: SUBSCRIBE_MESSAGES.invalid },
      { status: 413 }
    )
  }

  let body: unknown
  try {
    body = await req.json()
  } catch {
    return NextResponse.json(
      { ok: false, code: 'invalid_email', error: SUBSCRIBE_MESSAGES.empty },
      { status: 400 }
    )
  }

  const rawEmail =
    body && typeof body === 'object'
      ? (body as { email?: unknown }).email
      : undefined
  const checked = validateSubscribeEmail(rawEmail)
  if (checked.error !== null) {
    return NextResponse.json(
      { ok: false, code: 'invalid_email', error: checked.error },
      { status: 400 }
    )
  }
  const email = checked.email

  let supabase: ReturnType<typeof createAdminClient>
  try {
    supabase = createAdminClient()
  } catch (e) {
    console.error('[subscribe] Supabase admin client unavailable', e)
    return NextResponse.json(
      {
        ok: false,
        code: 'server_error',
        error: SUBSCRIBE_MESSAGES.serverError,
      },
      { status: 500 }
    )
  }

  try {
    const { data: existing, error: selectError } = await supabase
      .from('newsletter_subscribers')
      .select('id')
      .eq('email', email)
      .maybeSingle()

    if (selectError) {
      console.error('[subscribe] select failed', selectError.message)
      return NextResponse.json(
        {
          ok: false,
          code: 'server_error',
          error: SUBSCRIBE_MESSAGES.serverError,
        },
        { status: 500 }
      )
    }

    if (existing) {
      return NextResponse.json({
        ok: true,
        status: 'already',
        message: SUBSCRIBE_MESSAGES.already,
      })
    }

    const { error: insertError } = await supabase
      .from('newsletter_subscribers')
      .insert({ email, source: 'site' })

    if (insertError) {
      // 동시에 같은 이메일이 들어온 경우(unique 위반)는 이미 구독으로 처리
      if ((insertError as { code?: string }).code === '23505') {
        return NextResponse.json({
          ok: true,
          status: 'already',
          message: SUBSCRIBE_MESSAGES.already,
        })
      }
      console.error('[subscribe] insert failed', insertError.message)
      return NextResponse.json(
        {
          ok: false,
          code: 'server_error',
          error: SUBSCRIBE_MESSAGES.serverError,
        },
        { status: 500 }
      )
    }

    return NextResponse.json(
      {
        ok: true,
        status: 'subscribed',
        message: SUBSCRIBE_MESSAGES.subscribed,
      },
      { status: 201 }
    )
  } catch (e) {
    console.error('[subscribe] unexpected error', e)
    return NextResponse.json(
      {
        ok: false,
        code: 'server_error',
        error: SUBSCRIBE_MESSAGES.serverError,
      },
      { status: 500 }
    )
  }
}
