"""카드뉴스 이미지 생성 폴백 — 모델이 사라져도(gpt-image-1.5 사례) 다음 후보로 넘어가는지.

실제 OpenAI/HF 를 부르지 않는다: 가짜 openai 모듈과 가짜 requests 를 주입한다.
"""
import base64
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

PNG = base64.b64encode(b"x" * 2000).decode()


class _Err(Exception):
    def __init__(self, msg, status_code=None):
        super().__init__(msg)
        self.status_code = status_code


def _fake_openai(behaviour, live_models=()):
    """behaviour(model) -> 응답 또는 예외 던지기. 호출된 모델을 calls 에 기록."""
    calls: list[str] = []

    class _Images:
        def generate(self, model, **kw):
            calls.append(model)
            return behaviour(model)

    class _Models:
        def list(self):
            return [types.SimpleNamespace(id=m) for m in live_models]

    class OpenAI:
        def __init__(self, api_key=None):
            self.images, self.models = _Images(), _Models()

    mod = types.ModuleType("openai")
    mod.OpenAI = OpenAI
    return mod, calls


def _ok(_model):
    return types.SimpleNamespace(data=[types.SimpleNamespace(b64_json=PNG)])


class OpenAIFallbackTest(unittest.TestCase):
    def setUp(self):
        for k in ("GEMINI_API_KEY", "GROQ_API_KEY"):
            os.environ.setdefault(k, "x")
        from agents import designer
        self.d = designer
        self.d._OPENAI_API_KEY = "sk-test"
        self.d._openai_ok_model = None
        self.d._openai_bad_models.clear()
        os.environ.pop("OPENAI_IMAGE_MODEL", None)

    def _run(self, behaviour, live=()):
        mod, calls = _fake_openai(behaviour, live)
        with mock.patch.dict(sys.modules, {"openai": mod}):
            out = self.d._generate_image_openai("a car")
        return out, calls

    def test_skips_dead_model_and_remembers_working_one(self):
        def behaviour(model):
            if model != "gpt-image-1":
                raise _Err(f"Error code: 400 - The model '{model}' does not exist.", 400)
            return _ok(model)

        out, calls = self._run(behaviour)
        self.assertIsNotNone(out)
        self.assertEqual(calls, ["gpt-image-2", "gpt-image-1.5", "gpt-image-1"])
        self.assertEqual(self.d._openai_ok_model, "gpt-image-1")

        # 다음 이미지는 헤매지 않고 확정 모델부터 쓴다
        out2, calls2 = self._run(behaviour)
        self.assertIsNotNone(out2)
        self.assertEqual(calls2, ["gpt-image-1"])

    def test_env_override_goes_first(self):
        os.environ["OPENAI_IMAGE_MODEL"] = "gpt-image-9"
        out, calls = self._run(_ok)
        self.assertIsNotNone(out)
        self.assertEqual(calls, ["gpt-image-9"])

    def test_transient_error_does_not_burn_through_models(self):
        """429 같은 일시 오류에 모델을 줄줄이 '사용 불가'로 낙인찍으면 안 된다."""
        def behaviour(model):
            raise _Err("Rate limit reached", 429)

        out, calls = self._run(behaviour)
        self.assertIsNone(out)
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.d._openai_bad_models, set())

    def test_discovers_live_models_when_all_candidates_dead(self):
        def behaviour(model):
            if model == "gpt-image-7":
                return _ok(model)
            raise _Err(f"The model '{model}' does not exist.", 404)

        out, calls = self._run(behaviour, live=["gpt-image-7", "gpt-image-1"])
        self.assertIsNotNone(out)
        self.assertEqual(calls[-1], "gpt-image-7")

    def test_safety_rejection_retries_once_with_neutral_prompt(self):
        prompts = []

        def behaviour(model):
            return _ok(model)

        mod, calls = _fake_openai(behaviour)
        n = {"i": 0}
        orig = mod.OpenAI

        class Wrapped(orig):
            def __init__(self, api_key=None):
                super().__init__(api_key)
                inner = self.images.generate

                def gen(model, prompt=None, **kw):
                    prompts.append(prompt)
                    n["i"] += 1
                    if n["i"] == 1:
                        raise _Err("Error code: 400 - Your request was rejected by the safety system.", 400)
                    return inner(model)
                self.images.generate = gen

        mod.OpenAI = Wrapped
        with mock.patch.dict(sys.modules, {"openai": mod}):
            out = self.d._generate_image_openai("risky prompt")
        self.assertIsNotNone(out)
        self.assertEqual(len(prompts), 2)
        self.assertNotIn("risky", prompts[1])
        self.assertEqual(self.d._openai_bad_models, set())

    def test_returns_none_when_nothing_works(self):
        def behaviour(model):
            raise _Err(f"The model '{model}' does not exist.", 404)

        out, calls = self._run(behaviour)
        self.assertIsNone(out)
        # 같은 모델을 두 번 두드리지 않는다
        self.assertEqual(len(calls), len(set(calls)))


class HFDeadTest(unittest.TestCase):
    def setUp(self):
        os.environ.setdefault("GEMINI_API_KEY", "x")
        from agents import designer
        self.d = designer
        self.d._HF_TOKENS = ["hf_a", "hf_b"]
        self.d._HF_DEAD = False

    def test_410_stops_retries_and_skips_rest_of_run(self):
        resp = types.SimpleNamespace(status_code=410, text='{"error":"deprecated"}', content=b"")
        fake = types.ModuleType("requests")
        fake.post = mock.Mock(return_value=resp)
        with mock.patch.dict(sys.modules, {"requests": fake}), mock.patch.object(self.d.time, "sleep") as sleep:
            self.assertIsNone(self.d._generate_image_hf("p"))
            self.assertEqual(fake.post.call_count, 1)   # 예전: 키2개×3회 = 6번
            sleep.assert_not_called()                    # 예전: 30·60초 대기
            self.assertIsNone(self.d._generate_image_hf("p"))
            self.assertEqual(fake.post.call_count, 1)   # 두 번째 이미지는 아예 요청하지 않는다


if __name__ == "__main__":
    unittest.main()
