"""카드뉴스 이미지 생성 폴백 — 모델이 사라져도(gpt-image-1.5 사례) 다음 후보로 넘어가는지.

실제 OpenAI/HF 를 부르지 않는다: 가짜 openai 모듈과 가짜 requests 를 주입한다.
"""
import base64
import json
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


class EditorialDarkPromptTest(unittest.TestCase):
    """프롬프트가 사이트의 Editorial Dark 톤과 카드별 구도 다양화 규칙을 지키는지."""

    def setUp(self):
        os.environ.setdefault("GEMINI_API_KEY", "x")
        from agents import designer
        self.d = designer

    def test_system_prompt_describes_editorial_dark_tone(self):
        system = self.d.SYSTEM.lower()
        for phrase in (
            "editorial dark", "charcoal", "midnight navy", "matte",
            "ivory", "amber", "emerald", "economist", "monocle", "wired",
        ):
            self.assertIn(phrase, system)
        self.assertIn("no text, no logos, no watermarks", system)
        self.assertIn("under 70 words", system)
        # 예전의 밝고 쨍한 클리셰 지시가 남아 있으면 안 된다
        self.assertNotIn("bright, vivid colors", system)
        self.assertNotIn("clean whites", system)
        self.assertNotIn("upward graphs", system)

    def test_system_prompt_requires_varied_compositions(self):
        system = self.d.SYSTEM.lower()
        for approach in (
            "macro object close-up", "architectural", "isometric",
            "abstract geometric", "studio",
        ):
            self.assertIn(approach, system)
        self.assertIn("different composition", system)

    @staticmethod
    def _png_bytes(size=256):
        """사진처럼 노이즈가 섞인 그라디언트 PNG — PNG로는 큰데 WebP로는 작아진다."""
        import io
        import random
        from PIL import Image

        rnd = random.Random(7)
        data = bytearray()
        for y in range(size):
            for x in range(size):
                for base in (x, y, (x + y) // 2):
                    v = base * 255 // size + rnd.randint(-25, 25)
                    data.append(max(0, min(255, v)))
        buf = io.BytesIO()
        Image.frombytes("RGB", (size, size), bytes(data)).save(buf, format="PNG")
        return buf.getvalue()

    def test_compress_to_webp_shrinks_png_by_a_lot(self):
        png = self._png_bytes()
        out = self.d._compress_to_webp(png)
        self.assertIsNotNone(out)
        self.assertEqual(out[:4], b"RIFF")  # WebP 컨테이너
        self.assertEqual(out[8:12], b"WEBP")
        self.assertLess(len(out), len(png) * 0.5)

    def test_compress_to_webp_returns_none_for_garbage(self):
        self.assertIsNone(self.d._compress_to_webp(b"not an image" * 100))

    def test_upload_uses_webp_content_type_only_for_webp_names(self):
        seen = []

        class _Resp:
            status_code = 200
            text = ""

        def fake_post(url, headers=None, data=None, timeout=None):
            seen.append(headers["Content-Type"])
            return _Resp()

        fake = types.ModuleType("requests")
        fake.post = fake_post
        with mock.patch.dict(sys.modules, {"requests": fake}), \
                mock.patch.object(self.d, "SUPABASE_URL", "https://example.supabase.co"), \
                mock.patch.object(self.d, "SUPABASE_KEY", "k"):
            url = self.d._upload_to_supabase(b"x", "2026-12-23/2026-12-23_image_1.webp")
            self.d._upload_to_supabase(b"x", "2026-12-23/2026-12-23_image_1.png")
        self.assertIn(".webp", url)
        self.assertEqual(seen, ["image/webp", "image/png"])

    def test_run_uploads_webp_file_when_compression_succeeds(self):
        png = self._png_bytes()
        upload = mock.Mock(return_value="https://example.test/x.webp")

        def fake_ask(prompt, system="", **kw):
            if prompt.startswith("Create "):
                return json.dumps([{"idx": i, "prompt": f"p{i}"} for i in range(1, 3)])
            raise RuntimeError("stop")

        brief = {"instagram": [
            {"headline": "헤드라인 1", "angle": "각도", "tone": "톤"},
            {"headline": "헤드라인 2", "angle": "각도", "tone": "톤"},
        ]}
        with mock.patch.object(self.d, "ask_gemini", side_effect=fake_ask), \
                mock.patch.object(self.d, "get_hints", return_value=""), \
                mock.patch.object(self.d, "remember"), \
                mock.patch.object(self.d, "_generate_image_hf", mock.Mock(return_value=png)), \
                mock.patch.object(self.d, "_upload_to_supabase", upload):
            images = self.d.run(brief, writer_output={})
        self.assertEqual(len(images), 2)
        for call in upload.call_args_list:
            self.assertTrue(call.args[1].endswith(".webp"), call.args[1])
            self.assertLess(len(call.args[0]), len(png))
        self.assertTrue(all(img["success"] for img in images))

    def test_style_suffix_is_editorial_dark_and_safe(self):
        suffix = self.d._IMAGE_STYLE_SUFFIX.lower()
        self.assertIn("editorial dark", suffix)
        self.assertIn("charcoal", suffix)
        self.assertIn("no text", suffix)
        self.assertIn("no logos", suffix)
        self.assertIn("no watermarks", suffix)
        self.assertNotIn("bright vivid", suffix)
        self.assertNotIn("optimistic", suffix)
        # 안전 필터 재시도용 중립 프롬프트도 같은 톤을 이어받는다
        self.assertIn("editorial dark", self.d._SAFE_PROMPT.lower())

    def _run_designer(self, hf=None, openai=None, pil=None):
        """run()을 네트워크·DB 없이 실행하고 ask_gemini 호출과 결과를 돌려준다."""
        brief = {
            "instagram": [
                {"headline": f"헤드라인 {i}", "angle": f"각도 {i}", "tone": f"톤 {i}"}
                for i in range(1, 6)
            ]
        }
        calls = []
        prompts_json = json.dumps(
            [{"idx": i, "prompt": f"editorial prompt {i}"} for i in range(1, 6)],
            ensure_ascii=False,
        )

        def fake_ask(prompt, system="", **kw):
            calls.append({"prompt": prompt, "system": system})
            if len(calls) == 1:
                return prompts_json
            raise RuntimeError("자기 반성 호출은 이 테스트 범위 밖")

        d = self.d
        hf_mock = mock.Mock(return_value=b"H" * 2000) if hf is None else hf
        openai_mock = mock.Mock(return_value=b"O" * 2000) if openai is None else openai
        pil_mock = mock.Mock(return_value=b"P" * 2000) if pil is None else pil

        with mock.patch.object(d, "ask_gemini", side_effect=fake_ask), \
                mock.patch.object(d, "get_hints", return_value="\n[학습힌트] 테스트"), \
                mock.patch.object(d, "remember"), \
                mock.patch.object(d, "_generate_image_hf", hf_mock), \
                mock.patch.object(d, "_generate_image_openai", openai_mock), \
                mock.patch.object(d, "_generate_image_pil_bytes", pil_mock), \
                mock.patch.object(d, "_upload_to_supabase", return_value="https://example.test/img.png"):
            images = d.run(brief, writer_output={})
        return images, calls, hf_mock, openai_mock, pil_mock

    def test_batch_prompt_carries_editorial_rules_and_json_contract(self):
        images, calls, *_ = self._run_designer()
        self.assertEqual(len(images), 5)
        self.assertTrue(all(img["success"] for img in images))
        self.assertEqual([img["prompt"] for img in images],
                         [f"editorial prompt {i}" for i in range(1, 6)])

        self.assertEqual(calls[0]["system"], self.d.SYSTEM)
        prompt = calls[0]["prompt"]
        self.assertIn("Editorial Dark", prompt)
        self.assertIn("charcoal", prompt)
        self.assertIn("Economist", prompt)
        self.assertIn("glowing circuits", prompt)  # 쓰지 말라고 명시
        for approach in ("macro object close-up", "architectural", "isometric",
                         "abstract geometric", "studio"):
            self.assertIn(approach, prompt)
        self.assertIn("No text, no logos, no watermarks, 70 words max per prompt", prompt)
        self.assertIn("[학습힌트] 테스트", prompt)
        self.assertIn('Return ONLY a JSON array, no markdown', prompt)
        self.assertIn('"idx":1', prompt)
        for i in range(1, 6):
            self.assertIn(f"headline: 헤드라인 {i}", prompt)
        # 예전의 쨍한 색 지시는 사라져야 한다
        self.assertNotIn("Bright, vivid, optimistic colors", prompt)

    def test_hf_success_keeps_openai_and_pil_untried(self):
        images, _, hf_mock, openai_mock, pil_mock = self._run_designer()
        self.assertEqual(hf_mock.call_count, 5)
        openai_mock.assert_not_called()
        pil_mock.assert_not_called()
        self.assertEqual(hf_mock.call_args_list[0].args[0], "editorial prompt 1")
        self.assertEqual([img["url"] for img in images], ["https://example.test/img.png"] * 5)

    def test_fallback_chain_hf_to_openai_to_pil_stays_intact(self):
        brief = {"instagram": [{"headline": "폴백 카드", "angle": "각도", "tone": "톤"}]}
        d = self.d
        prompts_json = json.dumps([{"idx": 1, "prompt": "fallback prompt"}])

        def fake_ask(prompt, system="", **kw):
            if prompt.startswith("Create 1 image prompts"):
                return prompts_json
            raise RuntimeError("stop")

        hf = mock.Mock(return_value=None)
        openai = mock.Mock(return_value=None)
        pil = mock.Mock(return_value=b"P" * 2000)
        upload = mock.Mock(return_value="https://example.test/pil.png")
        with mock.patch.object(d, "ask_gemini", side_effect=fake_ask), \
                mock.patch.object(d, "get_hints", return_value=""), \
                mock.patch.object(d, "remember"), \
                mock.patch.object(d, "_generate_image_hf", hf), \
                mock.patch.object(d, "_generate_image_openai", openai), \
                mock.patch.object(d, "_generate_image_pil_bytes", pil), \
                mock.patch.object(d, "_upload_to_supabase", upload):
            images = d.run(brief, writer_output={})

        hf.assert_called_once_with("fallback prompt")
        openai.assert_called_once_with("fallback prompt")
        pil.assert_called_once_with("폴백 카드", 0)
        upload.assert_called_once()
        self.assertTrue(images[0]["success"])
        self.assertEqual(images[0]["url"], "https://example.test/pil.png")


class EditorialDarkSuffixAtRenderTest(unittest.TestCase):
    """실제 생성 요청(HF/OpenAI) 프롬프트 끝에 다크 에디토리얼 접미사가 붙는지."""

    def setUp(self):
        os.environ.setdefault("GEMINI_API_KEY", "x")
        from agents import designer
        self.d = designer

    def test_hf_request_appends_editorial_suffix(self):
        self.d._HF_TOKENS = ["hf_a"]
        self.d._HF_DEAD = False
        captured = {}

        def fake_post(url, headers=None, json=None, timeout=None):
            captured["inputs"] = json["inputs"]
            return types.SimpleNamespace(status_code=200, content=b"x" * 2000)

        fake = types.ModuleType("requests")
        fake.post = fake_post
        with mock.patch.dict(sys.modules, {"requests": fake}):
            out = self.d._generate_image_hf("a quiet still life")
        self.assertIsNotNone(out)
        self.assertEqual(captured["inputs"], "a quiet still life" + self.d._IMAGE_STYLE_SUFFIX)
        self.assertIn("editorial dark", captured["inputs"].lower())

    def test_openai_request_appends_editorial_suffix(self):
        self.d._OPENAI_API_KEY = "sk-test"
        self.d._openai_ok_model = None
        self.d._openai_bad_models.clear()

        seen = []

        class _Images:
            def generate(self, model, prompt=None, **kw):
                seen.append(prompt)
                return types.SimpleNamespace(data=[types.SimpleNamespace(b64_json=PNG)])

        class _Models:
            def list(self):
                return []

        class OpenAI:
            def __init__(self, api_key=None):
                self.images, self.models = _Images(), _Models()

        mod = types.ModuleType("openai")
        mod.OpenAI = OpenAI
        with mock.patch.dict(sys.modules, {"openai": mod}):
            out = self.d._generate_image_openai("a matte still life")
        self.assertIsNotNone(out)
        self.assertEqual(seen, ["a matte still life" + self.d._IMAGE_STYLE_SUFFIX])
        self.assertIn("no watermarks", seen[0].lower())


if __name__ == "__main__":
    unittest.main()
