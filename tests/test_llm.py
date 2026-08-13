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
