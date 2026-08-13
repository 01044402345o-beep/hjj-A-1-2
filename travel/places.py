"""Kakao Local 키워드 검색. LLM을 알지 못한다.

이 모듈의 함수는 예외를 밖으로 던지지 않는다. 모든 실패는 ErrorCollector에
기록되고 빈 리스트로 반환된다. 지도 API 실패는 리포트 생성을 막지 않아야 한다.
"""

import requests

KAKAO_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"
TIMEOUT = 15


def classify_http_error(status):
    """HTTP 상태 코드를 오류 유형 문자열로 매핑한다."""
    if status in (401, 403):
        return "AUTH_ERROR"
    if status == 429:
        return "QUOTA_ERROR"
    if 500 <= status < 600:
        return "SERVER_ERROR"
    return "HTTP_ERROR"


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_place(item):
    """Kakao 응답 항목을 내부 스키마로 변환한다.

    Kakao는 좌표 x(경도) / y(위도)를 문자열로 반환하므로 float으로 바꾼다.
    """
    return {
        "name": item.get("place_name", ""),
        "address": item.get("road_address_name") or item.get("address_name", ""),
        "category": item.get("category_name", ""),
        "url": item.get("place_url", ""),
        "x": _to_float(item.get("x")),
        "y": _to_float(item.get("y")),
    }


def search_restaurants(api_key, city, errors, size=5):
    """도시 이름으로 맛집을 검색한다. 실패하면 빈 리스트를 돌려준다."""
    query = f"{city} 맛집"
    headers = {"Authorization": f"KakaoAK {api_key}"}
    params = {"query": query, "size": size}

    try:
        response = requests.get(
            KAKAO_URL, headers=headers, params=params, timeout=TIMEOUT
        )
    except requests.exceptions.Timeout:
        errors.add("place_search", "NETWORK_ERROR", f"timeout for query={query}")
        return []
    except requests.exceptions.RequestException as exc:
        errors.add(
            "place_search", "NETWORK_ERROR", f"{type(exc).__name__} for query={query}"
        )
        return []
    except Exception as exc:
        # 이 모듈은 예외를 절대 밖으로 던지지 않는다. Timeout/RequestException이
        # 아닌 예상 밖의 예외(예: 라틴-1로 인코딩할 수 없는 키로 인한
        # UnicodeEncodeError)도 여기서 흡수해 리포트 생성이 계속되게 한다.
        errors.add(
            "place_search", "NETWORK_ERROR", f"{type(exc).__name__} for query={query}"
        )
        return []

    if response.status_code != 200:
        errors.add(
            "place_search",
            classify_http_error(response.status_code),
            f"HTTP {response.status_code} for query={query}",
        )
        return []

    try:
        payload = response.json()
    except ValueError:
        errors.add("place_search", "PARSE_ERROR", f"invalid JSON for query={query}")
        return []

    # Verify payload is a dict
    if not isinstance(payload, dict):
        errors.add("place_search", "PARSE_ERROR", f"invalid JSON for query={query}")
        return []

    # Verify documents is a list
    documents = payload.get("documents", [])
    if not isinstance(documents, list):
        errors.add("place_search", "PARSE_ERROR", f"invalid JSON for query={query}")
        return []

    if not documents:
        errors.add("place_search", "EMPTY_RESULT", f"0 results for query={query}")
        return []

    # Filter out non-dict entries to prevent crashes during normalization
    result = []
    for item in documents:
        if isinstance(item, dict):
            result.append(normalize_place(item))

    return result
