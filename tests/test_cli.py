import argparse
from unittest.mock import patch

import pytest

from travel.report import load_raw, save_raw
from travel_planner import build_parser, dedupe_errors, load_cached, parse_date, run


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


@pytest.mark.parametrize(
    "recommendation",
    [
        {},  # recommended_cities missing entirely
        {"recommended_cities": "제주"},  # not a list
        {"recommended_cities": []},  # empty list
        {"recommended_cities": ["제주"]},  # entry is not a dict
        {"recommended_cities": [{"weather": "맑음"}]},  # entry missing "city"
        {"recommended_cities": [{"city": ""}]},  # entry has empty "city"
    ],
)
def test_load_cached_rejects_malformed_recommendation(tmp_path, recommendation):
    payload = {
        "recommendation": recommendation,
        "restaurants_by_city": {},
        "errors": [],
    }
    save_raw("2026-03-15", payload, tmp_path)
    assert load_cached("2026-03-15", refresh=False, results_dir=tmp_path) is None


def test_cached_errors_replay_skips_non_dict_entries(tmp_path):
    payload = {
        "recommendation": {"recommended_cities": [{"city": "제주"}]},
        "restaurants_by_city": {"제주": []},
        "errors": [
            {"step": "place_search", "type": "AUTH_ERROR", "message": "HTTP 401"},
            "broken entry",
            None,
            42,
        ],
    }
    save_raw("2026-03-15", payload, tmp_path)
    keys = {"gemini": "TEST_KEY", "kakao": "TEST_KEY"}

    with patch("travel_planner.generate_report") as mock_generate, patch(
        "travel_planner.save_report"
    ) as mock_save_report:
        mock_generate.return_value = "# 리포트"
        mock_save_report.return_value = tmp_path / "2026-03-15_travel_plan.md"
        code = run("2026-03-15", refresh=False, keys=keys, results_dir=tmp_path)

    assert code == 0
    passed_errors = mock_generate.call_args.args[4]
    error_list = passed_errors.to_list()
    assert len(error_list) == 1
    assert error_list[0]["step"] == "place_search"
    assert error_list[0]["type"] == "AUTH_ERROR"
    assert error_list[0]["message"] == "HTTP 401"


# --- Finding 1: cached errors must not grow across repeated cache-hit runs ---


def test_dedupe_errors_removes_exact_duplicates_preserving_order():
    items = [
        {"step": "place_search", "type": "AUTH_ERROR", "message": "HTTP 401"},
        {"step": "llm_report", "type": "REPORT_ERROR", "message": "boom"},
        {"step": "place_search", "type": "AUTH_ERROR", "message": "HTTP 401"},
    ]
    result = dedupe_errors(items)
    assert result == [
        {"step": "place_search", "type": "AUTH_ERROR", "message": "HTTP 401"},
        {"step": "llm_report", "type": "REPORT_ERROR", "message": "boom"},
    ]


def test_dedupe_errors_keeps_distinct_entries_sharing_step_or_type():
    items = [
        {"step": "place_search", "type": "AUTH_ERROR", "message": "HTTP 401 for A"},
        {"step": "place_search", "type": "AUTH_ERROR", "message": "HTTP 401 for B"},
    ]
    assert dedupe_errors(items) == items


def _fake_generate_report_factory(message="일시적 오류"):
    """generate_report를 흉내내며, 호출될 때마다 같은 REPORT_ERROR를 기록한다
    (실제 LLM 리포트 생성 단계에서 매번 같은 이유로 실패하는 상황을 흉내낸다)."""

    def _fake(api_key, date, recommendation, restaurants_by_city, errors):
        errors.add("llm_report", "REPORT_ERROR", message)
        return "# 리포트"

    return _fake


def test_cache_hit_reruns_do_not_grow_saved_error_list(tmp_path):
    payload = {
        "date": "2026-03-15",
        "generated_at": "2026-03-15T09:00:00",
        "recommendation": {"recommended_cities": [{"city": "제주"}]},
        "restaurants_by_city": {"제주": []},
        "errors": [
            {
                "step": "place_search",
                "type": "EMPTY_RESULT",
                "message": "0 results for query=제주 맛집",
            }
        ],
    }
    save_raw("2026-03-15", payload, tmp_path)
    keys = {"gemini": "TEST_KEY", "kakao": "TEST_KEY"}

    with patch(
        "travel_planner.generate_report", side_effect=_fake_generate_report_factory()
    ), patch("travel_planner.save_report") as mock_save_report:
        mock_save_report.return_value = tmp_path / "2026-03-15_travel_plan.md"
        code = run("2026-03-15", refresh=False, keys=keys, results_dir=tmp_path)
    assert code == 0

    saved_after_run1 = load_raw("2026-03-15", tmp_path)
    errors_after_run1 = saved_after_run1["errors"]
    # 원래 있던 오류 1건은 그대로 남아 있어야 한다 (dedup이 서로 다른 오류를 지우면 안 됨)
    assert {"step": "place_search", "type": "EMPTY_RESULT", "message": "0 results for query=제주 맛집"} in errors_after_run1
    # 그리고 이번 실행에서 새로 생긴 오류 1건이 더해져 총 2건이어야 한다
    assert len(errors_after_run1) == 2

    with patch(
        "travel_planner.generate_report", side_effect=_fake_generate_report_factory()
    ), patch("travel_planner.save_report") as mock_save_report:
        mock_save_report.return_value = tmp_path / "2026-03-15_travel_plan.md"
        code = run("2026-03-15", refresh=False, keys=keys, results_dir=tmp_path)
    assert code == 0

    saved_after_run2 = load_raw("2026-03-15", tmp_path)
    errors_after_run2 = saved_after_run2["errors"]

    # 재실행해도 오류 목록이 늘어나지 않아야 한다 (핵심 회귀 방지 지점)
    assert len(errors_after_run2) == len(errors_after_run1) == 2

    # 중복 항목이 없어야 한다
    seen = set()
    for item in errors_after_run2:
        key = (item["step"], item["type"], item["message"])
        assert key not in seen
        seen.add(key)


def test_cache_hit_rerun_preserves_original_generated_at(tmp_path):
    payload = {
        "date": "2026-03-15",
        "generated_at": "2020-01-01T00:00:00",
        "recommendation": {"recommended_cities": [{"city": "제주"}]},
        "restaurants_by_city": {"제주": []},
        "errors": [],
    }
    save_raw("2026-03-15", payload, tmp_path)
    keys = {"gemini": "TEST_KEY", "kakao": "TEST_KEY"}

    with patch("travel_planner.generate_report") as mock_generate, patch(
        "travel_planner.save_report"
    ) as mock_save_report:
        mock_generate.return_value = "# 리포트"
        mock_save_report.return_value = tmp_path / "2026-03-15_travel_plan.md"
        code = run("2026-03-15", refresh=False, keys=keys, results_dir=tmp_path)
    assert code == 0

    saved = load_raw("2026-03-15", tmp_path)
    assert saved["generated_at"] == "2020-01-01T00:00:00"


def test_parser_accepts_single_dash_date_alias():
    """과제 명세 본문은 -date 로 표기되어 있어 별칭도 받아들인다."""
    parser = build_parser()
    args = parser.parse_args(["-date", "2026-03-15"])
    assert args.date == "2026-03-15"


# --- 오류 유형별 대응 안내 ---


def test_remedy_for는_유형별로_다른_안내를_준다():
    from travel_planner import remedy_for

    assert "키" in remedy_for("AUTH_ERROR")
    assert "한도" in remedy_for("QUOTA_ERROR")
    assert "네트워크" in remedy_for("NETWORK_ERROR")


def test_remedy_for는_모르는_유형에도_안내를_준다():
    from travel_planner import remedy_for

    assert remedy_for("WHAT_IS_THIS")


def test_run은_LLM_실패시_유형과_대응을_stderr로_남긴다(tmp_path, monkeypatch, capsys):
    """웹 UI가 이 출력을 캡처해 화면에 보여준다."""
    import travel_planner
    from travel.llm import LLMError

    def boom(*args, **kwargs):
        raise LLMError("HTTP 429: rate limited", "QUOTA_ERROR")

    monkeypatch.setattr(travel_planner, "get_recommendation", boom)
    code = travel_planner.run(
        "2026-09-19", True, {"gemini": "k", "kakao": "k"}, tmp_path
    )
    captured = capsys.readouterr()

    assert code == 1
    assert "QUOTA_ERROR" in captured.err
    assert "잠시 후 다시 시도" in captured.err
