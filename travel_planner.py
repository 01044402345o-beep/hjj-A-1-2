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
    print("API 키 확인 완료 (gemini, kakao)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
