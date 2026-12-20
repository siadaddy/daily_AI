import { describe, it, expect } from 'vitest'
import {
  normalizeEmail,
  isValidEmail,
  validateSubscribeEmail,
  SUBSCRIBE_MESSAGES,
} from './newsletter'

describe('normalizeEmail', () => {
  it('앞뒤 공백을 제거하고 소문자로 바꾼다', () => {
    expect(normalizeEmail('  User@Example.COM ')).toBe('user@example.com')
  })

  it('문자열이 아니면 빈 문자열을 반환한다', () => {
    expect(normalizeEmail(undefined)).toBe('')
    expect(normalizeEmail(null)).toBe('')
    expect(normalizeEmail(123)).toBe('')
  })
})

describe('isValidEmail', () => {
  it('일반적인 이메일 형식은 유효하다', () => {
    expect(isValidEmail('user@example.com')).toBe(true)
    expect(isValidEmail('first.last+news@sub.example.co.kr')).toBe(true)
    expect(isValidEmail('a_b-c@my-domain.io')).toBe(true)
  })

  it('형식이 어긋나면 무효다', () => {
    expect(isValidEmail('')).toBe(false)
    expect(isValidEmail('user')).toBe(false)
    expect(isValidEmail('user@')).toBe(false)
    expect(isValidEmail('@example.com')).toBe(false)
    expect(isValidEmail('user@example')).toBe(false)
    expect(isValidEmail('user@exa mple.com')).toBe(false)
    expect(isValidEmail('user@@example.com')).toBe(false)
    expect(isValidEmail('.user@example.com')).toBe(false)
    expect(isValidEmail('user.@example.com')).toBe(false)
    expect(isValidEmail('u..ser@example.com')).toBe(false)
    expect(isValidEmail('user@example..com')).toBe(false)
  })

  it('너무 긴 이메일은 무효다', () => {
    const longLocal = 'a'.repeat(65) + '@example.com'
    expect(isValidEmail(longLocal)).toBe(false)
    const longTotal = 'a'.repeat(64) + '@' + 'b'.repeat(190) + '.com'
    expect(isValidEmail(longTotal)).toBe(false)
  })

  it('대문자가 섞이면 정규화 전에는 무효지만 정규화 후 유효하다', () => {
    expect(isValidEmail('User@Example.com')).toBe(false)
    expect(isValidEmail(normalizeEmail('User@Example.com'))).toBe(true)
  })
})

describe('validateSubscribeEmail', () => {
  it('통과하면 정규화된 이메일을 반환한다', () => {
    const r = validateSubscribeEmail('  Case.Sensitive@Example.COM ')
    expect(r.error).toBeNull()
    expect(r.email).toBe('case.sensitive@example.com')
  })

  it('빈 값이면 입력 안내를 돌려준다', () => {
    const r = validateSubscribeEmail('   ')
    expect(r.email).toBeNull()
    expect(r.error).toBe(SUBSCRIBE_MESSAGES.empty)
  })

  it('형식 오류면 친근한 오류 메시지를 돌려준다', () => {
    const r = validateSubscribeEmail('not-an-email')
    expect(r.email).toBeNull()
    expect(r.error).toBe(SUBSCRIBE_MESSAGES.invalid)
  })

  it('길이 초과면 길이 안내를 돌려준다', () => {
    const r = validateSubscribeEmail(
      'a'.repeat(60) + '@' + 'b'.repeat(190) + '.com'
    )
    expect(r.email).toBeNull()
    expect(r.error).toBe(SUBSCRIBE_MESSAGES.tooLong)
  })

  it('문자열이 아닌 입력도 오류로 처리한다', () => {
    expect(validateSubscribeEmail(undefined).error).toBe(
      SUBSCRIBE_MESSAGES.empty
    )
    expect(validateSubscribeEmail({}).error).toBe(SUBSCRIBE_MESSAGES.empty)
  })
})
