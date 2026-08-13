import argparse
from unittest.mock import patch

import pytest

from travel.report import save_raw
from travel_planner import build_parser, load_cached, parse_date, run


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
