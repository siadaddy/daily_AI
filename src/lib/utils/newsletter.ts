/**
 * 이메일 뉴스레터 구독 — 입력 정규화·검증과 안내 문구.
 * 클라이언트(폼)와 서버(/api/subscribe)가 같은 규칙을 쓰도록 한곳에 둔다.
 */

export const SUBSCRIBE_LIMITS = {
  email: 254,
  local: 64,
} as const

export const SUBSCRIBE_MESSAGES = {
  empty: '이메일 주소를 먼저 넣어줘.',
  invalid: '이메일 형식이 조금 어색한데, 한 번만 더 확인해줘.',
  tooLong: '이메일이 너무 길어. 254자 이하로 넣어줘.',
  subscribed: '구독 완료! 내일 아침 6시에 첫 편 보내줄게 ☕',
  already: '이미 구독 중이야. 내일 아침에도 똑같이 보내줄게 ☕',
  serverError: '지금은 신청을 받기 어려워. 잠깐 뒤에 다시 시도해줘.',
} as const

export type SubscribeStatus = 'subscribed' | 'already'

export interface SubscribeResponse {
  ok: boolean
  status?: SubscribeStatus
  message?: string
  error?: string
  code?: string
}

// 도메인은 점으로 나뉜 라벨(하이픈 허용)이 최소 하나 있어야 한다.
const EMAIL_RE =
  /^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/

/** 앞뒤 공백 제거 + 소문자 정규화. 문자열이 아니면 빈 문자열. */
export function normalizeEmail(raw: unknown): string {
  if (typeof raw !== 'string') return ''
  return raw.trim().toLowerCase()
}

/** 정규화된(소문자) 이메일 형식인지 검사한다. */
export function isValidEmail(email: string): boolean {
  if (typeof email !== 'string') return false
  if (email.length > SUBSCRIBE_LIMITS.email) return false
  const [local, domain] = email.split('@')
  if (!local || !domain) return false
  if (local.length > SUBSCRIBE_LIMITS.local) return false
  if (local.startsWith('.') || local.endsWith('.') || local.includes('..')) {
    return false
  }
  if (domain.startsWith('.') || domain.endsWith('.') || domain.includes('..')) {
    return false
  }
  return EMAIL_RE.test(email)
}

export type EmailCheck =
  | { email: string; error: null }
  | { email: null; error: string }

/**
 * 구독 신청 이메일을 정규화하고 검증한다.
 * 통과하면 { email }, 실패하면 시아아빠 톤의 { error } 를 돌려준다.
 */
export function validateSubscribeEmail(raw: unknown): EmailCheck {
  const email = normalizeEmail(raw)
  if (!email) {
    return { email: null, error: SUBSCRIBE_MESSAGES.empty }
  }
  if (email.length > SUBSCRIBE_LIMITS.email) {
    return { email: null, error: SUBSCRIBE_MESSAGES.tooLong }
  }
  if (!isValidEmail(email)) {
    return { email: null, error: SUBSCRIBE_MESSAGES.invalid }
  }
  return { email, error: null }
}
