# 국내 여행 추천 CLI 프로그램 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 여행 날짜를 입력받아 Gemini로 국내 지역 2~3곳을 추천받고, Kakao Local로 지역별 맛집을 검색한 뒤, 최종 여행 리포트를 마크다운으로 생성하는 CLI 프로그램을 만든다.

**Architecture:** `travel_planner.py`가 CLI 파싱과 3단계 오케스트레이션을 담당하고, `travel/` 패키지가 관심사별로 분리된다. LLM 실패(재시도 후 중단)와 지도 API 실패(기록 후 계속 진행)의 처리 정책이 정반대이므로 모듈을 분리한다. 모든 오류는 `ErrorCollector`에 모여 원본 JSON과 리포트에 함께 기록된다.

**Tech Stack:** Python 3.10+, `requests`(HTTP), `python-dotenv`(환경변수), `pytest`(테스트). LLM은 Google Gemini `gemini-2.5-flash` REST API(POST), 장소 검색은 Kakao Local 키워드 검색 REST API(GET). SDK는 사용하지 않는다.

## Global Constraints

- Python 3.10 이상. 런타임 의존성은 `requests`, `python-dotenv` 두 개만. 테스트 의존성 `pytest`는 `requirements-dev.txt`로 분리한다.
- API 키를 코드·README·결과물·로그 어디에도 하드코딩하거나 출력하지 않는다. 오류 로그에는 상태 코드와 응답 본문 앞 200자까지만 남긴다.
- 환경변수 이름: `GEMINI_API_KEY`, `KAKAO_REST_API_KEY`.
- 모든 HTTP 요청에 `timeout=15`를 설정한다.
- 재시도는 **LLM JSON 파싱 실패 1회**가 유일하다. 네트워크 오류 자동 재시도, 맛집 0건 시 키워드 변경 재검색은 하지 않는다.
- 지도 API 오류는 도시 단위로 격리한다. 한 도시가 실패해도 나머지 도시 검색은 계속한다.
- 오류 항목 형식은 `{"step": str, "type": str, "message": str}`이며 `step`은 `config` / `llm_recommend` / `place_search` / `llm_report` 중 하나다.
- Gemini의 `responseMimeType: "application/json"` 옵션은 사용하지 않는다(파싱 재시도 로직이 죽은 코드가 되는 것을 방지).
- 파일 인코딩은 읽기·쓰기 모두 `encoding="utf-8"`을 명시한다(Windows 기본 인코딩 문제 방지).
- 모든 커밋은 각 Task 마지막 단계에서 수행한다.

---

## File Structure

| 파일 | 책임 | Task |
|---|---|---|
| `requirements.txt` | 런타임 의존성 | 1 |
| `requirements-dev.txt` | 테스트 의존성 | 1 |
| `.env.example` | 키 이름만 (값 없음) | 1 |
| `travel/__init__.py` | 패키지 마커 | 1 |
| `travel/errors.py` | `ErrorCollector` — 순수 데이터 수집, 의존성 없음 | 1 |
| `travel/config.py` | 환경변수 로드와 키 검증. HTTP를 모른다 | 2 |
| `travel_planner.py` | CLI 파싱, 날짜 검증, 오케스트레이션, 캐싱 | 3, 7 |
| `travel/llm.py` | Gemini HTTP 호출, JSON 추출, 1회 재시도, 응답 검증 | 4 |
| `travel/places.py` | Kakao HTTP 호출, 상태코드→오류유형 매핑, 응답 정규화 | 5 |
| `travel/report.py` | 프롬프트 조립, 폴백 템플릿, 파일 저장/로드 | 6 |
| `tests/` | 순수 함수 단위 테스트 | 1~6 |
| `README.md` | 문서 | 8 |

---

### Task 1: 프로젝트 스캐폴딩과 ErrorCollector

**Files:**
- Create: `requirements.txt`, `requirements-dev.txt`, `.env.example`
- Create: `travel/__init__.py`, `travel/errors.py`
- Test: `tests/test_errors.py`

**Interfaces:**
- Consumes: 없음
- Produces:
  - `ErrorCollector()` — 생성자 인자 없음
  - `ErrorCollector.add(step: str, type_: str, message: str) -> None`
  - `ErrorCollector.to_list() -> list[dict]` — `{"step","type","message"}` 딕셔너리 리스트
  - `ErrorCollector.is_empty() -> bool`

- [ ] **Step 1: 의존성 파일과 .env.example 생성**

`requirements.txt`:
```
requests>=2.31.0
python-dotenv>=1.0.0
```

`requirements-dev.txt`:
```
-r requirements.txt
pytest>=8.0.0
```

`.env.example` — 값은 절대 채우지 않는다:
```
GEMINI_API_KEY=
KAKAO_REST_API_KEY=
```

`travel/__init__.py` — 빈 파일로 생성한다.

- [ ] **Step 2: 실패하는 테스트 작성**

`tests/test_errors.py`:
```python
from travel.errors import ErrorCollector


def test_new_collector_is_empty():
    collector = ErrorCollector()
    assert collector.is_empty() is True
    assert collector.to_list() == []


def test_add_records_step_type_and_message():
    collector = ErrorCollector()
    collector.add("place_search", "EMPTY_RESULT", "0 results for query=강릉 맛집")
    assert collector.is_empty() is False
    assert collector.to_list() == [
        {
            "step": "place_search",
            "type": "EMPTY_RESULT",
            "message": "0 results for query=강릉 맛집",
        }
    ]


def test_add_preserves_insertion_order():
    collector = ErrorCollector()
    collector.add("llm_recommend", "PARSE_ERROR", "first")
    collector.add("place_search", "AUTH_ERROR", "second")
    assert [item["message"] for item in collector.to_list()] == ["first", "second"]


def test_to_list_returns_a_copy():
    collector = ErrorCollector()
    collector.add("place_search", "AUTH_ERROR", "HTTP 401")
    collector.to_list().append({"step": "x", "type": "y", "message": "z"})
    assert len(collector.to_list()) == 1
```

- [ ] **Step 3: 테스트가 실패하는지 확인**

Run: `python -m pytest tests/test_errors.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'travel.errors'`

- [ ] **Step 4: 최소 구현 작성**

`travel/errors.py`:
```python
"""실행 중 발생한 오류를 수집한다. 다른 모듈에 의존하지 않는 순수 데이터 구조."""


class ErrorCollector:
    """오류를 {step, type, message} 형태로 순서대로 모은다."""

    def __init__(self):
        self._items = []

    def add(self, step, type_, message):
        """오류 하나를 기록한다.

        step: config / llm_recommend / place_search / llm_report
        type_: MISSING_KEY / PARSE_ERROR / AUTH_ERROR / QUOTA_ERROR /
               SERVER_ERROR / NETWORK_ERROR / EMPTY_RESULT / REPORT_ERROR
        """
        self._items.append({"step": step, "type": type_, "message": str(message)})

    def to_list(self):
        """수집한 오류 목록의 복사본을 돌려준다."""
        return list(self._items)

    def is_empty(self):
        return len(self._items) == 0
```

- [ ] **Step 5: 테스트 통과 확인**

Run: `python -m pytest tests/test_errors.py -v`
Expected: PASS (4 passed)

- [ ] **Step 6: 커밋**

```bash
git add requirements.txt requirements-dev.txt .env.example travel/ tests/
git commit -m "feat: add project scaffolding and ErrorCollector"
```

---

### Task 2: 환경변수 기반 API 키 관리

**Files:**
- Create: `travel/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Consumes: 없음
- Produces:
  - `MissingKeyError(Exception)` — 속성 `missing: list[str]`
  - `load_keys(env: dict | None = None) -> dict` — `{"gemini": str, "kakao": str}` 반환. 누락 시 `MissingKeyError` 발생
  - `format_setup_guide(missing: list[str]) -> str` — 사용자 안내 문자열
  - `GEMINI_ENV_NAME = "GEMINI_API_KEY"`, `KAKAO_ENV_NAME = "KAKAO_REST_API_KEY"`

`load_keys`는 테스트 가능성을 위해 `env` 딕셔너리를 주입받는다. `env`가 `None`이면 `.env`를 로드한 뒤 `os.environ`을 사용한다.

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_config.py`:
```python
import pytest

from travel.config import (
    KAKAO_ENV_NAME,
    GEMINI_ENV_NAME,
    MissingKeyError,
    format_setup_guide,
    load_keys,
)


def test_load_keys_returns_both_keys():
    env = {GEMINI_ENV_NAME: "g-key", KAKAO_ENV_NAME: "k-key"}
    assert load_keys(env) == {"gemini": "g-key", "kakao": "k-key"}


def test_load_keys_strips_whitespace():
    env = {GEMINI_ENV_NAME: "  g-key  ", KAKAO_ENV_NAME: "k-key"}
    assert load_keys(env)["gemini"] == "g-key"


def test_missing_key_raises_with_names():
    with pytest.raises(MissingKeyError) as exc_info:
        load_keys({GEMINI_ENV_NAME: "g-key"})
    assert exc_info.value.missing == [KAKAO_ENV_NAME]


def test_empty_string_counts_as_missing():
    with pytest.raises(MissingKeyError) as exc_info:
        load_keys({GEMINI_ENV_NAME: "", KAKAO_ENV_NAME: "   "})
    assert exc_info.value.missing == [GEMINI_ENV_NAME, KAKAO_ENV_NAME]


def test_setup_guide_mentions_missing_names_and_dotenv():
    guide = format_setup_guide([KAKAO_ENV_NAME])
    assert KAKAO_ENV_NAME in guide
    assert ".env" in guide


def test_setup_guide_does_not_contain_key_values():
    # 안내문은 키 이름만 다루며 값을 절대 포함하지 않는다
    guide = format_setup_guide([GEMINI_ENV_NAME])
    assert "YOUR_KEY" in guide
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `python -m pytest tests/test_config.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'travel.config'`

- [ ] **Step 3: 최소 구현 작성**

`travel/config.py`:
```python
"""API 키를 환경변수 또는 .env에서 읽어온다. HTTP를 알지 못한다."""

import os

from dotenv import load_dotenv

GEMINI_ENV_NAME = "GEMINI_API_KEY"
KAKAO_ENV_NAME = "KAKAO_REST_API_KEY"


class MissingKeyError(Exception):
    """필수 API 키가 설정되지 않았을 때 발생한다."""

    def __init__(self, missing):
        self.missing = missing
        super().__init__(f"missing API keys: {', '.join(missing)}")


def load_keys(env=None):
    """API 키를 읽어 {"gemini": ..., "kakao": ...}로 돌려준다.

    env가 None이면 .env를 로드한 뒤 os.environ을 사용한다.
    키가 없거나 공백뿐이면 MissingKeyError를 발생시킨다.
    """
    if env is None:
        load_dotenv()
        env = os.environ

    values = {}
    missing = []
    for label, name in (("gemini", GEMINI_ENV_NAME), ("kakao", KAKAO_ENV_NAME)):
        value = (env.get(name) or "").strip()
        if not value:
            missing.append(name)
        else:
            values[label] = value

    if missing:
        raise MissingKeyError(missing)
    return values


def format_setup_guide(missing):
    """키 설정 방법 안내문을 만든다. 실제 키 값은 포함하지 않는다."""
    lines = [
        "다음 환경변수가 설정되지 않았습니다: " + ", ".join(missing),
        "",
        "설정 방법 1) 프로젝트 루트에 .env 파일을 만들고 아래 형식으로 값을 채웁니다.",
    ]
    lines += [f"    {name}=YOUR_KEY" for name in missing]
    lines += [
        "",
        "설정 방법 2) 현재 터미널 세션에만 적용하려면:",
        "  Windows PowerShell:",
    ]
    lines += [f'    $env:{name}="YOUR_KEY"' for name in missing]
    lines += ["  macOS / Linux:"]
    lines += [f'    export {name}="YOUR_KEY"' for name in missing]
    lines += [
        "",
        "키 발급: Gemini는 https://aistudio.google.com/apikey ,",
        "         Kakao는 https://developers.kakao.com 에서 REST API 키를 발급받습니다.",
        ".env 파일은 .gitignore에 포함되어 있으므로 커밋되지 않습니다.",
    ]
    return "\n".join(lines)
```

- [ ] **Step 4: 테스트 통과 확인**

Run: `python -m pytest tests/test_config.py -v`
Expected: PASS (6 passed)

- [ ] **Step 5: 커밋**

```bash
git add travel/config.py tests/test_config.py
git commit -m "feat: load API keys from env with setup guidance"
```

---

### Task 3: CLI 골격 — 날짜 검증과 키 확인

이 시점에서 프로그램이 실행 가능해진다. API는 아직 호출하지 않는다.

**Files:**
- Create: `travel_planner.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: `travel.config.load_keys`, `travel.config.MissingKeyError`, `travel.config.format_setup_guide`
- Produces:
  - `parse_date(value: str) -> str` — `YYYY-MM-DD` 검증 후 원문 반환. 실패 시 `argparse.ArgumentTypeError`
  - `build_parser() -> argparse.ArgumentParser`
  - `main(argv: list[str] | None = None) -> int` — 종료 코드 반환

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_cli.py`:
```python
import argparse

import pytest

from travel_planner import build_parser, parse_date


def test_parse_date_accepts_valid_date():
    assert parse_date("2026-03-15") == "2026-03-15"


@pytest.mark.parametrize(
    "bad",
    ["2026/03/15", "26-03-15", "2026-13-01", "2026-02-30", "내일", "", "2026-3-5"],
)
def test_parse_date_rejects_invalid(bad):
    with pytest.raises(argparse.ArgumentTypeError):
        parse_date(bad)


def test_parser_requires_date():
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args([])


def test_parser_reads_date_and_refresh():
    parser = build_parser()
    args = parser.parse_args(["--date", "2026-03-15", "--refresh"])
    assert args.date == "2026-03-15"
    assert args.refresh is True


def test_refresh_defaults_to_false():
    parser = build_parser()
    args = parser.parse_args(["--date", "2026-03-15"])
    assert args.refresh is False
```

`2026-3-5`를 거부해야 하므로 `strptime`만으로는 부족하다. `strptime`은 한 자리 월/일도 통과시키기 때문에, 파싱 결과를 다시 포맷하여 원문과 비교한다.

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `python -m pytest tests/test_cli.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'travel_planner'`

- [ ] **Step 3: 최소 구현 작성**

`travel_planner.py`:
```python
"""국내 여행 추천 CLI 프로그램."""

import argparse
import sys
from datetime import datetime

from travel.config import MissingKeyError, format_setup_guide, load_keys

DATE_FORMAT = "%Y-%m-%d"


def parse_date(value):
    """YYYY-MM-DD 형식인지 검증하고 원문을 그대로 돌려준다."""
    try:
        parsed = datetime.strptime(value, DATE_FORMAT)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"날짜 형식이 올바르지 않습니다: {value!r} (예: 2026-03-15)"
        )
    # strptime은 '2026-3-5'도 통과시키므로 다시 포맷해 원문과 비교한다
    if parsed.strftime(DATE_FORMAT) != value:
        raise argparse.ArgumentTypeError(
            f"날짜는 YYYY-MM-DD 형식이어야 합니다: {value!r} (예: 2026-03-15)"
        )
    return value


def build_parser():
    parser = argparse.ArgumentParser(
        prog="travel_planner.py",
        description="여행 날짜를 입력하면 국내 여행 추천 리포트를 생성합니다.",
    )
    parser.add_argument(
        "--date",
        required=True,
        type=parse_date,
        metavar="YYYY-MM-DD",
        help='여행 날짜 (예: --date "2026-03-15")',
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="저장된 원본 JSON 캐시를 무시하고 API를 새로 호출합니다.",
    )
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        keys = load_keys()
    except MissingKeyError as exc:
        print("[오류] API 키가 설정되지 않아 실행할 수 없습니다.\n", file=sys.stderr)
        print(format_setup_guide(exc.missing), file=sys.stderr)
        return 1

    print(f"여행 날짜: {args.date}")
    print(f"API 키 확인 완료 (gemini, kakao)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

`keys`는 다음 Task에서 사용한다. 지금은 로드 성공 여부만 확인한다.

- [ ] **Step 4: 테스트 통과 확인**

Run: `python -m pytest tests/ -v`
Expected: PASS (전체 통과)

- [ ] **Step 5: 실제 실행으로 검증**

```bash
python travel_planner.py --date "2026/03/15"
```
Expected: usage 출력 + `날짜는 YYYY-MM-DD 형식이어야 합니다` + 종료 코드 2

```bash
python travel_planner.py
```
Expected: `the following arguments are required: --date` + 종료 코드 2

키를 설정하지 않은 상태에서:
```bash
python travel_planner.py --date "2026-03-15"
```
Expected: 키 설정 안내문 출력 + 종료 코드 1

- [ ] **Step 6: 커밋**

```bash
git add travel_planner.py tests/test_cli.py
git commit -m "feat: add CLI with date validation and key check"
```

---

### Task 4: Gemini 연동 — 1차 추천 JSON

**Files:**
- Create: `travel/llm.py`
- Test: `tests/test_llm.py`

**Interfaces:**
- Consumes: `travel.errors.ErrorCollector`
- Produces:
  - `LLMError(Exception)`
  - `call_gemini(api_key: str, prompt: str, timeout: int = 15) -> str` — 응답 본문 텍스트
  - `extract_json(text: str) -> dict` — 코드펜스 제거 후 파싱. 실패 시 `ValueError`
  - `normalize_recommendation(data: dict) -> dict` — 검증 및 최상위 필드 보충. 실패 시 `ValueError`
  - `build_recommend_prompt(date: str) -> str`
  - `build_retry_prompt(date: str) -> str`
  - `get_recommendation(api_key: str, date: str, errors: ErrorCollector) -> dict` — 1회 재시도 포함. 최종 실패 시 `LLMError`

- [ ] **Step 1: 순수 함수에 대한 실패하는 테스트 작성**

`tests/test_llm.py`:
```python
import pytest

from travel.llm import build_recommend_prompt, extract_json, normalize_recommendation

VALID = {
    "recommended_cities": [
        {
            "city": "제주",
            "weather": "3월 중순 평균 15도 내외",
            "events": ["유채꽃 축제"],
            "reason": "봄꽃을 즐기기 좋습니다.",
        },
        {
            "city": "강릉",
            "weather": "쌀쌀하고 맑음",
            "events": [],
            "reason": "바다를 보기 좋습니다.",
        },
    ]
}


def test_extract_json_parses_plain_json():
    assert extract_json('{"a": 1}') == {"a": 1}


def test_extract_json_strips_code_fence():
    text = '```json\n{"a": 1}\n```'
    assert extract_json(text) == {"a": 1}


def test_extract_json_strips_bare_fence():
    text = '```\n{"a": 1}\n```'
    assert extract_json(text) == {"a": 1}


def test_extract_json_handles_surrounding_prose():
    text = '알겠습니다.\n```json\n{"a": 1}\n```\n도움이 되었길 바랍니다.'
    assert extract_json(text) == {"a": 1}


def test_extract_json_raises_on_garbage():
    with pytest.raises(ValueError):
        extract_json("죄송하지만 답변할 수 없습니다.")


def test_extract_json_raises_on_non_object():
    with pytest.raises(ValueError):
        extract_json("[1, 2, 3]")


def test_normalize_fills_top_level_fields_from_first_city():
    result = normalize_recommendation(dict(VALID))
    assert result["recommended_city"] == "제주"
    assert result["weather"] == "3월 중순 평균 15도 내외"
    assert result["events"] == ["유채꽃 축제"]
    assert result["reason"] == "봄꽃을 즐기기 좋습니다."


def test_normalize_keeps_all_cities():
    result = normalize_recommendation(dict(VALID))
    assert [c["city"] for c in result["recommended_cities"]] == ["제주", "강릉"]


def test_normalize_accepts_single_city():
    data = {"recommended_cities": [VALID["recommended_cities"][0]]}
    result = normalize_recommendation(data)
    assert result["recommended_city"] == "제주"


def test_normalize_coerces_missing_events_to_empty_list():
    data = {"recommended_cities": [{"city": "제주", "weather": "온화", "reason": "좋음"}]}
    result = normalize_recommendation(data)
    assert result["recommended_cities"][0]["events"] == []
    assert result["events"] == []


def test_normalize_rejects_empty_cities():
    with pytest.raises(ValueError):
        normalize_recommendation({"recommended_cities": []})


def test_normalize_rejects_missing_key():
    with pytest.raises(ValueError):
        normalize_recommendation({"city": "제주"})


def test_normalize_rejects_city_without_name():
    with pytest.raises(ValueError):
        normalize_recommendation({"recommended_cities": [{"weather": "온화"}]})


def test_recommend_prompt_contains_date_and_schema_keys():
    prompt = build_recommend_prompt("2026-03-15")
    assert "2026-03-15" in prompt
    assert "recommended_cities" in prompt
    assert "JSON" in prompt
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `python -m pytest tests/test_llm.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'travel.llm'`

- [ ] **Step 3: 최소 구현 작성**

`travel/llm.py`:
```python
"""Gemini REST API 호출과 JSON 응답 처리. 파일 저장을 알지 못한다."""

import json
import re

import requests

GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_URL = (
    f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
)
TIMEOUT = 15

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


class LLMError(Exception):
    """LLM 호출 또는 파싱이 최종적으로 실패했을 때 발생한다."""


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
        raise LLMError(f"요청 시간 초과({timeout}초)")
    except requests.exceptions.RequestException as exc:
        raise LLMError(f"네트워크 오류: {type(exc).__name__}")

    if response.status_code != 200:
        # 응답 본문은 앞부분만 남긴다. 키가 로그에 남지 않도록 헤더는 출력하지 않는다.
        raise LLMError(f"HTTP {response.status_code}: {response.text[:200]}")

    try:
        data = response.json()
        return data["candidates"][0]["content"]["parts"][0]["text"]
    except (ValueError, KeyError, IndexError) as exc:
        raise LLMError(f"예상과 다른 응답 구조: {type(exc).__name__}")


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


def build_recommend_prompt(date):
    return f"""당신은 국내 여행 플래너입니다.
여행 날짜는 {date} 입니다. 이 시기에 여행하기 좋은 대한민국 국내 지역 2~3곳을 추천하세요.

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


def get_recommendation(api_key, date, errors):
    """1차 추천 JSON을 얻는다. 파싱 실패 시 단 1회만 재시도한다."""
    prompts = [build_recommend_prompt(date), build_retry_prompt(date)]

    for attempt, prompt in enumerate(prompts, start=1):
        try:
            raw = call_gemini(api_key, prompt)
            return normalize_recommendation(extract_json(raw))
        except (ValueError, LLMError) as exc:
            errors.add("llm_recommend", "PARSE_ERROR", f"attempt {attempt}: {exc}")
            if attempt == len(prompts):
                raise LLMError(f"1차 추천 생성 실패(재시도 1회 포함): {exc}")
            print("    - 응답 파싱 실패. 프롬프트를 단순화하여 1회 재시도합니다...")

    raise LLMError("1차 추천 생성 실패")
```

`get_recommendation`은 `call_gemini`의 네트워크 오류도 `LLMError`로 잡아 재시도 대상에 포함한다. 재시도는 총 2회 호출(최초 1회 + 재시도 1회)을 넘지 않는다.

- [ ] **Step 4: 테스트 통과 확인**

Run: `python -m pytest tests/test_llm.py -v`
Expected: PASS (14 passed)

- [ ] **Step 5: 실제 API로 스모크 테스트**

키를 설정한 뒤 다음을 실행한다:
```bash
python -c "from travel.config import load_keys; from travel.errors import ErrorCollector; from travel.llm import get_recommendation; import json; print(json.dumps(get_recommendation(load_keys()['gemini'], '2026-03-15', ErrorCollector()), ensure_ascii=False, indent=2))"
```
Expected: `recommended_cities`에 2~3개 도시가 담긴 JSON 출력

- [ ] **Step 6: 커밋**

```bash
git add travel/llm.py tests/test_llm.py
git commit -m "feat: add Gemini recommendation with JSON parse retry"
```

---

### Task 5: Kakao Local 연동 — 맛집 검색

**Files:**
- Create: `travel/places.py`
- Test: `tests/test_places.py`

**Interfaces:**
- Consumes: `travel.errors.ErrorCollector`
- Produces:
  - `classify_http_error(status: int) -> str` — `AUTH_ERROR` / `QUOTA_ERROR` / `SERVER_ERROR` / `HTTP_ERROR`
  - `normalize_place(item: dict) -> dict` — `{name, address, category, url, x, y}`
  - `search_restaurants(api_key: str, city: str, errors: ErrorCollector, size: int = 5) -> list[dict]` — 실패 시 빈 리스트 반환. 예외를 밖으로 던지지 않는다

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_places.py`:
```python
from travel.places import classify_http_error, normalize_place

KAKAO_ITEM = {
    "place_name": "흑돼지 맛집",
    "address_name": "제주특별자치도 제주시 이도이동 1234",
    "road_address_name": "제주특별자치도 제주시 중앙로 100",
    "category_name": "음식점 > 한식 > 육류,고기",
    "place_url": "http://place.map.kakao.com/12345",
    "x": "126.5311884",
    "y": "33.4996213",
}


def test_classify_auth_errors():
    assert classify_http_error(401) == "AUTH_ERROR"
    assert classify_http_error(403) == "AUTH_ERROR"


def test_classify_quota_error():
    assert classify_http_error(429) == "QUOTA_ERROR"


def test_classify_server_error():
    assert classify_http_error(500) == "SERVER_ERROR"
    assert classify_http_error(503) == "SERVER_ERROR"


def test_classify_other_error():
    assert classify_http_error(400) == "HTTP_ERROR"


def test_normalize_maps_all_fields():
    result = normalize_place(KAKAO_ITEM)
    assert result["name"] == "흑돼지 맛집"
    assert result["category"] == "음식점 > 한식 > 육류,고기"
    assert result["url"] == "http://place.map.kakao.com/12345"


def test_normalize_prefers_road_address():
    assert normalize_place(KAKAO_ITEM)["address"] == "제주특별자치도 제주시 중앙로 100"


def test_normalize_falls_back_to_lot_address():
    item = dict(KAKAO_ITEM, road_address_name="")
    assert normalize_place(item)["address"] == "제주특별자치도 제주시 이도이동 1234"


def test_normalize_converts_coordinates_to_float():
    result = normalize_place(KAKAO_ITEM)
    assert result["x"] == 126.5311884
    assert result["y"] == 33.4996213


def test_normalize_handles_bad_coordinates():
    item = dict(KAKAO_ITEM, x="", y="없음")
    result = normalize_place(item)
    assert result["x"] is None
    assert result["y"] is None


def test_normalize_handles_missing_optional_fields():
    result = normalize_place({"place_name": "이름만 있는 가게"})
    assert result["name"] == "이름만 있는 가게"
    assert result["address"] == ""
    assert result["category"] == ""
    assert result["url"] == ""
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `python -m pytest tests/test_places.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'travel.places'`

- [ ] **Step 3: 최소 구현 작성**

`travel/places.py`:
```python
"""Kakao Local 키워드 검색. LLM을 알지 못한다.

이 모듈의 함수는 예외를 밖으로 던지지 않는다. 모든 실패는 ErrorCollector에
기록되고 빈 리스트로 반환된다. 지도 API 실패는 리포트 생성을 막지 않아야 한다.
"""

import requests

KAKAO_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"
TIMEOUT = 15


def classify_http_error(status):
    """HTTP 상태 코드를 오류 유형 문자열로 매핑한다."""
    if status in (401, 403):
        return "AUTH_ERROR"
    if status == 429:
        return "QUOTA_ERROR"
    if 500 <= status < 600:
        return "SERVER_ERROR"
    return "HTTP_ERROR"


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_place(item):
    """Kakao 응답 항목을 내부 스키마로 변환한다.

    Kakao는 좌표 x(경도) / y(위도)를 문자열로 반환하므로 float으로 바꾼다.
    """
    return {
        "name": item.get("place_name", ""),
        "address": item.get("road_address_name") or item.get("address_name", ""),
        "category": item.get("category_name", ""),
        "url": item.get("place_url", ""),
        "x": _to_float(item.get("x")),
        "y": _to_float(item.get("y")),
    }


def search_restaurants(api_key, city, errors, size=5):
    """도시 이름으로 맛집을 검색한다. 실패하면 빈 리스트를 돌려준다."""
    query = f"{city} 맛집"
    headers = {"Authorization": f"KakaoAK {api_key}"}
    params = {"query": query, "size": size}

    try:
        response = requests.get(
            KAKAO_URL, headers=headers, params=params, timeout=TIMEOUT
        )
    except requests.exceptions.Timeout:
        errors.add("place_search", "NETWORK_ERROR", f"timeout for query={query}")
        return []
    except requests.exceptions.RequestException as exc:
        errors.add(
            "place_search", "NETWORK_ERROR", f"{type(exc).__name__} for query={query}"
        )
        return []

    if response.status_code != 200:
        errors.add(
            "place_search",
            classify_http_error(response.status_code),
            f"HTTP {response.status_code} for query={query}",
        )
        return []

    try:
        documents = response.json().get("documents", [])
    except ValueError:
        errors.add("place_search", "PARSE_ERROR", f"invalid JSON for query={query}")
        return []

    if not documents:
        errors.add("place_search", "EMPTY_RESULT", f"0 results for query={query}")
        return []

    return [normalize_place(item) for item in documents]
```

- [ ] **Step 4: 테스트 통과 확인**

Run: `python -m pytest tests/test_places.py -v`
Expected: PASS (10 passed)

- [ ] **Step 5: 실제 API로 스모크 테스트**

```bash
python -c "from travel.config import load_keys; from travel.errors import ErrorCollector; from travel.places import search_restaurants; import json; e=ErrorCollector(); print(json.dumps(search_restaurants(load_keys()['kakao'], '제주', e), ensure_ascii=False, indent=2)); print(e.to_list())"
```
Expected: 맛집 5건 출력, 오류 목록은 빈 리스트

인증 실패도 확인한다:
```bash
python -c "from travel.errors import ErrorCollector; from travel.places import search_restaurants; e=ErrorCollector(); print(search_restaurants('WRONG_KEY', '제주', e)); print(e.to_list())"
```
Expected: `[]` 와 `[{'step': 'place_search', 'type': 'AUTH_ERROR', 'message': 'HTTP 401 for query=제주 맛집'}]`

- [ ] **Step 6: 커밋**

```bash
git add travel/places.py tests/test_places.py
git commit -m "feat: add Kakao Local restaurant search with error isolation"
```

---

### Task 6: 리포트 생성과 파일 입출력

**Files:**
- Create: `travel/report.py`
- Test: `tests/test_report.py`

**Interfaces:**
- Consumes: `travel.llm.call_gemini`, `travel.llm.LLMError`, `travel.errors.ErrorCollector`
- Produces:
  - `RESULTS_DIR = Path("results")`
  - `raw_path(date: str, results_dir: Path = RESULTS_DIR) -> Path` — `results/{date}_raw.json`
  - `report_path(date: str, results_dir: Path = RESULTS_DIR) -> Path` — `results/{date}_travel_plan.md`
  - `save_raw(date: str, payload: dict, results_dir=RESULTS_DIR) -> Path`
  - `load_raw(date: str, results_dir=RESULTS_DIR) -> dict | None` — 없거나 손상되면 `None`
  - `build_report_prompt(date, recommendation, restaurants_by_city, errors_list) -> str`
  - `build_fallback_report(date, recommendation, restaurants_by_city, errors_list) -> str`
  - `generate_report(api_key, date, recommendation, restaurants_by_city, errors) -> str` — LLM 실패 시 폴백 반환
  - `save_report(date, markdown, results_dir=RESULTS_DIR) -> Path`

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_report.py`:
```python
import json

from travel.report import (
    build_fallback_report,
    build_report_prompt,
    load_raw,
    raw_path,
    report_path,
    save_raw,
)

RECOMMENDATION = {
    "recommended_city": "제주",
    "weather": "온화함",
    "events": ["유채꽃 축제"],
    "reason": "봄꽃이 좋습니다.",
    "recommended_cities": [
        {
            "city": "제주",
            "weather": "온화함",
            "events": ["유채꽃 축제"],
            "reason": "봄꽃이 좋습니다.",
        },
        {"city": "강릉", "weather": "쌀쌀함", "events": [], "reason": "바다가 좋습니다."},
    ],
}

RESTAURANTS = {
    "제주": [
        {
            "name": "흑돼지 맛집",
            "address": "제주시 중앙로 100",
            "category": "음식점 > 한식",
            "url": "http://place.map.kakao.com/12345",
            "x": 126.5,
            "y": 33.4,
        }
    ],
    "강릉": [],
}


def test_paths_use_date(tmp_path):
    assert raw_path("2026-03-15", tmp_path).name == "2026-03-15_raw.json"
    assert report_path("2026-03-15", tmp_path).name == "2026-03-15_travel_plan.md"


def test_save_raw_creates_directory_and_file(tmp_path):
    target = tmp_path / "nested" / "results"
    path = save_raw("2026-03-15", {"date": "2026-03-15"}, target)
    assert path.exists()
    assert json.loads(path.read_text(encoding="utf-8"))["date"] == "2026-03-15"


def test_save_raw_writes_readable_korean(tmp_path):
    path = save_raw("2026-03-15", {"city": "제주"}, tmp_path)
    assert "제주" in path.read_text(encoding="utf-8")


def test_load_raw_returns_none_when_absent(tmp_path):
    assert load_raw("2026-03-15", tmp_path) is None


def test_load_raw_reads_saved_payload(tmp_path):
    save_raw("2026-03-15", {"date": "2026-03-15"}, tmp_path)
    assert load_raw("2026-03-15", tmp_path)["date"] == "2026-03-15"


def test_load_raw_returns_none_on_corrupt_file(tmp_path):
    raw_path("2026-03-15", tmp_path).parent.mkdir(parents=True, exist_ok=True)
    raw_path("2026-03-15", tmp_path).write_text("{broken", encoding="utf-8")
    assert load_raw("2026-03-15", tmp_path) is None


def test_fallback_report_has_all_required_sections():
    md = build_fallback_report("2026-03-15", RECOMMENDATION, RESTAURANTS, [])
    for heading in ["# 2026-03-15", "## 추천 지역", "## 오류 요약"]:
        assert heading in md
    for heading in ["추천 이유", "날씨 요약", "행사/축제", "맛집 추천", "1일 일정"]:
        assert heading in md


def test_fallback_report_lists_restaurants():
    md = build_fallback_report("2026-03-15", RECOMMENDATION, RESTAURANTS, [])
    assert "흑돼지 맛집" in md
    assert "제주시 중앙로 100" in md


def test_fallback_report_marks_empty_city_as_no_data():
    md = build_fallback_report("2026-03-15", RECOMMENDATION, RESTAURANTS, [])
    assert "데이터 없음" in md


def test_fallback_report_shows_none_when_no_errors():
    md = build_fallback_report("2026-03-15", RECOMMENDATION, RESTAURANTS, [])
    assert "없음" in md.split("## 오류 요약")[1]


def test_fallback_report_lists_errors():
    errors = [{"step": "place_search", "type": "AUTH_ERROR", "message": "HTTP 401"}]
    md = build_fallback_report("2026-03-15", RECOMMENDATION, RESTAURANTS, errors)
    section = md.split("## 오류 요약")[1]
    assert "AUTH_ERROR" in section
    assert "HTTP 401" in section


def test_report_prompt_includes_data_and_no_invention_rule():
    prompt = build_report_prompt("2026-03-15", RECOMMENDATION, RESTAURANTS, [])
    assert "2026-03-15" in prompt
    assert "흑돼지 맛집" in prompt
    assert "지어내지" in prompt
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `python -m pytest tests/test_report.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'travel.report'`

- [ ] **Step 3: 최소 구현 작성**

`travel/report.py`:
```python
"""리포트 프롬프트 조립, 폴백 템플릿, 결과 파일 입출력.

HTTP를 직접 호출하지 않고 llm 모듈을 통한다.
"""

import json
from pathlib import Path

from travel.llm import LLMError, call_gemini

RESULTS_DIR = Path("results")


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
        url = f"[바로가기]({item['url']})" if item.get("url") else "-"
        lines.append(
            f"| {item.get('name', '')} | {item.get('address', '') or '-'} "
            f"| {item.get('category', '') or '-'} | {url} |"
        )
    lines.append("")
    return lines


def build_fallback_report(date, recommendation, restaurants_by_city, errors_list):
    """LLM 리포트 생성이 실패했을 때 쓰는 템플릿 기반 리포트."""
    cities = recommendation.get("recommended_cities", [])
    lines = [
        f"# {date} 국내 여행 추천 리포트",
        "",
        "> 이 리포트는 LLM 리포트 생성 실패로 템플릿을 통해 자동 생성되었습니다.",
        "",
        "## 추천 지역",
        "",
        ", ".join(c["city"] for c in cities) or "정보 없음",
        "",
        "## 지역별 상세",
        "",
    ]

    for city in cities:
        name = city["city"]
        lines += [
            f"### {name}",
            "",
            "**추천 이유**",
            "",
            city.get("reason", "정보 없음"),
            "",
            "**날씨 요약**",
            "",
            city.get("weather", "정보 없음"),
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
        if markdown.strip():
            return markdown.strip()
        errors.add("llm_report", "REPORT_ERROR", "빈 응답")
    except LLMError as exc:
        errors.add("llm_report", "REPORT_ERROR", str(exc))

    print("    - 리포트 생성 실패. 템플릿 기반 리포트로 대체합니다.")
    return build_fallback_report(
        date, recommendation, restaurants_by_city, errors.to_list()
    )
```

폴백 리포트는 `errors.to_list()`를 `generate_report` 내부에서 다시 읽는다. 리포트 생성 실패 자체도 오류 목록에 포함시키기 위함이다.

- [ ] **Step 4: 테스트 통과 확인**

Run: `python -m pytest tests/test_report.py -v`
Expected: PASS (12 passed)

- [ ] **Step 5: 커밋**

```bash
git add travel/report.py tests/test_report.py
git commit -m "feat: add report generation with template fallback"
```

---

### Task 7: 오케스트레이션과 캐싱

**Files:**
- Modify: `travel_planner.py` (Task 3에서 만든 `main` 교체)
- Test: `tests/test_cli.py` (캐시 판단 함수 테스트 추가)

**Interfaces:**
- Consumes: Task 2, 4, 5, 6의 모든 공개 함수
- Produces: `run(date: str, refresh: bool, keys: dict) -> int`

- [ ] **Step 1: 실패하는 테스트 추가**

`tests/test_cli.py` 하단에 추가:
```python
from travel.report import save_raw
from travel_planner import load_cached


def test_load_cached_returns_none_when_refresh(tmp_path):
    save_raw("2026-03-15", {"recommendation": {}, "restaurants_by_city": {}}, tmp_path)
    assert load_cached("2026-03-15", refresh=True, results_dir=tmp_path) is None


def test_load_cached_returns_payload_when_present(tmp_path):
    payload = {
        "recommendation": {"recommended_cities": [{"city": "제주"}]},
        "restaurants_by_city": {"제주": []},
        "errors": [],
    }
    save_raw("2026-03-15", payload, tmp_path)
    cached = load_cached("2026-03-15", refresh=False, results_dir=tmp_path)
    assert cached["recommendation"]["recommended_cities"][0]["city"] == "제주"


def test_load_cached_rejects_payload_missing_recommendation(tmp_path):
    save_raw("2026-03-15", {"restaurants_by_city": {}}, tmp_path)
    assert load_cached("2026-03-15", refresh=False, results_dir=tmp_path) is None
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `python -m pytest tests/test_cli.py -v`
Expected: FAIL — `ImportError: cannot import name 'load_cached'`

- [ ] **Step 3: travel_planner.py 구현**

`travel_planner.py`의 import 블록과 `main`을 아래로 교체한다. `parse_date`와 `build_parser`는 Task 3의 것을 그대로 둔다.

```python
"""국내 여행 추천 CLI 프로그램."""

import argparse
import sys
from datetime import datetime

from travel.config import MissingKeyError, format_setup_guide, load_keys
from travel.errors import ErrorCollector
from travel.llm import LLMError, get_recommendation
from travel.places import search_restaurants
from travel.report import (
    RESULTS_DIR,
    generate_report,
    load_raw,
    save_raw,
    save_report,
)

DATE_FORMAT = "%Y-%m-%d"


def load_cached(date, refresh, results_dir=RESULTS_DIR):
    """재사용 가능한 원본 JSON이 있으면 돌려준다. 없으면 None."""
    if refresh:
        return None
    payload = load_raw(date, results_dir)
    if not payload:
        return None
    if not isinstance(payload.get("recommendation"), dict):
        return None
    if not isinstance(payload.get("restaurants_by_city"), dict):
        return None
    return payload


def run(date, refresh, keys, results_dir=RESULTS_DIR):
    errors = ErrorCollector()

    cached = load_cached(date, refresh, results_dir)
    if cached:
        print("[캐시] 저장된 원본 데이터를 재사용합니다. (--refresh 로 무시 가능)")
        recommendation = cached["recommendation"]
        restaurants_by_city = cached["restaurants_by_city"]
        for item in cached.get("errors", []):
            errors.add(item.get("step", ""), item.get("type", ""), item.get("message", ""))
    else:
        print("[1/3] 1차 추천 생성 중(LLM)...")
        try:
            recommendation = get_recommendation(keys["gemini"], date, errors)
        except LLMError as exc:
            print(f"[오류] 1차 추천을 생성하지 못했습니다: {exc}", file=sys.stderr)
            return 1
        cities = [c["city"] for c in recommendation["recommended_cities"]]
        print(f"    - recommended_cities: {cities}")

        print("[2/3] 맛집 검색 중(지도/장소 API)...")
        restaurants_by_city = {}
        for city in cities:
            found = search_restaurants(keys["kakao"], city, errors)
            restaurants_by_city[city] = found
            if found:
                print(f"    - {city}: 맛집 {len(found)}곳 검색 완료")
            else:
                print(f"    - {city}: 데이터 없음 (리포트는 계속 진행합니다)")

        save_raw(
            date,
            {
                "date": date,
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "recommendation": recommendation,
                "restaurants_by_city": restaurants_by_city,
                "errors": errors.to_list(),
            },
            results_dir,
        )

    print("[3/3] 최종 리포트 생성 중(LLM)...")
    markdown = generate_report(
        keys["gemini"], date, recommendation, restaurants_by_city, errors
    )
    report_file = save_report(date, markdown, results_dir)

    # 리포트 단계에서 발생한 오류까지 원본 JSON에 반영한다
    save_raw(
        date,
        {
            "date": date,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "recommendation": recommendation,
            "restaurants_by_city": restaurants_by_city,
            "errors": errors.to_list(),
        },
        results_dir,
    )

    print("    - 리포트 생성 완료")
    if not errors.is_empty():
        print(f"    - 오류 {len(errors.to_list())}건이 리포트의 오류 요약에 기록되었습니다.")
    print(f"\n완료! {report_file} 를 확인하세요.")
    return 0


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        keys = load_keys()
    except MissingKeyError as exc:
        print("[오류] API 키가 설정되지 않아 실행할 수 없습니다.\n", file=sys.stderr)
        print(format_setup_guide(exc.missing), file=sys.stderr)
        return 1

    return run(args.date, args.refresh, keys)


if __name__ == "__main__":
    sys.exit(main())
```

`save_raw`를 두 번 호출하는 것은 의도적이다. 첫 호출은 리포트 생성이 실패해도 API 결과가 보존되도록 하고, 두 번째 호출은 리포트 단계 오류까지 반영한다.

- [ ] **Step 4: 테스트 통과 확인**

Run: `python -m pytest tests/ -v`
Expected: PASS (전체 통과)

- [ ] **Step 5: 실제 실행 검증**

```bash
python travel_planner.py --date "2026-03-15"
```
Expected: `[1/3]` `[2/3]` `[3/3]` 로그와 `results/2026-03-15_raw.json`, `results/2026-03-15_travel_plan.md` 생성

같은 명령을 한 번 더 실행:
Expected: `[캐시]` 메시지 출력, `[1/3]`·`[2/3]` 로그 없이 리포트만 재생성

```bash
python travel_planner.py --date "2026-03-15" --refresh
```
Expected: 캐시 무시하고 `[1/3]`부터 다시 실행

- [ ] **Step 6: 커밋**

```bash
git add travel_planner.py tests/test_cli.py
git commit -m "feat: wire up orchestration with raw JSON caching"
```

---

### Task 8: 실패 시나리오 검증과 README

**Files:**
- Create: `README.md`
- Test: 수동 시나리오 검증

**Interfaces:**
- Consumes: 전체 프로그램
- Produces: 없음

- [ ] **Step 1: 전체 테스트 실행**

Run: `python -m pytest tests/ -v`
Expected: 전체 PASS. 실패가 있으면 여기서 고치고 진행한다.

- [ ] **Step 2: 실패 시나리오 수동 검증**

아래를 순서대로 실행하고 결과를 기록한다. 이 과제의 평가 지점은 정상 동작이 아니라
실패 시에도 중단되지 않는지이므로 전부 확인한다.

| # | 명령 | 기대 결과 |
|---|---|---|
| 1 | `python travel_planner.py --date "2026/03/15"` | usage 출력 후 종료 코드 2 |
| 2 | `python travel_planner.py` | `--date is required` 후 종료 코드 2 |
| 3 | `.env`의 `KAKAO_REST_API_KEY` 줄을 지우고 실행 | API 호출 없이 설정 안내 출력, 종료 코드 1 |
| 4 | `KAKAO_REST_API_KEY`를 `WRONG` 으로 바꾸고 `--refresh` 실행 | 맛집 "데이터 없음", 리포트 정상 생성, raw.json에 `AUTH_ERROR` |
| 5 | 4번 상태의 리포트 파일 확인 | 맛집 섹션에 "데이터 없음", 오류 요약에 AUTH_ERROR |
| 6 | 키 복구 후 같은 날짜 재실행 | `[캐시]` 메시지, API 호출 없이 리포트 재생성 |
| 7 | `--refresh` 재실행 | 캐시 무시하고 전체 재실행 |

- [ ] **Step 3: 결과물에 키가 없는지 확인**

```bash
git status --short
grep -rIl "AIza\|KakaoAK [A-Za-z0-9]" --exclude-dir=.git . || echo "키 노출 없음"
```
Expected: `.env`가 `git status`에 나타나지 않고, 키 문자열 검색 결과가 없다.
(`travel/places.py`의 `f"KakaoAK {api_key}"`는 리터럴 키가 아니므로 무시한다.)

- [ ] **Step 4: README.md 작성**

다음 항목을 모두 포함한다. 실제 키 값은 어디에도 쓰지 않는다.

1. **프로그램 개요** — 무엇을 하는 프로그램인지, 3단계 데이터 흐름 다이어그램
2. **사용 API** — Gemini(POST, `x-goog-api-key` 헤더), Kakao Local(GET, `Authorization: KakaoAK` 헤더). GET/POST 대비 설명
3. **설치** — `pip install -r requirements.txt`, Python 3.10 이상
4. **API 키 발급** — Google AI Studio, Kakao Developers 링크와 절차
5. **키 설정** — `.env` 방식과 환경변수 방식(PowerShell / bash) 양쪽. 값은 `YOUR_KEY`로 표기
6. **실행 방법** — `--date`, `--refresh` 옵션 설명과 예시 출력
7. **결과물 확인** — `results/{date}_raw.json`(1차 추천 + 맛집 + errors)과 `results/{date}_travel_plan.md` 구조
8. **에러 처리 정책** — 설계 문서 6장의 표를 요약해 옮긴다
9. **보안 주의사항** — 키를 코드/README/결과물에 쓰지 않는 이유 세 가지(공유 사고 방지, 키 교체 시 코드 수정 불필요, 과금 사고 예방), `.gitignore`에 `.env`와 `results/`가 포함되어 있다는 설명
10. **설계 선택 근거** — SDK 대신 `requests`를 쓴 이유, Gemini의 `responseMimeType` 강제 옵션을 쓰지 않은 이유
11. **테스트 실행** — `pip install -r requirements-dev.txt` 후 `python -m pytest tests/ -v`

- [ ] **Step 5: 커밋**

```bash
git add README.md
git commit -m "docs: add README with setup, usage, and security notes"
```

---

## Self-Review

**Spec coverage:**

| 스펙 항목 | Task |
|---|---|
| CLI `--date` 필수, 형식 검증 | 3 |
| `--refresh` 옵션 | 3, 7 |
| Gemini POST 연동 | 4 |
| Kakao Local GET 연동 | 5 |
| 1차 JSON 스키마(필수 4키 + 복수 도시) | 4 |
| 맛집 최소 필드(name/address/category/url/x/y) | 5 |
| JSON 파싱 실패 1회 재시도 | 4 |
| 키 미설정 즉시 종료 + 안내 | 2, 3 |
| 지도 API 실패 시 계속 진행 | 5, 7 |
| 0건 시 "데이터 없음" | 5, 6 |
| errors 배열 관리 | 1, 전 Task |
| 원본 JSON 저장 (추천 + 맛집 + errors) | 6, 7 |
| 마크다운 리포트 저장 | 6, 7 |
| 리포트 필수 섹션 6종 | 6 |
| 보너스: 복수 지역 | 4, 5, 6, 7 |
| 보너스: 캐싱 | 6, 7 |
| 키 보안 | 1, 2, 8 |
| README | 8 |
| 실패 시나리오 검증 | 8 |

누락 없음.

**Type consistency:** 함수 이름과 시그니처를 Task 간 대조 확인 완료 —
`ErrorCollector.add(step, type_, message)`, `search_restaurants(api_key, city, errors, size=5)`,
`generate_report(api_key, date, recommendation, restaurants_by_city, errors)`,
`save_raw(date, payload, results_dir)`, `load_raw(date, results_dir)`가 모든 참조 지점에서 일치한다.
맛집 아이템 키는 `name/address/category/url/x/y`로 Task 5·6·7에서 동일하다.

**Placeholder scan:** TBD/TODO 없음. 모든 코드 단계에 실제 코드 블록이 포함되어 있다.
