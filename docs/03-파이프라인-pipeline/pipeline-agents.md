---
title: "pipeline/agents 모듈"
source_paths:
  - pipeline/agents/planner.py
  - pipeline/agents/writer.py
  - pipeline/agents/designer.py
  - pipeline/agents/music_curator.py
  - pipeline/agents/supabase_logger.py
tags: [pipeline, agents]
last_reviewed: 2026-12-20
status: 확인됨
related:
  - "[[pipeline-개요]]"
  - "[[pipeline-utils]]"
---

# pipeline/agents 모듈

5개 파일이 각각 독립된 책임과 쓰는 테이블을 가진다 — 아래 `##`가 각 파일에 대응하므로
`grep`으로 특정 파일의 문서만 찾을 수 있다.

## planner.py
콘텐츠 브리프 작성. `_load_recent_used_titles(days=3)`으로 최근 3일간 [[card_news]]에 쓰인
헤드라인을 조회해 **중복 소재를 피한다**. Gemini(`ask_gemini`)에 JSON만 출력하도록 지시하는
시스템 프롬프트를 사용. [[pipeline-utils#agent_memory|agent_memory]]의 `remember`/`get_hints`로
과거 실행 힌트를 프롬프트에 반영.

## writer.py
카드뉴스 5개 + 블로그 아티클 작성. "시아아빠"(40대 직장인, BMW 딜러) 페르소나로 반말 카톡체
글쓰기 — 시스템 프롬프트에 "같은 표현 반복 금지", "레이블 달지 마", "한국어·영어만(외국어 금지)"
등 세세한 톤 규칙이 명시되어 있다. `BLACKLIST` 배열로 "와 이거 실화야", "레전드네" 같은
클리셰 표현을 명시적으로 금지 — [[pipeline-utils#quality_tracker|quality_tracker]]가 이
블랙리스트 위반을 학습 이슈로 추적한다.

## designer.py
카드뉴스 이미지 5장 생성 → Supabase Storage 업로드. 시스템 프롬프트가 사이트의 **Editorial Dark**
디자인에 맞는 차분한 다크 에디토리얼 매거진 화보 스타일(짙은 차콜·미드나잇 네이비 바탕, 매트
인쇄 질감, 따뜻한 아이보리 하이라이트에 앰버·잉크 레드·잉크 블루·에메랄드 절제된 포인트;
The Economist / Monocle / Wired 커버 일러스트풍)을 지정한다. 5장이 "빛나는 회로·도시"
클리셰로 겹치지 않도록 카드마다 다른 구도(매크로 오브젝트 클로즈업, 건축/공간 구성, 미니멀
아이소메트릭 디오라마, 추상 기하 은유, 스튜디오·자연광 정물)를 돌아가며 쓰도록 지시하고,
네온 글로우·쨍한 색·폭발/참혹한 장면은 금지한다. 텍스트·로고·워터마크 금지, 영어 프롬프트,
70단어 이내로 제한. HF FLUX → OpenAI → PIL(같은 다크 에디토리얼 팔레트) 순 폴백.

## music_curator.py
장르별 플레이리스트를 큐레이션해 **Supabase**(`card_news`와 마찬가지로 `agent_memories`,
그리고 아마도 별도 음악 테이블)에 저장. `GENRE_PROMPTS`로 12개 이상 장르(2000s힙합, K-pop,
여성발라드 등)를 각각 10곡씩 분리 호출 — JSON 응답이 한 번에 너무 길면 잘리는 문제를 피하기
위한 설계. [[ai-crew-개요|ai-crew/agents/music_curator.py]]와 이름이 같지만 **완전히 다른
저장 대상**을 쓴다 — 자세한 차이는 [[ai-crew-개요]] 참고.

## supabase_logger.py
`agents`/`logs` 테이블(→ [[agents-logs]]) write 헬퍼. `AGENT_IDS` 딕셔너리가 한글 표시명
(예: `박기획`)을 테이블 upsert 키(`planner`)로 매핑한다. [[office]] 탭의 실시간 모니터링이
이 테이블을 구독하므로, 새 에이전트를 추가하면 이 매핑도 함께 갱신해야 한다.

## 제거된 에이전트: weekly_trend.py (2026-09-04)
매주 월요일 Gemini로 주간 브리핑을 만들어 [[weekly_reports]]에 저장하려 했으나,
테이블에 없는 컬럼(`week_summary`, `sections`, `top_headlines` 등)을 POST해
**저장이 매주 실패하고 있었다**. 같은 테이블을 웹앱 크론([[reports-generate]])이
이미 주간·월간 모두 채우고 있어 중복이기도 해서 제거했다.

다만 이 에이전트가 웹앱보다 나았던 점 두 가지는 웹앱 쪽으로 흡수했다.
- 분야별 심층 섹션(`sections`) → `weekly_reports.raw_data.sections`
- 건수를 LLM에게 세게 하지 않고 **코드로 집계** → `src/lib/utils/category-stats.ts`

`agent_memories`의 `AI주간트렌드` 행은 과거 기록으로 남아 있으며 `/agents` 페이지에서
계속 조회된다(신규 기록은 더 이상 쌓이지 않는다).

## 관련 문서
- [[pipeline-개요]] · [[pipeline-utils]]
- [[card_news]] · [[news_trends]] · [[agents-logs]] · [[weekly_reports]]
