import { createHash, timingSafeEqual } from 'node:crypto'
import { NextRequest, NextResponse } from 'next/server'
import { revalidatePath, revalidateTag } from 'next/cache'
import { isValidDate } from '@/lib/dates'

/**
 * 온디맨드 재검증 — 발행 파이프라인이 06:00 KST 발행을 마친 뒤 한 번 호출한다.
 *
 * 페이지의 `revalidate = false`(시간 기반 재검증 끄기)와 짝을 이룬다.
 * 크롤러가 아무리 자주 와도 ISR 쓰기가 생기지 않고, 발행 시점에만
 * 캐시를 무효화해 다음 방문에서 새 지면을 다시 그린다.
 *
 * 인증: `Authorization: Bearer <REVALIDATE_SECRET>` 또는
 * `x-revalidate-secret: <REVALIDATE_SECRET>` — 시크릿이 없으면 500으로 닫는다.
 *
 * 본문(선택): `{ "date": "YYYY-MM-DD", "paths": ["/news/2026-12-26"] }`
 * - `date`가 있으면 그 날짜의 지면 경로(`/news/{date}`, `/news/{date}/naver`)도 갱신한다.
 * - `paths`는 허용 목록에 맞는 경로만 받는다 (임의 경로 주입 차단).
 */

/** 날짜와 무관하게 항상 갱신하는 핵심 경로 */
const CORE_PATHS = ['/', '/keyword'] as const

/**
 * 하루 1회 발행으로 바뀌는 데이터 캐시 태그 — 각 fetcher의 `tags` 옵션과 같은 이름.
 * 페이지를 다시 그릴 때 이전에 캐시된 빈 결과(발행 전 "준비 중" 등)를
 * 그대로 쓰지 않도록 함께 만료시킨다.
 */
const DATA_TAGS = [
  'card_news',
  'articles',
  'news_cards',
  'news_trends',
  'naver-screens',
  'content-dates',
  'top-keywords',
  'news-by-keyword',
] as const

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/

/** `paths`로 허용하는 경로 — 지면·키워드 인덱스·카드 이미지만 */
const ALLOWED_PATH_PATTERNS: RegExp[] = [
  /^\/$/,
  /^\/keyword$/,
  /^\/news\/\d{4}-\d{2}-\d{2}$/,
  /^\/news\/\d{4}-\d{2}-\d{2}\/naver$/,
  /^\/api\/naver-card\/\d{4}-\d{2}-\d{2}\/\d$/,
]

const MAX_EXTRA_PATHS = 20

function safeEqual(a: string, b: string): boolean {
  // 길이가 달라도 timingSafeEqual이 예외를 내지 않도록 해시로 고정 길이를 만든다
  const ha = createHash('sha256').update(a).digest()
  const hb = createHash('sha256').update(b).digest()
  return timingSafeEqual(ha, hb)
}

function extractToken(req: NextRequest): string | null {
  const auth = req.headers.get('authorization')
  if (auth) {
    const match = auth.match(/^Bearer\s+(.+)$/i)
    if (match) return match[1].trim()
  }
  const direct = req.headers.get('x-revalidate-secret')
  if (direct) return direct.trim()
  return null
}

function isAuthorized(req: NextRequest, secret: string): boolean {
  const token = extractToken(req)
  if (!token) return false
  return safeEqual(token, secret)
}

function isAllowedPath(path: string): boolean {
  if (!ALLOWED_PATH_PATTERNS.some((re) => re.test(path))) return false
  // 경로에 들어 있는 날짜 구간도 실제 달력에 있는 날짜여야 한다
  const date = path.match(/\d{4}-\d{2}-\d{2}/)?.[0]
  return date ? isValidDate(date) : true
}

function badRequest(error: string) {
  return NextResponse.json({ revalidated: false, error }, { status: 400 })
}

export async function POST(req: NextRequest) {
  const secret = process.env.REVALIDATE_SECRET
  if (!secret || secret.trim() === '') {
    return NextResponse.json(
      { revalidated: false, error: 'revalidate_secret_not_configured' },
      { status: 500 }
    )
  }

  if (!isAuthorized(req, secret)) {
    return NextResponse.json(
      { revalidated: false, error: 'unauthorized' },
      { status: 401 }
    )
  }

  // 본문은 선택 — 비어 있으면 핵심 경로만 갱신한다
  let raw: string
  try {
    raw = await req.text()
  } catch {
    return badRequest('invalid_body')
  }

  let body: { date?: unknown; paths?: unknown } = {}
  if (raw.trim() !== '') {
    try {
      const parsed: unknown = JSON.parse(raw)
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        return badRequest('invalid_body')
      }
      body = parsed as { date?: unknown; paths?: unknown }
    } catch {
      return badRequest('invalid_body')
    }
  }

  let date: string | null = null
  if (body.date !== undefined && body.date !== null) {
    if (
      typeof body.date !== 'string' ||
      !DATE_RE.test(body.date) ||
      !isValidDate(body.date)
    ) {
      return badRequest('invalid_date')
    }
    date = body.date
  }

  const extraPaths: string[] = []
  if (body.paths !== undefined && body.paths !== null) {
    if (!Array.isArray(body.paths) || body.paths.length > MAX_EXTRA_PATHS) {
      return badRequest('invalid_paths')
    }
    for (const path of body.paths) {
      if (typeof path !== 'string' || !isAllowedPath(path)) {
        return badRequest('invalid_paths')
      }
      extraPaths.push(path)
    }
  }

  const paths = Array.from(
    new Set<string>([
      ...CORE_PATHS,
      ...(date ? [`/news/${date}`, `/news/${date}/naver`] : []),
      ...extraPaths,
    ])
  )

  for (const path of paths) revalidatePath(path)
  for (const tag of DATA_TAGS) revalidateTag(tag, { expire: 0 })

  return NextResponse.json({
    revalidated: true,
    paths,
    tags: [...DATA_TAGS],
    timestamp: new Date().toISOString(),
  })
}
