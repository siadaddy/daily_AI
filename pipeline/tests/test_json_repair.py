import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.json_repair import loads_lenient  # noqa: E402


class LoadsLenient(unittest.TestCase):
    def test_valid_json_is_untouched(self):
        self.assertEqual(loads_lenient('{"a": [1, 2], "b": {"c": "x"}}'), {"a": [1, 2], "b": {"c": "x"}})

    def test_missing_comma_between_top_level_keys(self):
        # 2026-11-26 실제 실패 유형: 배열이 끝난 뒤 다음 키 앞의 쉼표 누락 (오류 위치가 항상 3열)
        text = '{\n  "instagram": [\n    {"headline": "a"}\n  ]\n  "blog": {"title": "t"}\n}'
        self.assertEqual(loads_lenient(text), {"instagram": [{"headline": "a"}], "blog": {"title": "t"}})

    def test_missing_comma_between_array_objects_and_fields(self):
        text = '{"cards": [{"h": "a"}\n {"h": "b"}], "k": "v"\n "z": 1}'
        self.assertEqual(loads_lenient(text), {"cards": [{"h": "a"}, {"h": "b"}], "k": "v", "z": 1})

    def test_trailing_comma(self):
        self.assertEqual(loads_lenient('{"a": [1, 2,], "b": 3,}'), {"a": [1, 2], "b": 3})

    def test_fence_and_chatter_removed(self):
        self.assertEqual(loads_lenient('결과:\n```json\n{"a": 1}\n```\n끝'), {"a": 1})

    def test_content_is_not_changed(self):
        text = '{"a": "x, y\n  z"\n "b": "q"}'
        self.assertEqual(loads_lenient(text), {"a": "x, y\n  z", "b": "q"})

    def test_truncated_output_still_fails(self):
        with self.assertRaises(ValueError):
            loads_lenient('{"instagram": [{"headline": "잘린')
        with self.assertRaises(ValueError):
            loads_lenient("")


if __name__ == "__main__":
    unittest.main()
