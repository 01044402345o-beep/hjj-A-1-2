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
