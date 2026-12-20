"""이작가 품질 검사 — 당일 글 간 반복(비유 재사용) 차단과 팩트 가드.

실제 Gemini/Groq 는 부르지 않는다: ask_gemini 를 가짜로 바꿔 끼운다.
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agents import writer  # noqa: E402

HASHTAGS = "\n\n#테스트 #뉴스 #AI #경제 #기술 #트렌드 #데일리 #오늘"


def _caption(body: str) -> str:
    return f"{body}{HASHTAGS}"


class CrossRepetitionTest(unittest.TestCase):
    def test_detects_same_metaphor_across_articles(self):
        # 2026-12-20 실제 사례: 카드뉴스와 편집장 리뷰에 같은 비유가 동시에 등장
        prior = "바쁜 핑계로 마지막 검수를 건너뛰면 끝없는 수정 지옥이 펼쳐지는 것처럼 말이야."
        text = (
            "바쁜 핑계로 놓친 마지막 검수 한 번이 결국 끝없는 수정 지옥을 만드는 것처럼 말이야."
        )
        hits = writer._detect_cross_repetition(text, [prior])
        self.assertTrue(hits)
        self.assertTrue(any("지옥" in (h[3] or "") or "핑계" in (h[3] or "") for h in hits))

    def test_unrelated_articles_do_not_trigger(self):
        prior = "사이버트럭 중고 시세가 신차 가격을 넘어섰다는 데이터가 나왔어."
        text = "새만금 수변도시에 인공지능 특화 시범도시 협의체가 출범했어."
        self.assertEqual(writer._detect_cross_repetition(text, [prior]), [])

    def test_single_generic_bigram_does_not_trigger(self):
        prior = "앤트로픽이 기업용 AI 시장 공략을 넓히고 있어."
        text = "구글이 AI 시장에서 새 모델을 공개했어."
        self.assertEqual(writer._detect_cross_repetition(text, [prior]), [])

    def test_quality_check_reports_cross_repetition_issue(self):
        prior = "바쁜 핑계로 마지막 검수를 건너뛰면 끝없는 수정 지옥이 펼쳐지는 것처럼 말이야."
        text = _caption(
            "바쁜 핑계로 놓친 마지막 검수 한 번이 결국 끝없는 수정 지옥을 만드는 것처럼 말이야."
        )
        result = writer.quality_check(text, prior_texts=[prior])
        self.assertFalse(result["passed"])
        self.assertTrue(any("당일 글 간 반복" in i for i in result["issues"]))
        self.assertTrue(any("이미 쓴 문장·비유" in h for h in result["hints"]))


class FactGuardTest(unittest.TestCase):
    def test_private_company_target_price_is_flagged(self):
        text = (
            "📈 목표주가 300달러라는 숫자가 달성되면서 시장의 판도가 완전히 달라지고 있어. "
            "앤트로픽이 월가에서 최고 300달러를 기록하며 기업용 AI 시장 선점에 속도를 내는 중이야."
        )
        facts = "앤트로픽이 기업용 AI 시장에서 입지를 넓히고 있다."
        issues = writer._fact_issues(text, facts)
        self.assertTrue(any("비상장사" in i for i in issues))
        self.assertTrue(any("300달러" in i for i in issues))

    def test_number_not_in_source_facts_is_flagged(self):
        text = "새만금 사업에 5조원을 들여 AI 특화 시범도시를 만든다."
        facts = "새만금개발청이 AI 특화 시범도시 지원협의체를 출범했다."
        issues = writer._fact_issues(text, facts)
        self.assertTrue(any("원문에 없는 수치" in i for i in issues))

    def test_number_from_source_facts_passes(self):
        text = "사이버트럭은 지난해 판매량이 2만237대로 48.1% 급감했어."
        facts = "콕스오토모티브에 따르면 지난해 판매량은 2만237대로 48.1% 급감했다."
        self.assertEqual(writer._fact_issues(text, facts), [])

    def test_listed_company_price_matching_source_passes(self):
        text = "엔비디아 주가가 180달러를 기록했다."
        facts = "엔비디아 주가가 180달러를 기록했다."
        self.assertEqual(writer._fact_issues(text, facts), [])

    def test_quality_check_emits_fact_hint(self):
        text = _caption("앤트로픽의 목표주가가 300달러에 달했다는 소식이야.")
        result = writer.quality_check(
            text, source_facts="앤트로픽이 새 기업용 AI 모델을 공개했다."
        )
        self.assertFalse(result["passed"])
        self.assertTrue(any(i.startswith("팩트 경고") for i in result["issues"]))
        self.assertTrue(any("팩트 위반" in h for h in result["hints"]))


class GenerateWithQualityTest(unittest.TestCase):
    def test_cross_repetition_triggers_regeneration_with_hint(self):
        prior = "바쁜 핑계로 마지막 검수를 건너뛰면 끝없는 수정 지옥이 펼쳐지는 것처럼 말이야."
        repeated = _caption(
            "바쁜 핑계로 놓친 마지막 검수 한 번이 결국 끝없는 수정 지옥을 만드는 것처럼 말이야."
        )
        fresh = _caption("이 수치 보고 두 번 읽었어. 판매량이 반토막 났는데 중고 몸값은 올랐어.")
        prompts = []

        def fake_ask(prompt, **kw):
            prompts.append(prompt)
            return repeated if len(prompts) == 1 else fresh

        with mock.patch.object(writer, "ask_gemini", side_effect=fake_ask), \
                mock.patch.object(writer.time, "sleep", return_value=None):
            text, retries, issues = writer._generate_with_quality(
                "원래 프롬프트", "", "카드2", max_tokens=100, temperature=0.7,
                prior_texts=[prior],
            )

        self.assertEqual(retries, 1)
        self.assertEqual(text, fresh)
        self.assertIn("겹침", prompts[1])
        self.assertTrue(any("당일 글 간 반복" in i for i in issues))

    def test_fact_violation_triggers_regeneration_with_hint(self):
        bad = _caption("앤트로픽이 월가 목표주가 300달러를 달성하며 기업용 AI 시장을 이끌고 있어.")
        good = _caption("앤트로픽이 새 기업용 AI 모델을 내놓으며 기업 시장 공략을 넓히고 있어.")
        facts = "앤트로픽이 새 기업용 AI 모델을 공개했다."
        prompts = []

        def fake_ask(prompt, **kw):
            prompts.append(prompt)
            return bad if len(prompts) == 1 else good

        with mock.patch.object(writer, "ask_gemini", side_effect=fake_ask), \
                mock.patch.object(writer.time, "sleep", return_value=None):
            text, retries, issues = writer._generate_with_quality(
                "원래 프롬프트", "", "카드3", max_tokens=100, temperature=0.7,
                source_facts=facts,
            )

        self.assertEqual(retries, 1)
        self.assertEqual(text, good)
        self.assertIn("팩트 위반", prompts[1])
        self.assertTrue(any("팩트 경고" in i for i in issues))


class RunDayAwareTest(unittest.TestCase):
    """run() 이 앞 카드·기존 발행분의 문장을 블로그 프롬프트와 검사에 넘기는지."""

    def test_blog_avoids_card_metaphor_and_existing_texts_seed_prompt(self):
        shared = "바쁜 핑계로 마지막 검수를 건너뛰면 끝없는 수정 지옥이 펼쳐지는 것처럼 말이야."
        card_body = "사이버트럭 중고 몸값이 신차 가격을 넘어섰어. 거래가 활발하게 이뤄지고 있지."
        blog_bad_body = (
            "테스트 제목 그대로 배달 오토바이 출입 통제가 심해지고 있어. "
            "바쁜 핑계로 놓친 마지막 검수 한 번이 끝없는 수정 지옥을 만들었지."
        )
        blog_good_body = (
            "테스트 제목 그대로 아파트 단지 출입 통제가 도마에 올랐어. "
            "현장에서 일하는 사람들의 목소리를 직접 들어볼 필요가 있어."
        )
        calls = []

        def fake_ask(prompt, **kw):
            calls.append(prompt)
            if "인스타그램 카드뉴스" in prompt:
                return _caption(card_body)
            if "블로그 글 한 편" in prompt:
                if "겹침" in prompt:
                    return _caption(blog_good_body)
                return _caption(blog_bad_body)
            if "오늘 글 쓰면서" in prompt:
                return "오늘은 비유를 새롭게 써봤어."
            return "테스트"

        brief = {
            "instagram": [
                {
                    "headline": "사이버트럭 중고 몸값 반전",
                    "angle": "감가상각이 깨진다",
                    "tone": "정보전달",
                    "reader_insight": "중고 시세를 눈여겨봐.",
                    "source_facts": "사이버트럭 중고가가 신차 가격을 넘었다.",
                }
            ],
            "blog": {
                "title": "테스트 제목",
                "main_points": ["배경", "내용", "해석"],
                "source_facts": "청담르엘 배달 오토바이 출입 통제 논란.",
            },
        }

        with mock.patch.object(writer, "ask_gemini", side_effect=fake_ask), \
                mock.patch.object(writer.time, "sleep", return_value=None), \
                mock.patch("utils.quality_tracker.get_adaptive_hints", return_value=""), \
                mock.patch("utils.quality_tracker.record_run", return_value=None), \
                mock.patch("utils.agent_memory.get_hints", return_value=""), \
                mock.patch("utils.agent_memory.get_persona", return_value="테스트"), \
                mock.patch("utils.agent_memory.get_diary", return_value=[]), \
                mock.patch("utils.agent_memory.add_diary", return_value=None), \
                mock.patch("utils.agent_memory.should_update_persona", return_value=False), \
                mock.patch("utils.agent_memory.update_persona", return_value=None):
            result = writer.run(brief, prior_texts=[shared])

        blog_prompts = [p for p in calls if "블로그 글 한 편" in p]
        self.assertEqual(len(blog_prompts), 2)  # 1차는 반복으로 재생성
        self.assertIn("오늘 다른 글에서 이미 쓴 문장·비유", blog_prompts[0])
        self.assertIn("끝없는 수정 지옥", blog_prompts[0])
        self.assertIn("겹침", blog_prompts[1])
        self.assertEqual(result["article"].count(blog_good_body[:20]), 1)
        # 기존 발행분의 도입부도 새 카드의 회피 목록으로 들어간다
        card_prompt = next(p for p in calls if "인스타그램 카드뉴스" in p)
        self.assertIn("오늘 다른 글에서 이미 쓴 문장·비유", card_prompt)


if __name__ == "__main__":
    unittest.main()
