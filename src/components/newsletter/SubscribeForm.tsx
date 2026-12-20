'use client'

import { useState } from 'react'
import type { FormEvent } from 'react'
import { Mail, CheckCircle2, AlertCircle } from 'lucide-react'
import {
  SUBSCRIBE_MESSAGES,
  validateSubscribeEmail,
  type SubscribeResponse,
} from '@/lib/utils/newsletter'

type Phase = 'idle' | 'submitting' | 'done' | 'error'

/**
 * 아침 뉴스레터 이메일 구독 폼.
 * 입력→검증→/api/subscribe POST→완료/오류 상태를 한 컴포넌트에서 처리한다.
 * 지면(紙面) 규칙을 따라 색면·그림자 없이 괘선과 여백으로만 나눈다.
 */
export function SubscribeForm() {
  const [email, setEmail] = useState('')
  const [phase, setPhase] = useState<Phase>('idle')
  const [message, setMessage] = useState('')

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (phase === 'submitting') return

    const checked = validateSubscribeEmail(email)
    if (checked.error !== null) {
      setPhase('error')
      setMessage(checked.error)
      return
    }

    setPhase('submitting')
    setMessage('')

    try {
      const res = await fetch('/api/subscribe', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: checked.email }),
      })
      let data: SubscribeResponse | null = null
      try {
        data = (await res.json()) as SubscribeResponse
      } catch {
        data = null
      }

      if (res.ok && data?.ok) {
        const fallback =
          data.status === 'already'
            ? SUBSCRIBE_MESSAGES.already
            : SUBSCRIBE_MESSAGES.subscribed
        setPhase('done')
        setMessage(data.message ?? fallback)
      } else {
        setPhase('error')
        setMessage(data?.error ?? SUBSCRIBE_MESSAGES.serverError)
      }
    } catch {
      setPhase('error')
      setMessage(SUBSCRIBE_MESSAGES.serverError)
    }
  }

  function reset() {
    setEmail('')
    setMessage('')
    setPhase('idle')
  }

  if (phase === 'done') {
    return (
      <div
        role="status"
        aria-live="polite"
        className="flex flex-col gap-3 border-t border-[var(--rule)] pt-5 sm:flex-row sm:items-center sm:justify-between"
      >
        <p
          className="flex items-start gap-2 text-[0.9375rem] leading-relaxed"
          style={{ color: 'var(--text)' }}
        >
          <CheckCircle2
            size={17}
            strokeWidth={2}
            aria-hidden="true"
            className="mt-0.5 shrink-0"
            style={{ color: 'var(--green)' }}
          />
          <span>{message}</span>
        </p>
        <button
          type="button"
          onClick={reset}
          className="kicker shrink-0 text-left underline-offset-4 transition-colors hover:text-[var(--text)] hover:underline"
        >
          다른 이메일로 신청
        </button>
      </div>
    )
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="flex flex-col gap-3">
      <p className="text-sm leading-relaxed" style={{ color: 'var(--muted2)' }}>
        매일 아침 6시, 오늘의 AI 뉴스 한 통을 메일로 보내줄게. 이메일만 남기면
        돼 — 스팸은 안 보내.
      </p>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <div className="min-w-0 flex-1">
          <label
            htmlFor="newsletter-subscribe-email"
            className="kicker mb-2 block"
          >
            이메일 주소
          </label>
          <div className="flex items-center gap-2 border-b border-[var(--rule-strong)] pb-2 transition-colors focus-within:border-[var(--text)]">
            <Mail
              size={15}
              strokeWidth={2}
              aria-hidden="true"
              style={{ color: 'var(--muted)' }}
            />
            <input
              id="newsletter-subscribe-email"
              name="email"
              type="email"
              inputMode="email"
              autoComplete="email"
              spellCheck={false}
              placeholder="you@example.com"
              value={email}
              onChange={(e) => {
                setEmail(e.target.value)
                if (phase === 'error') {
                  setPhase('idle')
                  setMessage('')
                }
              }}
              disabled={phase === 'submitting'}
              aria-invalid={phase === 'error'}
              aria-describedby="newsletter-subscribe-message"
              className="w-full bg-transparent text-base outline-none placeholder:text-[var(--muted)] disabled:opacity-60"
              style={{ color: 'var(--text)' }}
            />
          </div>
        </div>

        <button
          type="submit"
          disabled={phase === 'submitting'}
          className="kicker inline-flex shrink-0 items-center justify-center gap-2 border border-[var(--rule-strong)] px-5 py-2.5 transition-colors hover:border-[var(--text)] hover:text-[var(--text)] disabled:cursor-wait disabled:opacity-50"
        >
          {phase === 'submitting' ? '보내는 중…' : '구독하기'}
        </button>
      </div>

      <p
        id="newsletter-subscribe-message"
        role={phase === 'error' ? 'alert' : 'status'}
        aria-live="polite"
        className="flex min-h-5 items-start gap-1.5 text-sm leading-relaxed"
        style={{ color: phase === 'error' ? 'var(--accent)' : 'var(--muted)' }}
      >
        {phase === 'error' && message ? (
          <>
            <AlertCircle
              size={15}
              strokeWidth={2}
              aria-hidden="true"
              className="mt-0.5 shrink-0"
            />
            <span>{message}</span>
          </>
        ) : null}
      </p>
    </form>
  )
}
