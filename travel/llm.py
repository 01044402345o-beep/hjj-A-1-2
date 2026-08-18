"""Gemini REST API 호출과 JSON 응답 처리. 파일 저장을 알지 못한다."""

import json
import re

import requests

from travel.errors import classify_http_error

GEMINI_MODEL = "gemini-3.6-flash"
GEMINI_URL = (
    f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
)
# 최신 Gemini flash 모델은 응답 전 내부 추론을 거쳐 40초 안팎이 걸리는 경우가 있다.
# 15초로는 정상 응답까지 타임아웃으로 끊기므로 넉넉히 잡는다.
TIMEOUT = 90

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


class LLMError(Exception):
    """LLM 호출 또는 파싱이 최종적으로 실패했을 때 발생한다.

    error_type은 지도 API와 같은 어휘를 쓴다: AUTH_ERROR / QUOTA_ERROR /
    SERVER_ERROR / HTTP_ERROR / NETWORK_ERROR / PARSE_ERROR. 인증 실패와 쿼터
    초과는 대응 방법이 다르므로(키 점검 vs 잠시 후 재시도) 구분해서 기록한다.
    """

    def __init__(self, message, error_type="PARSE_ERROR"):
        super().__init__(message)
        self.error_type = error_type


def call_gemini(api_key, prompt, timeout=TIMEOUT):
    """Gemini에 POST 요청을 보내고 응답 텍스트를 돌려준다.

    Kakao(GET + 쿼리스트링)와 달리 요청 본문에 JSON을 담아 POST로 보낸다.
    """
    payload = {"contents": [{"parts": [{"text": prompt}]}]}
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}

    try:
        response = requests.post(
            GEMINI_URL, headers=headers, json=payload, timeout=timeout
        )
    except requests.exceptions.Timeout:
        raise LLMError(f"요청 시간 초과({timeout}초)", "NETWORK_ERROR")
    except requests.exceptions.RequestException as exc:
        raise LLMError(f"네트워크 오류: {type(exc).__name__}", "NETWORK_ERROR")

    if response.status_code != 200:
        # 응답 본문은 앞부분만 남긴다. 키가 로그에 남지 않도록 헤더는 출력하지 않는다.
        raise LLMError(
            f"HTTP {response.status_code}: {response.text[:200]}",
            classify_http_error(response.status_code),
        )

    try:
        data = response.json()
        return data["candidates"][0]["content"]["parts"][0]["text"]
    except (ValueError, KeyError, IndexError) as exc:
        raise LLMError(f"예상과 다른 응답 구조: {type(exc).__name__}", "PARSE_ERROR")


def extract_json(text):
    """응답 텍스트에서 JSON 객체를 추출한다.

    코드펜스로 감싸져 있거나 앞뒤에 설명이 붙어 있어도 처리한다.
    """
    if not isinstance(text, str):
        raise ValueError("문자열이 아닙니다")

    candidates = []
    fenced = _FENCE_RE.search(text)
    if fenced:
        candidates.append(fenced.group(1))
    candidates.append(text.strip())

    # 앞뒤 산문을 걷어내기 위해 첫 '{'부터 마지막 '}'까지도 후보로 삼는다
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])

    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed

    raise ValueError("응답에서 JSON 객체를 찾지 못했습니다")


def normalize_recommendation(data):
    """1차 추천 JSON을 검증하고 최상위 필수 필드를 채운다.

    recommended_city / weather / events / reason은 요구 스키마를 만족시키기 위한
    필드이며 recommended_cities[0]에서 파생한다.
    """
    cities = data.get("recommended_cities")
    if not isinstance(cities, list) or not cities:
        raise ValueError("recommended_cities가 비어 있거나 배열이 아닙니다")

    normalized = []
    for entry in cities:
        if not isinstance(entry, dict):
            raise ValueError("recommended_cities 항목이 객체가 아닙니다")
        name = str(entry.get("city") or "").strip()
        if not name:
            raise ValueError("city 이름이 비어 있습니다")
        events = entry.get("events")
        if not isinstance(events, list):
            events = []
        normalized.append(
            {
                "city": name,
                "weather": str(entry.get("weather") or "정보 없음"),
                "events": [str(e) for e in events],
                "reason": str(entry.get("reason") or "정보 없음"),
            }
        )

    first = normalized[0]
    return {
        "recommended_city": first["city"],
        "weather": first["weather"],
        "events": list(first["events"]),
        "reason": first["reason"],
        "recommended_cities": normalized,
    }


def build_recommend_prompt(date, max_cities=None):
    """1차 추천 프롬프트. max_cities가 주어지면 그 수만큼만 요청한다.

    공개 배포는 응답 시간 제한이 있어 지역 수를 줄여야 한다. 프롬프트로 요청하되
    모델이 더 많이 돌려줄 수 있으므로 get_recommendation에서 한 번 더 잘라낸다.
    """
    count = "2~3곳" if max_cities is None else f"{max_cities}곳"
    return f"""당신은 국내 여행 플래너입니다.
여행 날짜는 {date} 입니다. 이 시기에 여행하기 좋은 대한민국 국내 지역 {count}을 추천하세요.

반드시 아래 형식의 JSON 객체 **하나만** 출력하세요.
설명 문장, 인사말, 마크다운 코드펜스를 붙이지 마세요.

{{
  "recommended_cities": [
    {{
      "city": "도시 또는 지역 이름 (예: 제주, 강릉)",
      "weather": "해당 시기의 일반적인 날씨 요약 한두 문장",
      "events": ["행사 또는 축제 이름 1~3개"],
      "reason": "추천 근거 2~4문장"
    }}
  ]
}}

주의사항:
- city는 장소 검색이 가능한 실제 국내 지명이어야 합니다.
- events는 문자열 배열입니다. 마땅한 행사가 없으면 빈 배열로 두세요.
- 정확한 일정 정보를 알 수 없다면 "일정 변동 가능"처럼 일반적인 표현을 쓰세요."""


def build_retry_prompt(date):
    """파싱 실패 후 재시도용. 요구사항을 최소한으로 줄여 다시 요청한다."""
    return f"""{date}에 여행하기 좋은 대한민국 국내 지역 2곳을 JSON으로만 출력하세요.
다른 텍스트를 절대 포함하지 마세요.

{{"recommended_cities": [{{"city": "", "weather": "", "events": [], "reason": ""}}]}}"""


def limit_cities(recommendation, max_cities):
    """추천 지역 수를 max_cities개로 줄인다. None이면 그대로 둔다.

    최상위 recommended_city/weather/events/reason은 첫 번째 지역에서 파생되므로
    뒤쪽을 잘라내도 요구 스키마는 그대로 유지된다.
    """
    if not max_cities:
        return recommendation
    cities = recommendation.get("recommended_cities") or []
    if len(cities) <= max_cities:
        return recommendation
    trimmed = dict(recommendation)
    trimmed["recommended_cities"] = cities[:max_cities]
    return trimmed


def get_recommendation(api_key, date, errors, max_cities=None):
    """1차 추천 JSON을 얻는다. 파싱 실패 시 단 1회만 재시도한다."""
    prompts = [
        build_recommend_prompt(date, max_cities),
        build_retry_prompt(date),
    ]

    for attempt, prompt in enumerate(prompts, start=1):
        try:
            raw = call_gemini(api_key, prompt)
            parsed = normalize_recommendation(extract_json(raw))
            return limit_cities(parsed, max_cities)
        except (ValueError, LLMError) as exc:
            # ValueError는 JSON 추출/검증 실패이므로 PARSE_ERROR,
            # LLMError는 호출 단계에서 판정한 유형을 그대로 쓴다.
            error_type = getattr(exc, "error_type", "PARSE_ERROR")
            errors.add("llm_recommend", error_type, f"attempt {attempt}: {exc}")
            if attempt == len(prompts):
                raise LLMError(
                    f"1차 추천 생성 실패(재시도 1회 포함): {exc}", error_type
                )
            print(
                f"    - 1차 추천 실패({error_type}). "
                "프롬프트를 단순화하여 1회 재시도합니다..."
            )

    raise LLMError("1차 추천 생성 실패")
