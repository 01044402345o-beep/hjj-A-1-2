import json
from unittest.mock import patch

from travel.errors import ErrorCollector
from travel.llm import LLMError
from travel.report import (
    build_fallback_report,
    build_report_prompt,
    generate_report,
    load_raw,
    raw_path,
    report_path,
    save_raw,
    save_report,
    strip_outer_fence,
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


def test_fallback_report_handles_city_missing_optional_fields():
    recommendation = {"recommended_cities": [{"city": "제주"}]}
    md = build_fallback_report("2026-03-15", recommendation, {}, [])
    assert "제주" in md
    assert "정보 없음" in md


def test_fallback_report_handles_city_absent_from_restaurants_by_city():
    recommendation = {
        "recommended_cities": [{"city": "제주"}, {"city": "강릉"}]
    }
    md = build_fallback_report(
        "2026-03-15", recommendation, {"제주": []}, []
    )
    assert "강릉" in md
    assert "데이터 없음 (장소 검색 결과 0건)" in md


def test_fallback_report_handles_restaurant_with_none_fields():
    recommendation = {"recommended_cities": [{"city": "제주"}]}
    restaurants = {
        "제주": [
            {"name": "이름만 있음", "address": None, "category": None, "url": None}
        ]
    }
    md = build_fallback_report("2026-03-15", recommendation, restaurants, [])
    assert "이름만 있음" in md


def test_fallback_report_skips_non_dict_restaurant_item():
    recommendation = {"recommended_cities": [{"city": "제주"}]}
    restaurants = {"제주": ["broken", None, 42]}
    md = build_fallback_report("2026-03-15", recommendation, restaurants, [])
    assert "제주" in md


def test_report_prompt_includes_data_and_no_invention_rule():
    prompt = build_report_prompt("2026-03-15", RECOMMENDATION, RESTAURANTS, [])
    assert "2026-03-15" in prompt
    assert "흑돼지 맛집" in prompt
    assert "지어내지" in prompt


def test_save_report_writes_to_correct_path(tmp_path):
    markdown = "# 테스트 리포트\n\n## 섹션\n\n이것은 테스트입니다."
    path = save_report("2026-03-15", markdown, tmp_path)
    assert path.name == "2026-03-15_travel_plan.md"
    assert path.exists()
    assert path.read_text(encoding="utf-8") == markdown


def test_save_report_creates_parent_directories(tmp_path):
    target = tmp_path / "nested" / "results"
    markdown = "# 테스트"
    path = save_report("2026-03-15", markdown, target)
    assert path.parent == target
    assert path.exists()


def test_save_report_preserves_korean_text(tmp_path):
    markdown = "# 제주 여행 리포트\n\n## 추천 지역\n\n강릉과 제주는 좋습니다."
    path = save_report("2026-03-15", markdown, tmp_path)
    content = path.read_text(encoding="utf-8")
    assert "제주" in content
    assert "강릉" in content
    assert "좋습니다" in content


@patch("travel.report.call_gemini")
def test_generate_report_success_returns_markdown_and_empty_errors(mock_call, tmp_path):
    mock_call.return_value = "# 리포트\n\n좋습니다."
    errors = ErrorCollector()
    result = generate_report(
        "TEST_KEY", "2026-03-15", RECOMMENDATION, RESTAURANTS, errors
    )
    assert result == "# 리포트\n\n좋습니다."
    assert errors.is_empty()


@patch("travel.report.call_gemini")
def test_generate_report_empty_response_returns_fallback_with_error(mock_call):
    mock_call.return_value = "   "
    errors = ErrorCollector()
    result = generate_report(
        "TEST_KEY", "2026-03-15", RECOMMENDATION, RESTAURANTS, errors
    )
    assert "템플릿을 통해 자동 생성" in result
    error_list = errors.to_list()
    assert len(error_list) == 1
    assert error_list[0]["step"] == "llm_report"
    assert error_list[0]["type"] == "REPORT_ERROR"
    assert error_list[0]["message"] == "빈 응답"


@patch("travel.report.call_gemini")
def test_generate_report_llm_error_returns_fallback(mock_call):
    mock_call.side_effect = LLMError("HTTP 500: Server Error")
    errors = ErrorCollector()
    result = generate_report(
        "TEST_KEY", "2026-03-15", RECOMMENDATION, RESTAURANTS, errors
    )
    assert "템플릿을 통해 자동 생성" in result
    error_list = errors.to_list()
    assert len(error_list) == 1
    assert error_list[0]["step"] == "llm_report"
    assert error_list[0]["type"] == "REPORT_ERROR"
    assert "HTTP 500" in error_list[0]["message"]


@patch("travel.report.call_gemini")
def test_generate_report_runtime_error_returns_fallback(mock_call):
    mock_call.side_effect = RuntimeError("boom")
    errors = ErrorCollector()
    result = generate_report(
        "TEST_KEY", "2026-03-15", RECOMMENDATION, RESTAURANTS, errors
    )
    assert "템플릿을 통해 자동 생성" in result
    error_list = errors.to_list()
    assert len(error_list) == 1
    assert error_list[0]["step"] == "llm_report"
    assert error_list[0]["type"] == "REPORT_ERROR"
    assert "boom" in error_list[0]["message"]


@patch("travel.report.call_gemini")
def test_generate_report_non_string_return_treated_as_empty(mock_call):
    mock_call.return_value = 12345
    errors = ErrorCollector()
    result = generate_report(
        "TEST_KEY", "2026-03-15", RECOMMENDATION, RESTAURANTS, errors
    )
    assert "템플릿을 통해 자동 생성" in result
    error_list = errors.to_list()
    assert len(error_list) == 1
    assert error_list[0]["message"] == "빈 응답"


# --- strip_outer_fence ----------------------------------------------------


def test_strip_outer_fence_removes_markdown_fence():
    text = "```markdown\n# 제목\n\n본문입니다.\n```"
    assert strip_outer_fence(text) == "# 제목\n\n본문입니다."


def test_strip_outer_fence_removes_bare_fence():
    text = "```\n# 제목\n\n본문입니다.\n```"
    assert strip_outer_fence(text) == "# 제목\n\n본문입니다."


def test_strip_outer_fence_removes_md_fence():
    text = "```md\n# 제목\n\n본문입니다.\n```"
    assert strip_outer_fence(text) == "# 제목\n\n본문입니다."


def test_strip_outer_fence_leaves_unwrapped_text_unchanged():
    text = "# 제목\n\n본문입니다."
    assert strip_outer_fence(text) == text


def test_strip_outer_fence_preserves_inner_code_block():
    text = (
        "# 제목\n\n예시:\n\n```python\nprint('hello')\n```\n\n이후 설명."
    )
    assert strip_outer_fence(text) == text


@patch("travel.report.call_gemini")
def test_generate_report_strips_outer_code_fence(mock_call):
    mock_call.return_value = "```markdown\n# 리포트\n\n좋습니다.\n```"
    errors = ErrorCollector()
    result = generate_report(
        "TEST_KEY", "2026-03-15", RECOMMENDATION, RESTAURANTS, errors
    )
    assert result == "# 리포트\n\n좋습니다."
    assert not result.startswith("```")
    assert not result.endswith("```")


@patch("travel.report.call_gemini")
def test_fallback_includes_llm_error_in_summary(mock_call):
    mock_call.side_effect = LLMError("Test failure")
    errors = ErrorCollector()
    result = generate_report(
        "TEST_KEY", "2026-03-15", RECOMMENDATION, RESTAURANTS, errors
    )
    section = result.split("## 오류 요약")[1]
    assert "llm_report" in section
    assert "REPORT_ERROR" in section
    assert "Test failure" in section
