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
