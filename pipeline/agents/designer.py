import os, json, re as _re, time, textwrap
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv
from utils.gemini_client import ask_gemini
from utils.agent_memory import remember, get_hints

load_dotenv()

SYSTEM = """
You are an editorial art director for a Korean news publication whose design language is "Editorial Dark" — calm, refined, print-worthy magazine illustration in the spirit of The Economist, Monocle, and Wired cover art.
Key rules:
- Palette: deep charcoal or midnight navy backgrounds (neutral ink, near-black), matte paper-like textures, warm ivory highlights, and subtle, restrained accents of warm amber/gold, editorial ink red, ink blue, or emerald green. Accents stay small — never flood the frame.
- Mood: composed, intelligent, quietly premium. NO neon glow, NO glossy sci-fi, NO garish gradients, NO bright, vivid stock-tech colors.
- Style: conceptual and symbolic editorial illustration — objects, spaces, or geometric metaphors — instead of literal war, disaster, or suffering scenes.
- Variety across the card set: give each card a different composition and visual approach — e.g. macro object close-up, architectural/spatial composition, minimalist isometric diorama, abstract geometric metaphor, documentary studio or soft daylight still-life shot. No two cards in the same set should look alike.
- Do not fall back on clichés like glowing circuits or glowing cityscapes. For economy: tactile ledgers, brass gauges, quiet chart forms as physical objects. For cars: matte studio still life or a close-up of bodywork in warm directional light against charcoal. For AI/tech: matte hardware, abstract geometric forms, or architectural spaces. For policy/society: architecture, negative-space silhouettes, documentary still life.
- No text, no logos, no watermarks, no lettering of any kind.
- Always write in English. Keep each prompt under 70 words. Describe colors in plain words, never hex codes.
"""

SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "")
if SUPABASE_URL and not SUPABASE_URL.startswith("http"):
    SUPABASE_URL = "https://" + SUPABASE_URL
BUCKET = "card-images"

# 카드 이미지는 WebP(Q80)로 압축해 올린다.
# 예전에는 1024px PNG(장당 1.4~1.8MB)를 그대로 올려 82일 만에 무료 1GB 한도 중 약 550MB를 채웠다.
# WebP Q80이면 장당 100~200KB 수준으로 줄어 같은 기간 1/8 이하가 된다.
_WEBP_QUALITY = 80


def _compress_to_webp(image_bytes: bytes) -> bytes | None:
    """PNG/JPEG 원본 → WebP(Q80) bytes. 변환이 안 되거나 용량이 줄지 않으면 None(원본 그대로 쓴다)."""
    try:
        import io
        from PIL import Image

        img = Image.open(io.BytesIO(image_bytes))
        if img.mode == "RGBA":
            # 알파가 전부 불투명하면 RGB로 — 그만큼 더 작아진다
            if img.getextrema()[3][0] == 255:
                img = img.convert("RGB")
        elif img.mode != "RGB":
            img = img.convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="WEBP", quality=_WEBP_QUALITY, method=6)
        data = buf.getvalue()
        if not data or len(data) >= len(image_bytes):
            return None
        return data
    except Exception as e:
        print(f"    ⚠️  WebP 압축 실패 — 원본 그대로 업로드: {e}")
        return None


def _upload_to_supabase(image_bytes: bytes, filename: str) -> str | None:
    """Supabase Storage에 이미지 업로드 → public URL 반환"""
    if not SUPABASE_URL or not SUPABASE_KEY:
        return None
    try:
        import requests as _req
        url = f"{SUPABASE_URL}/storage/v1/object/{BUCKET}/{filename}"
        r = _req.post(
            url,
            headers={
                "apikey": SUPABASE_KEY,
                "Authorization": f"Bearer {SUPABASE_KEY}",
                "Content-Type": "image/webp" if filename.lower().endswith(".webp") else "image/png",
                "x-upsert": "true",
            },
            data=image_bytes,
            timeout=30,
        )
        if r.status_code in (200, 201):
            return f"{SUPABASE_URL}/storage/v1/object/public/{BUCKET}/{filename}"
        print(f"    ⚠️  Supabase Storage 업로드 실패 ({r.status_code}): {r.text[:100]}")
        return None
    except Exception as e:
        print(f"    ⚠️  Supabase Storage 업로드 오류: {e}")
        return None


_IMAGE_STYLE_SUFFIX = (
    ", editorial dark magazine illustration, deep charcoal matte background, "
    "warm ivory highlights with a subtle warm amber accent, calm refined mood, "
    "no text, no logos, no watermarks, high quality"
)


def run(brief: dict, writer_output: dict) -> list:
    print("🎨 디자이너 에이전트 실행 중... (HF Flux → OpenAI 후보 모델 → PIL → Supabase Storage)")

    _KST = timezone(timedelta(hours=9))
    today = datetime.now(_KST).strftime("%Y-%m-%d")
    items = brief["instagram"]

    # 배치 이미지 프롬프트 생성
    batch_input = "\n".join(
        f"{i+1}. headline: {it['headline']} | angle: {it['angle']} | tone: {it['tone']}"
        for i, it in enumerate(items)
    )
    designer_hints = get_hints("최디자")
    batch_prompt = f"""Create {len(items)} image prompts for Korean SNS news card visuals in the site's "Editorial Dark" magazine style.

{batch_input}

Style rules (MUST follow):
- Editorial Dark tone: deep charcoal or midnight navy background, matte print texture, warm ivory highlights, restrained amber/gold, ink red, ink blue or emerald accents — calm, refined, magazine-cover quality. NOT bright, vivid colors, neon glow, or glossy sci-fi
- Think The Economist / Monocle / Wired editorial cover illustration: conceptual, symbolic, print-worthy
- Vary the set: give every card a DIFFERENT composition and visual approach — rotate through options such as macro object close-up, architectural/spatial composition, minimalist isometric diorama, abstract geometric metaphor, and documentary studio or soft daylight still-life shot. No two cards may share the same composition
- Do not default to glowing circuits or glowing cityscapes; if tech or markets appear, render them as matte, tactile objects or quiet structures, and at most once in the set
- Use symbolic/conceptual visuals instead of literal war, disaster, or suffering scenes
- No text, no logos, no watermarks, 70 words max per prompt{designer_hints}

Return ONLY a JSON array, no markdown:
[{{"idx":1,"prompt":"..."}},{{"idx":2,"prompt":"..."}},...,{{"idx":{len(items)},"prompt":"..."}}]"""

    raw = ask_gemini(batch_prompt, system=SYSTEM, temperature=0.7, max_tokens=1500)
    raw = raw.strip().replace("```json", "").replace("```", "").strip()

    try:
        prompt_list = json.loads(raw)
        prompt_map = {p["idx"]: p["prompt"][:350] for p in prompt_list}
    except Exception as e:
        print(f"  ⚠️  프롬프트 JSON 파싱 실패: {e} — 기본값 사용")
        prompt_map = {i+1: items[i]["headline"] for i in range(len(items))}

    images = []
    for i, item in enumerate(items):
        img_prompt = prompt_map.get(i + 1, item["headline"])

        print(f"  🖼  이미지 {i+1}/{len(items)} 생성: {item['headline'][:30]}...")

        image_bytes = _generate_image_hf(img_prompt)
        if not image_bytes:
            print(f"    → HF 실패, OpenAI 시도")
            image_bytes = _generate_image_openai(img_prompt)
        if not image_bytes:
            print(f"    → OpenAI도 실패, PIL 카드로 대체")
            image_bytes = _generate_image_pil_bytes(item["headline"], i)

        url = None
        success = False
        if image_bytes:
            webp = _compress_to_webp(image_bytes)
            if webp:
                image_bytes = webp
                ext = "webp"
            else:
                ext = "png"
            filename = f"{today}/{today}_image_{i+1}.{ext}"
            url = _upload_to_supabase(image_bytes, filename)
            success = url is not None
            if success:
                print(f"  ✅ 이미지 {i+1} Supabase 업로드 완료")
            else:
                print(f"  ⚠️  이미지 {i+1} 업로드 실패")
        else:
            print(f"  ⚠️  이미지 {i+1} 생성 실패")

        images.append({
            "headline": item["headline"],
            "prompt":   img_prompt,
            "url":      url,
            "success":  success,
        })
        remember("최디자", "image_result", {
            "headline": item["headline"],
            "success":  success,
        })

    # 자기 반성
    try:
        from utils.agent_memory import (add_diary, get_persona, get_diary,
                                        should_update_persona, update_persona)
        success_cnt = sum(1 for img in images if img["success"])
        persona = get_persona("최디자")
        recent = " / ".join(e["lesson"][:25] for e in get_diary("최디자", 2)) or "첫 날"
        ctx = (f"이미지 {success_cnt}/{len(images)}장 성공. "
               + ("전체 성공!" if success_cnt == len(images) else "일부 실패"))

        lesson_raw = ask_gemini(
            f"너는 AI 이미지 디자이너 '최디자'야.\n"
            f"지금까지 나: {persona[:60]}\n최근 메모: {recent}\n오늘 결과: {ctx}\n\n"
            "오늘 이미지 만들면서 느끼거나 배운 점 1문장. 1인칭 반말, 50자 이내.",
            temperature=0.85, max_tokens=80,
        )
        lesson = lesson_raw.strip().split("\n")[0][:150]
        if lesson:
            add_diary("최디자", lesson, trigger="daily_design")
            print(f"  📝 최디자 오늘의 학습: {lesson[:45]}")

        if should_update_persona("최디자"):
            diary_str = "\n".join(f"- {e['lesson']}" for e in get_diary("최디자", 7))
            new_p = ask_gemini(
                f"너는 AI 이미지 디자이너 '최디자'야.\n지금까지 나: {persona}\n"
                f"최근 학습 일기:\n{diary_str}\n\n"
                "이 경험을 바탕으로 지금의 나를 2문장으로. 1인칭 반말, 70자 이내.",
                temperature=0.8, max_tokens=120,
            ).strip().split("\n")[0][:300]
            if new_p:
                update_persona("최디자", new_p)
                print("  ✨ 최디자 페르소나 진화 완료")
    except Exception as e:
        print(f"  ⚠️  최디자 자기 반성 실패 (무시): {e}")

    return images


_HF_TOKENS = [k for k in [os.getenv("HF_TOKEN"), os.getenv("HF_TOKEN_2")] if k]
_HF_DEAD = False  # 모델이 폐기(410/404)됐다고 확인되면 이번 실행에서는 더 두드리지 않는다


def _generate_image_hf(prompt: str) -> bytes | None:
    """Hugging Face Inference API — FLUX.1-schnell → bytes 반환 (멀티키 failover)"""
    global _HF_DEAD
    import requests as _req
    if not _HF_TOKENS or _HF_DEAD:
        return None

    full_prompt = prompt + _IMAGE_STYLE_SUFFIX

    for token_idx, token in enumerate(_HF_TOKENS):
        token_label = f"키{token_idx + 1}"
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type":  "application/json",
            "x-wait-for-model": "true",
        }
        wait_times = [0, 30, 60]
        token_ok = False
        for attempt, wait in enumerate(wait_times, 1):
            if wait:
                print(f"    ⏳ {wait}초 후 재시도 ({token_label} {attempt}/3)...")
                time.sleep(wait)
            try:
                r = _req.post(
                    "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
                    headers=headers,
                    json={"inputs": full_prompt, "parameters": {"width": 768, "height": 768}},
                    timeout=120,
                )
                if r.status_code in (402, 403):
                    reason = "크레딧 소진" if r.status_code == 402 else "권한 없음 (토큰에 Inference Provider 권한 필요)"
                    print(f"    ⚠️  HF {token_label} {reason} ({r.status_code}) — 다음 키 시도...")
                    break  # 재시도 무의미, 즉시 다음 토큰으로
                if r.status_code in (404, 410):
                    # 모델이 제공처에서 내려간 것 — 재시도·다음 키 모두 무의미. 이번 실행은 HF 를 건너뛴다.
                    print(f"    ⚠️  HF 모델 사용 불가 ({r.status_code}): {r.text[:100]} — 이번 실행은 HF 건너뜀")
                    _HF_DEAD = True
                    return None
                if r.status_code == 503:
                    print(f"    ⚠️  503 모델 로딩 중...")
                    continue
                if r.status_code != 200:
                    print(f"    ⚠️  HF API {r.status_code}: {r.text[:100]}")
                    continue
                if len(r.content) < 1000:
                    print("    ⚠️  응답 크기 너무 작음")
                    continue
                print(f"    ✅ HF {token_label} 이미지 생성 성공 (시도 {attempt})")
                return r.content
            except Exception as e:
                print(f"    ❌ HF 이미지 오류 ({token_label}): {e}")
    return None


_OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# 이미지 모델 이름은 OpenAI 가 자주 바꾼다(gpt-image-1.5 는 하루아침에 사라졌다).
# 하나에 매달리지 않고 후보를 순서대로 시도하며, 성공한 모델은 기억해 다음 이미지부터 바로 쓴다.
# GitHub Actions 변수/시크릿 OPENAI_IMAGE_MODEL 로 맨 앞에 끼워 넣을 수 있다(코드 수정 없이 모델 교체).
_OPENAI_IMAGE_MODELS = ["gpt-image-2", "gpt-image-1.5", "gpt-image-1", "gpt-image-1-mini"]
_openai_ok_model: str | None = None
_SAFE_PROMPT = "Abstract minimalist geometric editorial illustration, no people, no text, no logos" + _IMAGE_STYLE_SUFFIX
_openai_bad_models: set[str] = set()


def _is_model_unavailable(err: Exception) -> bool:
    """'모델이 없다/권한이 없다' 류 오류 — 같은 모델로 다시 해봐야 소용없고 다음 후보로 넘어갈 신호."""
    msg = str(err).lower()
    status = getattr(err, "status_code", None)
    return status in (403, 404) or any(
        s in msg for s in ("does not exist", "model_not_found", "must be verified", "not have access", "deprecated")
    )


def _openai_model_candidates() -> list[str]:
    """시도 순서: 직전 성공 모델 → 환경변수 지정 → 기본 후보. 막힌 것으로 확인된 모델은 제외."""
    order: list[str] = []
    for m in [_openai_ok_model, os.getenv("OPENAI_IMAGE_MODEL", "").strip(), *_OPENAI_IMAGE_MODELS]:
        if m and m not in order and m not in _openai_bad_models:
            order.append(m)
    return order


def _generate_image_openai(prompt: str) -> bytes | None:
    """OpenAI 이미지(low 품질) — HF 실패 시 fallback, bytes 반환. 후보 모델을 차례로 시도."""
    global _openai_ok_model
    if not _OPENAI_API_KEY:
        return None

    full_prompt = prompt + _IMAGE_STYLE_SUFFIX

    try:
        import base64
        from openai import OpenAI
        client = OpenAI(api_key=_OPENAI_API_KEY)
    except Exception as e:
        print(f"    ❌ OpenAI 클라이언트 오류: {e}")
        return None

    tried: set[str] = set()
    discovered = False
    while True:
        candidates = [m for m in _openai_model_candidates() if m not in tried]
        if not candidates and not discovered:
            # 후보를 다 썼다 — 계정이 실제로 쓸 수 있는 gpt-image* 모델을 조회해 마지막으로 시도
            discovered = True
            try:
                live = sorted(m.id for m in client.models.list() if m.id.startswith("gpt-image"))
                print(f"    ℹ️  이 계정의 이미지 모델: {live or '없음'}")
                candidates = [m for m in live if m not in tried and m not in _openai_bad_models]
            except Exception as e:
                print(f"    ⚠️  OpenAI 모델 목록 조회 실패: {e}")
        if not candidates:
            return None
        model = candidates[0]
        tried.add(model)
        try:
            response = client.images.generate(
                model=model, prompt=full_prompt, size="1024x1024", quality="low", n=1,
            )
            b64 = response.data[0].b64_json
            if not b64:
                print(f"    ⚠️  OpenAI({model}) 응답에 이미지 데이터 없음")
                continue
            image_bytes = base64.b64decode(b64)
            if len(image_bytes) < 1000:
                print(f"    ⚠️  OpenAI({model}) 응답 크기 너무 작음")
                continue
            if _openai_ok_model != model:
                print(f"    ✅ OpenAI 이미지 모델 확정: {model}")
            _openai_ok_model = model
            print("    ✅ OpenAI 이미지 생성 성공")
            return image_bytes
        except Exception as e:
            if "safety system" in str(e).lower() and full_prompt != _SAFE_PROMPT:
                # 프롬프트가 안전 필터에 걸렸다 — 모델 탓이 아니다. 중립 프롬프트로 같은 모델에 한 번 더.
                print(f"    ⚠️  OpenAI({model}) 안전 필터 거절 → 중립 프롬프트로 재시도")
                full_prompt = _SAFE_PROMPT
                tried.discard(model)
                continue
            if _is_model_unavailable(e):
                _openai_bad_models.add(model)
                print(f"    ⚠️  OpenAI 모델 {model} 사용 불가 → 다음 후보: {str(e)[:120]}")
                continue
            # 일시 오류(429·5xx·네트워크)는 모델 탓이 아니다 — 다른 모델로 바꾸지 말고 이번 이미지만 포기
            print(f"    ❌ OpenAI({model}) 이미지 오류: {e}")
            return None


def _generate_image_pil_bytes(headline: str, card_index: int) -> bytes | None:
    """PIL로 그라디언트+텍스트 카드 이미지 생성 → bytes 반환"""
    try:
        import io
        from PIL import Image, ImageDraw, ImageFont

        W, H = 768, 768
        # Editorial Dark 팔레트 — 중성 잉크 바탕 + 따뜻한 종이색·앰버·에메랄드·잉크 레드 포인트
        themes = [
            ((11, 11, 12),  (30, 28, 25),  (201, 150,  47)),  # charcoal + amber
            (( 9, 14, 26),  (24, 38, 66),  (122, 169, 238)),  # midnight navy + ink blue
            ((18, 12, 11),  (52, 26, 22),  (210,  96,  74)),  # ink + editorial red
            ((10, 17, 14),  (28, 54, 43),  ( 78, 168, 123)),  # ink + emerald
            ((16, 15, 13),  (44, 41, 35),  (242, 239, 233)),  # charcoal + warm ivory
        ]
        dark, mid, accent = themes[card_index % len(themes)]

        bg = Image.new("RGB", (W, H))
        bg_draw = ImageDraw.Draw(bg)
        for y in range(H):
            t = y / H
            color = tuple(int(dark[i] + t * (mid[i] - dark[i])) for i in range(3))
            bg_draw.line([(0, y), (W, y)], fill=color)

        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ov_draw = ImageDraw.Draw(overlay)

        for sz, alpha in [(300, 35), (210, 22), (130, 13)]:
            ov_draw.ellipse([W - sz, H - sz, W + sz // 2, H + sz // 2], fill=accent + (alpha,))
        for sz, alpha in [(160, 30), (100, 18)]:
            ov_draw.ellipse([-sz // 2, -sz // 2, sz, sz], fill=accent + (alpha,))

        ov_draw.rectangle([55, H // 2 - 150, W - 55, H // 2 + 150], fill=(0, 0, 0, 110))
        ov_draw.rectangle([0, H - 10, W, H], fill=accent + (255,))

        bx, by, br = 58, 62, 28
        ov_draw.ellipse([bx - br, by - br, bx + br, by + br], fill=accent + (230,))

        result = Image.alpha_composite(bg.convert("RGBA"), overlay).convert("RGB")
        draw = ImageDraw.Draw(result)

        font_paths = [
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/noto-cjk/NotoSansCJKkr-Regular.otf",
            "/System/Library/Fonts/AppleSDGothicNeo.ttc",
            "C:/Windows/Fonts/malgun.ttf",
            "C:/Windows/Fonts/gulim.ttc",
        ]
        font_large = font_small = None
        for fp in font_paths:
            if os.path.exists(fp):
                try:
                    font_large = ImageFont.truetype(fp, 50)
                    font_small = ImageFont.truetype(fp, 26)
                    break
                except Exception:
                    continue

        badge_num = str(card_index + 1)
        if font_small:
            draw.text((bx, by), badge_num, fill=(10, 20, 50), font=font_small, anchor="mm")
        else:
            draw.text((bx - 6, by - 9), badge_num, fill=(10, 20, 50))

        lines = textwrap.wrap(headline, width=13)[:4]
        y_cursor = H // 2 - len(lines) * 33
        for line in lines:
            if font_large:
                bbox = draw.textbbox((0, 0), line, font=font_large)
                tw = bbox[2] - bbox[0]
                tx = (W - tw) // 2
                draw.text((tx + 2, y_cursor + 2), line, font=font_large, fill=(0, 0, 0))
                draw.text((tx, y_cursor), line, font=font_large, fill=(242, 239, 233))
            else:
                draw.text((W // 4, y_cursor), line[:20], fill=(242, 239, 233))
            y_cursor += 66

        footer = "daily-ai.vercel.app"
        if font_small:
            bbox = draw.textbbox((0, 0), footer, font=font_small)
            fw = bbox[2] - bbox[0]
            draw.text(((W - fw) // 2, H - 38), footer, font=font_small, fill=(179, 174, 165))

        buf = io.BytesIO()
        result.save(buf, "PNG")
        return buf.getvalue()

    except Exception as e:
        print(f"  ❌ PIL 카드 생성 실패: {e}")
        return None
