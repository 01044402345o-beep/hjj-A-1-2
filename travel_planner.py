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
        # 과제 명세 본문은 `-date`, 예시는 `--date`로 표기가 엇갈린다. 둘 다 받는다.
        "--date",
        "-date",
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


def dedupe_errors(items):
    """{step, type, message}가 완전히 같은 항목을 제거하고 첫 등장 순서를 보존한다.

    캐시 재사용 시 재생된 오류와 이번 실행에서 새로 쌓인 오류를 합쳐 저장할 때,
    같은 오류가 재실행마다 누적되는 것을 막기 위해 사용한다. step/type/message
    중 하나라도 다른 항목은 서로 다른 오류로 취급해 그대로 남긴다.
    """
    seen = set()
    result = []
    for item in items:
        key = (item.get("step", ""), item.get("type", ""), item.get("message", ""))
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


REMEDIES = {
    "AUTH_ERROR": "  → API 키가 올바른지, 사용 권한이 있는지 확인하세요.",
    "QUOTA_ERROR": "  → 호출 한도를 초과했습니다. 잠시 후 다시 시도하세요.",
    "SERVER_ERROR": "  → 제공자 서버 문제입니다. 잠시 후 다시 시도하세요.",
    "NETWORK_ERROR": "  → 네트워크 연결과 방화벽 설정을 확인하세요.",
    "PARSE_ERROR": "  → 모델이 JSON을 돌려주지 않았습니다. 잠시 후 다시 시도하세요.",
}


def remedy_for(error_type):
    """오류 유형별 대응 안내 문구. 알 수 없는 유형이면 일반 안내를 준다."""
    return REMEDIES.get(error_type, "  → 잠시 후 다시 시도하세요.")


def load_cached(date, refresh, results_dir=RESULTS_DIR):
    """재사용 가능한 원본 JSON이 있으면 돌려준다. 없으면 None."""
    if refresh:
        return None
    payload = load_raw(date, results_dir)
    if not payload:
        return None
    recommendation = payload.get("recommendation")
    if not isinstance(recommendation, dict):
        return None
    if not isinstance(payload.get("restaurants_by_city"), dict):
        return None
    cities = recommendation.get("recommended_cities")
    if not isinstance(cities, list) or not cities:
        return None
    for city in cities:
        if not isinstance(city, dict) or not city.get("city"):
            return None
    return payload


def run(date, refresh, keys, results_dir=RESULTS_DIR, max_cities=None):
    errors = ErrorCollector()

    generated_at = None

    cached = load_cached(date, refresh, results_dir)
    if cached:
        print("[캐시] 저장된 원본 데이터를 재사용합니다. (--refresh 로 무시 가능)")
        recommendation = cached["recommendation"]
        restaurants_by_city = cached["restaurants_by_city"]
        generated_at = cached.get("generated_at") or None
        for item in cached.get("errors", []):
            if not isinstance(item, dict):
                continue
            errors.add(item.get("step", ""), item.get("type", ""), item.get("message", ""))
    else:
        print("[1/3] 1차 추천 생성 중(LLM)...")
        try:
            recommendation = get_recommendation(
                keys["gemini"], date, errors, max_cities
            )
        except LLMError as exc:
            error_type = getattr(exc, "error_type", "PARSE_ERROR")
            print(
                f"[오류] 1차 추천을 생성하지 못했습니다 ({error_type}): {exc}",
                file=sys.stderr,
            )
            print(remedy_for(error_type), file=sys.stderr)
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

        generated_at = datetime.now().isoformat(timespec="seconds")
        save_raw(
            date,
            {
                "date": date,
                "generated_at": generated_at,
                "recommendation": recommendation,
                "restaurants_by_city": restaurants_by_city,
                "errors": dedupe_errors(errors.to_list()),
            },
            results_dir,
        )

    if not generated_at:
        generated_at = datetime.now().isoformat(timespec="seconds")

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
            "generated_at": generated_at,
            "recommendation": recommendation,
            "restaurants_by_city": restaurants_by_city,
            "errors": dedupe_errors(errors.to_list()),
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
