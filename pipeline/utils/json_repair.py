"""LLM 이 돌려준 JSON 의 흔한 문법 오류(쉼표 누락·끝 쉼표)를 고쳐서 읽는다.

JSON 모드로 받아도 모델이 가끔 `]` 와 다음 키 사이의 쉼표를 빠뜨린다. 같은 프롬프트로 재시도해도
같은 실수를 반복하는 경우가 있어(2026-11-26 기획자 3회 연속 실패), 읽는 쪽에서 고친다.
내용은 바꾸지 않는다 — 쉼표만 넣거나 뺀다. 그래도 못 읽으면 원래 오류를 그대로 던진다.
"""
from __future__ import annotations

import json
import re

_MAX_FIXES = 30


def loads_lenient(text: str):
    body = re.sub(r"```(?:json)?", "", text or "").strip()
    lo, hi = body.find("{"), body.rfind("}")
    if 0 <= lo < hi:  # 앞뒤 잡설 제거
        body = body[lo:hi + 1]
    try:
        return json.loads(body, strict=False)
    except json.JSONDecodeError as e:
        first = err = e
    for _ in range(_MAX_FIXES):
        pos = err.pos
        if err.msg.startswith("Expecting ',' delimiter"):
            cut = len(body[:pos].rstrip())          # 직전 값 바로 뒤에 쉼표를 넣는다
            body = body[:cut] + "," + body[cut:]
        elif err.msg.startswith("Illegal trailing comma") and body[pos:pos + 1] == ",":
            body = body[:pos] + body[pos + 1:]      # Python 3.13+: 오류 위치가 쉼표 자체를 가리킨다
        elif err.msg.startswith(("Expecting property name", "Expecting value")):
            cut = len(body[:pos].rstrip())          # 끝 쉼표: ', }' / ', ]' → ' }' / ' ]'
            if cut and body[cut - 1] == ",":
                body = body[:cut - 1] + body[cut:]
            else:
                break
        else:
            break
        try:
            return json.loads(body, strict=False)
        except json.JSONDecodeError as e:
            err = e
    raise first
