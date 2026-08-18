from unittest.mock import Mock, patch

import pytest
import requests

from travel.errors import ErrorCollector
from travel.llm import (
    GEMINI_URL,
    TIMEOUT,
    LLMError,
    build_recommend_prompt,
    call_gemini,
    extract_json,
    get_recommendation,
    normalize_recommendation,
)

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


# --- call_gemini ---------------------------------------------------------


def _mock_gemini_response(text):
    response = Mock()
    response.status_code = 200
    response.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": text}]}}]
    }
    return response


@patch("travel.llm.requests.post")
def test_call_gemini_success_extracts_text(mock_post):
    mock_post.return_value = _mock_gemini_response("hello world")

    result = call_gemini("TEST_KEY", "some prompt")

    assert result == "hello world"
    mock_post.assert_called_once()
    call_args = mock_post.call_args
    assert call_args.args[0] == GEMINI_URL
    assert call_args.kwargs["headers"]["x-goog-api-key"] == "TEST_KEY"
    assert call_args.kwargs["timeout"] == TIMEOUT
    assert call_args.kwargs["json"] == {
        "contents": [{"parts": [{"text": "some prompt"}]}]
    }


@patch("travel.llm.requests.post")
def test_call_gemini_body_omits_response_mime_type(mock_post):
    mock_post.return_value = _mock_gemini_response("hello")

    call_gemini("TEST_KEY", "some prompt")

    body = mock_post.call_args.kwargs["json"]
    assert "responseMimeType" not in body
    assert "generationConfig" not in body


@pytest.mark.parametrize("status", [401, 429, 500])
@patch("travel.llm.requests.post")
def test_call_gemini_non_200_raises_llm_error_with_status(mock_post, status):
    response = Mock()
    response.status_code = status
    response.text = "error body"
    mock_post.return_value = response

    with pytest.raises(LLMError) as exc_info:
        call_gemini("SECRET_KEY_VALUE", "prompt")

    message = str(exc_info.value)
    assert str(status) in message
    assert "SECRET_KEY_VALUE" not in message


@patch("travel.llm.requests.post")
def test_call_gemini_timeout_raises_llm_error(mock_post):
    mock_post.side_effect = requests.exceptions.Timeout()

    with pytest.raises(LLMError):
        call_gemini("TEST_KEY", "prompt")


@patch("travel.llm.requests.post")
def test_call_gemini_request_exception_raises_llm_error(mock_post):
    mock_post.side_effect = requests.exceptions.RequestException("boom")

    with pytest.raises(LLMError):
        call_gemini("TEST_KEY", "prompt")


@patch("travel.llm.requests.post")
def test_call_gemini_missing_text_path_raises_llm_error_not_keyerror(mock_post):
    response = Mock()
    response.status_code = 200
    response.json.return_value = {"candidates": []}
    mock_post.return_value = response

    with pytest.raises(LLMError):
        call_gemini("TEST_KEY", "prompt")


# --- get_recommendation ---------------------------------------------------

VALID_JSON_TEXT = '{"recommended_cities": [{"city": "제주", "weather": "맑음", "events": [], "reason": "좋음"}]}'


@patch("travel.llm.call_gemini")
def test_get_recommendation_succeeds_on_first_try_no_retry(mock_call):
    mock_call.return_value = VALID_JSON_TEXT
    errors = ErrorCollector()

    result = get_recommendation("TEST_KEY", "2026-03-15", errors)

    assert result["recommended_city"] == "제주"
    assert mock_call.call_count == 1
    assert errors.is_empty()


@patch("travel.llm.call_gemini")
def test_get_recommendation_retries_once_then_succeeds(mock_call):
    mock_call.side_effect = ["이건 JSON이 아닙니다", VALID_JSON_TEXT]
    errors = ErrorCollector()

    result = get_recommendation("TEST_KEY", "2026-03-15", errors)

    assert result["recommended_city"] == "제주"
    assert mock_call.call_count == 2
    error_list = errors.to_list()
    assert len(error_list) == 1
    assert error_list[0]["type"] == "PARSE_ERROR"


@patch("travel.llm.call_gemini")
def test_get_recommendation_both_attempts_fail_raises_after_exactly_two_calls(mock_call):
    mock_call.side_effect = ["garbage one", "garbage two"]
    errors = ErrorCollector()

    with pytest.raises(LLMError):
        get_recommendation("TEST_KEY", "2026-03-15", errors)

    assert mock_call.call_count == 2


@patch("travel.llm.call_gemini")
def test_get_recommendation_network_failure_on_first_call_consumes_single_retry(mock_call):
    mock_call.side_effect = [LLMError("네트워크 오류: ConnectionError"), VALID_JSON_TEXT]
    errors = ErrorCollector()

    result = get_recommendation("TEST_KEY", "2026-03-15", errors)

    assert result["recommended_city"] == "제주"
    assert mock_call.call_count == 2


@patch("travel.llm.call_gemini")
def test_get_recommendation_network_failure_both_calls_raises_after_two_calls(mock_call):
    mock_call.side_effect = [LLMError("타임아웃"), LLMError("타임아웃")]
    errors = ErrorCollector()

    with pytest.raises(LLMError):
        get_recommendation("TEST_KEY", "2026-03-15", errors)

    assert mock_call.call_count == 2


# --- 추천 지역 수 제한 (공개 배포용) ---


def test_limit_cities_는_지정한_수만큼_남긴다():
    from travel.llm import limit_cities

    rec = {
        "recommended_city": "제주",
        "recommended_cities": [{"city": "제주"}, {"city": "강릉"}, {"city": "경주"}],
    }
    trimmed = limit_cities(rec, 2)
    assert [c["city"] for c in trimmed["recommended_cities"]] == ["제주", "강릉"]
    assert trimmed["recommended_city"] == "제주"


def test_limit_cities_는_None이면_그대로_둔다():
    from travel.llm import limit_cities

    rec = {"recommended_cities": [{"city": "제주"}, {"city": "강릉"}, {"city": "경주"}]}
    assert limit_cities(rec, None) is rec


def test_limit_cities_는_원본을_바꾸지_않는다():
    from travel.llm import limit_cities

    rec = {"recommended_cities": [{"city": "제주"}, {"city": "강릉"}]}
    limit_cities(rec, 1)
    assert len(rec["recommended_cities"]) == 2


def test_limit_cities_는_이미_적으면_그대로_둔다():
    from travel.llm import limit_cities

    rec = {"recommended_cities": [{"city": "제주"}]}
    assert limit_cities(rec, 3) is rec


def test_프롬프트는_max_cities를_반영한다():
    from travel.llm import build_recommend_prompt

    assert "2~3곳" in build_recommend_prompt("2026-09-19")
    assert "2곳" in build_recommend_prompt("2026-09-19", 2)
    assert "2~3곳" not in build_recommend_prompt("2026-09-19", 2)


def test_get_recommendation은_모델이_더_많이_줘도_잘라낸다(monkeypatch):
    """프롬프트로 2곳을 요청해도 모델이 3곳을 줄 수 있다. 방어적으로 자른다."""
    import json as _json

    from travel import llm
    from travel.errors import ErrorCollector

    payload = {
        "recommended_cities": [
            {"city": "제주", "weather": "맑음", "events": [], "reason": "a"},
            {"city": "강릉", "weather": "맑음", "events": [], "reason": "b"},
            {"city": "경주", "weather": "맑음", "events": [], "reason": "c"},
        ]
    }
    monkeypatch.setattr(llm, "call_gemini", lambda *a, **k: _json.dumps(payload))

    result = llm.get_recommendation("key", "2026-09-19", ErrorCollector(), max_cities=2)
    assert [c["city"] for c in result["recommended_cities"]] == ["제주", "강릉"]


# --- 오류 유형 분류 ---


def test_LLMError는_기본으로_PARSE_ERROR다():
    from travel.llm import LLMError

    assert LLMError("boom").error_type == "PARSE_ERROR"


@pytest.mark.parametrize(
    "status,expected",
    [
        (401, "AUTH_ERROR"),
        (403, "AUTH_ERROR"),
        (429, "QUOTA_ERROR"),
        (500, "SERVER_ERROR"),
        (503, "SERVER_ERROR"),
        (400, "HTTP_ERROR"),
    ],
)
def test_call_gemini는_HTTP_상태를_유형으로_분류한다(monkeypatch, status, expected):
    import requests

    from travel import llm

    class FakeResponse:
        status_code = status
        text = "error body"

    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResponse())
    with pytest.raises(llm.LLMError) as exc:
        llm.call_gemini("key", "prompt")
    assert exc.value.error_type == expected


def test_call_gemini_타임아웃은_NETWORK_ERROR다(monkeypatch):
    import requests

    from travel import llm

    def boom(*a, **k):
        raise requests.exceptions.Timeout()

    monkeypatch.setattr(requests, "post", boom)
    with pytest.raises(llm.LLMError) as exc:
        llm.call_gemini("key", "prompt")
    assert exc.value.error_type == "NETWORK_ERROR"


def test_call_gemini_응답구조_오류는_PARSE_ERROR다(monkeypatch):
    import requests

    from travel import llm

    class FakeResponse:
        status_code = 200
        text = "{}"

        def json(self):
            return {"unexpected": True}

    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResponse())
    with pytest.raises(llm.LLMError) as exc:
        llm.call_gemini("key", "prompt")
    assert exc.value.error_type == "PARSE_ERROR"


def test_get_recommendation은_쿼터_오류를_그대로_기록한다(monkeypatch):
    """호출 제한으로 실패한 것을 PARSE_ERROR로 뭉뚱그리지 않는다."""
    from travel import llm
    from travel.errors import ErrorCollector

    def boom(*a, **k):
        raise llm.LLMError("HTTP 429: rate limited", "QUOTA_ERROR")

    monkeypatch.setattr(llm, "call_gemini", boom)
    errors = ErrorCollector()
    with pytest.raises(llm.LLMError) as exc:
        llm.get_recommendation("key", "2026-09-19", errors)

    assert exc.value.error_type == "QUOTA_ERROR"
    recorded = errors.to_list()
    assert len(recorded) == 2  # 최초 시도 + 재시도 1회
    assert {e["type"] for e in recorded} == {"QUOTA_ERROR"}


def test_get_recommendation_파싱_실패는_PARSE_ERROR로_남는다(monkeypatch):
    from travel import llm
    from travel.errors import ErrorCollector

    monkeypatch.setattr(llm, "call_gemini", lambda *a, **k: "JSON이 아닙니다")
    errors = ErrorCollector()
    with pytest.raises(llm.LLMError):
        llm.get_recommendation("key", "2026-09-19", errors)
    assert {e["type"] for e in errors.to_list()} == {"PARSE_ERROR"}
