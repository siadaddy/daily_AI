-- 이메일 뉴스레터 구독자 — Supabase SQL Editor 에서 한 번 실행한다.
-- 쓰기: /api/subscribe (service-role) 전용. anon/authenticated 정책은 만들지 않는다.
-- (service-role 은 RLS 를 우회하므로 정책 없이도 insert 가능하고, 공개 읽기·쓰기는 차단된다.)

create table if not exists public.newsletter_subscribers (
  id         bigint generated always as identity primary key,
  email      text        not null,                -- 소문자로 정규화한 이메일
  source     text        not null default 'site', -- 유입 경로 (site 등)
  created_at timestamptz not null default now(),
  constraint newsletter_subscribers_email_key unique (email),
  constraint newsletter_subscribers_email_lower_check check (email = lower(email)),
  constraint newsletter_subscribers_email_len_check check (char_length(email) between 5 and 254)
);

create index if not exists newsletter_subscribers_created_at_idx
  on public.newsletter_subscribers (created_at desc);

alter table public.newsletter_subscribers enable row level security;

comment on table public.newsletter_subscribers is
  '시아아빠의 AI 데일리 이메일 뉴스레터 구독자 — /api/subscribe(service-role) 로만 쓰기';
