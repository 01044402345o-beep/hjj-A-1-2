"""리포트 프롬프트 조립, 폴백 템플릿, 결과 파일 입출력.

HTTP를 직접 호출하지 않고 llm 모듈을 통한다.
"""

import json
import re
from pathlib import Path

from travel.llm import LLMError, call_gemini

RESULTS_DIR = Path("results")

_OUTER_FENCE_RE = re.compile(
    r"^```(?:markdown|md)?[ \t]*\r?\n(.*?)\r?\n?```[ \t]*$", re.DOTALL
)


def strip_outer_fence(text):
    """전체를 감싸는 코드펜스(```` ``` ````/```` ```markdown ````/```` ```md ````)만 벗겨낸다.

    프롬프트에서 코드펜스를 쓰지 말라고 요청해도 모델이 마크다운 전체를
    코드펜스로 감싸는 경우가 있다. 문서 내부에 있는 코드펜스(예: 예시
    코드 블록)는 건드리지 않고, 문서를 시작하고 끝맺는 바깥쪽 펜스만 제거한다.
    """
    if not isinstance(text, str):
        return text
    match = _OUTER_FENCE_RE.match(text.strip())
    if match:
        return match.group(1).strip()
    return text


def raw_path(date, results_dir=RESULTS_DIR):
    return Path(results_dir) / f"{date}_raw.json"


def report_path(date, results_dir=RESULTS_DIR):
    return Path(results_dir) / f"{date}_travel_plan.md"


def save_raw(date, payload, results_dir=RESULTS_DIR):
    path = raw_path(date, results_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return path


def load_raw(date, results_dir=RESULTS_DIR):
    """저장된 원본 JSON을 읽는다. 없거나 손상되었으면 None."""
    path = raw_path(date, results_dir)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None


def save_report(date, markdown, results_dir=RESULTS_DIR):
    path = report_path(date, results_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown, encoding="utf-8")
    return path


def build_report_prompt(date, recommendation, restaurants_by_city, errors_list):
    data = json.dumps(
        {
            "date": date,
            "recommendation": recommendation,
            "restaurants_by_city": restaurants_by_city,
            "errors": errors_list,
        },
        ensure_ascii=False,
        indent=2,
    )
    return f"""아래 데이터를 바탕으로 국내 여행 리포트를 마크다운으로 작성하세요.
마크다운 본문만 출력하고, 코드펜스나 설명 문장을 덧붙이지 마세요.

데이터:
{data}

다음 구조를 그대로 따르세요.

# {date} 국내 여행 추천 리포트

## 추천 지역
(추천된 지역들을 한 줄로 나열하고 한 문장으로 요약)

## 지역별 상세
### (지역 이름)
**추천 이유**
**날씨 요약**
**행사/축제** (없으면 "정보 없음")
**맛집 추천** (표 또는 목록. 이름, 주소, 카테고리, 링크를 포함)
**1일 일정 제안** (오전 / 오후 / 저녁)

(추천된 지역 수만큼 ### 섹션을 반복)

## 오류 요약(errors)
(errors가 비어 있으면 "없음", 아니면 step/type/message를 목록으로)

엄격한 규칙:
- 데이터에 없는 맛집을 지어내지 마세요. 특정 지역의 맛집 목록이 비어 있으면
  그 지역의 맛집 섹션에 "데이터 없음 (장소 검색 결과 0건)"이라고만 적으세요.
- 1일 일정은 데이터에 있는 장소와 일반적인 관광 활동 수준으로만 제안하세요.
- 한국어로 작성하세요."""


def _format_restaurants(items):
    if not items:
        return ["데이터 없음 (장소 검색 결과 0건)", ""]
    lines = ["| 이름 | 주소 | 카테고리 | 링크 |", "| --- | --- | --- | --- |"]
    for item in items:
        if not isinstance(item, dict):
            continue
        url_value = item.get("url")
        url = f"[바로가기]({url_value})" if url_value else "-"
        address = item.get("address") or "-"
        category = item.get("category") or "-"
        lines.append(
            f"| {item.get('name', '')} | {address} "
            f"| {category} | {url} |"
        )
    lines.append("")
    return lines


def build_fallback_report(date, recommendation, restaurants_by_city, errors_list):
    """LLM 리포트 생성이 실패했을 때 쓰는 템플릿 기반 리포트.

    캐시 파일은 사용자가 직접 편집할 수 있는 신뢰할 수 없는 입력이므로,
    recommendation/restaurants_by_city의 형태가 어긋나도 예외를 던지지 않는다.
    """
    raw_cities = recommendation.get("recommended_cities", []) if isinstance(recommendation, dict) else []
    cities = [c for c in raw_cities if isinstance(c, dict) and c.get("city")]
    lines = [
        f"# {date} 국내 여행 추천 리포트",
        "",
        "> 이 리포트는 LLM 리포트 생성 실패로 템플릿을 통해 자동 생성되었습니다.",
        "",
        "## 추천 지역",
        "",
        ", ".join(c.get("city", "") for c in cities) or "정보 없음",
        "",
        "## 지역별 상세",
        "",
    ]

    if not isinstance(restaurants_by_city, dict):
        restaurants_by_city = {}

    for city in cities:
        name = city.get("city", "")
        lines += [
            f"### {name}",
            "",
            "**추천 이유**",
            "",
            city.get("reason") or "정보 없음",
            "",
            "**날씨 요약**",
            "",
            city.get("weather") or "정보 없음",
            "",
            "**행사/축제**",
            "",
        ]
        events = city.get("events") or []
        lines += [f"- {e}" for e in events] if events else ["- 정보 없음"]
        lines += ["", "**맛집 추천**", ""]
        lines += _format_restaurants(restaurants_by_city.get(name, []))
        lines += [
            "**1일 일정 제안**",
            "",
            f"- 오전: {name} 주요 명소 도착 및 도보 산책",
            "- 오후: 맛집에서 점심 후 인근 관광지 이동",
            "- 저녁: 지역 대표 음식으로 저녁 식사 후 야경 감상",
            "",
        ]

    lines += ["## 오류 요약(errors)", ""]
    if errors_list:
        lines += [
            f"- `{e['step']}` / `{e['type']}`: {e['message']}" for e in errors_list
        ]
    else:
        lines.append("- 없음")
    lines.append("")

    return "\n".join(lines)


def generate_report(api_key, date, recommendation, restaurants_by_city, errors):
    """LLM으로 리포트를 생성한다. 실패하면 폴백 템플릿으로 대체한다.

    여기서 중단하면 앞 단계의 모든 API 호출이 낭비되므로 예외를 밖으로 던지지 않는다.
    """
    prompt = build_report_prompt(
        date, recommendation, restaurants_by_city, errors.to_list()
    )
    try:
        markdown = call_gemini(api_key, prompt)
        if isinstance(markdown, str) and markdown.strip():
            return strip_outer_fence(markdown.strip())
        errors.add("llm_report", "REPORT_ERROR", "빈 응답")
    except Exception as exc:
        errors.add("llm_report", "REPORT_ERROR", str(exc))

    print("    - 리포트 생성 실패. 템플릿 기반 리포트로 대체합니다.")
    return build_fallback_report(
        date, recommendation, restaurants_by_city, errors.to_list()
    )
