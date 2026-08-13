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
