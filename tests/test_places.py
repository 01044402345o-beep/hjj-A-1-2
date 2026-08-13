from unittest.mock import Mock, patch
import requests

from travel.places import classify_http_error, normalize_place, search_restaurants
from travel.errors import ErrorCollector

KAKAO_ITEM = {
    "place_name": "흑돼지 맛집",
    "address_name": "제주특별자치도 제주시 이도이동 1234",
    "road_address_name": "제주특별자치도 제주시 중앙로 100",
    "category_name": "음식점 > 한식 > 육류,고기",
    "place_url": "http://place.map.kakao.com/12345",
    "x": "126.5311884",
    "y": "33.4996213",
}


def test_classify_auth_errors():
    assert classify_http_error(401) == "AUTH_ERROR"
    assert classify_http_error(403) == "AUTH_ERROR"


def test_classify_quota_error():
    assert classify_http_error(429) == "QUOTA_ERROR"


def test_classify_server_error():
    assert classify_http_error(500) == "SERVER_ERROR"
    assert classify_http_error(503) == "SERVER_ERROR"


def test_classify_other_error():
    assert classify_http_error(400) == "HTTP_ERROR"


def test_normalize_maps_all_fields():
    result = normalize_place(KAKAO_ITEM)
    assert result["name"] == "흑돼지 맛집"
    assert result["category"] == "음식점 > 한식 > 육류,고기"
    assert result["url"] == "http://place.map.kakao.com/12345"


def test_normalize_prefers_road_address():
    assert normalize_place(KAKAO_ITEM)["address"] == "제주특별자치도 제주시 중앙로 100"


def test_normalize_falls_back_to_lot_address():
    item = dict(KAKAO_ITEM, road_address_name="")
    assert normalize_place(item)["address"] == "제주특별자치도 제주시 이도이동 1234"


def test_normalize_converts_coordinates_to_float():
    result = normalize_place(KAKAO_ITEM)
    assert result["x"] == 126.5311884
    assert result["y"] == 33.4996213


def test_normalize_handles_bad_coordinates():
    item = dict(KAKAO_ITEM, x="", y="없음")
    result = normalize_place(item)
    assert result["x"] is None
    assert result["y"] is None


def test_normalize_handles_missing_optional_fields():
    result = normalize_place({"place_name": "이름만 있는 가게"})
    assert result["name"] == "이름만 있는 가게"
    assert result["address"] == ""
    assert result["category"] == ""
    assert result["url"] == ""


# Tests for search_restaurants with mocking
@patch("travel.places.requests.get")
def test_search_restaurants_success_returns_normalized_list(mock_get):
    """200 with documents → normalized list returned, no errors recorded"""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"documents": [KAKAO_ITEM]}
    mock_get.return_value = mock_response

    errors = ErrorCollector()
    result = search_restaurants("TEST_KEY", "제주", errors)

    assert len(result) == 1
    assert result[0]["name"] == "흑돼지 맛집"
    assert errors.is_empty()
    mock_get.assert_called_once()
    call_args = mock_get.call_args
    assert call_args.kwargs["timeout"] == 15
    assert call_args.kwargs["headers"]["Authorization"] == "KakaoAK TEST_KEY"


@patch("travel.places.requests.get")
def test_search_restaurants_empty_documents(mock_get):
    """200 with empty documents → returns [], records EMPTY_RESULT, exactly one request"""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"documents": []}
    mock_get.return_value = mock_response

    errors = ErrorCollector()
    result = search_restaurants("TEST_KEY", "제주", errors)

    assert result == []
    assert not errors.is_empty()
    error_list = errors.to_list()
    assert len(error_list) == 1
    assert error_list[0]["type"] == "EMPTY_RESULT"
    assert mock_get.call_count == 1


@patch("travel.places.requests.get")
def test_search_restaurants_auth_error(mock_get):
    """401 → returns [], records AUTH_ERROR"""
    mock_response = Mock()
    mock_response.status_code = 401
    mock_get.return_value = mock_response

    errors = ErrorCollector()
    result = search_restaurants("WRONG_KEY", "제주", errors)

    assert result == []
    error_list = errors.to_list()
    assert len(error_list) == 1
    assert error_list[0]["type"] == "AUTH_ERROR"
    assert "401" in error_list[0]["message"]


@patch("travel.places.requests.get")
def test_search_restaurants_quota_error(mock_get):
    """429 → returns [], records QUOTA_ERROR"""
    mock_response = Mock()
    mock_response.status_code = 429
    mock_get.return_value = mock_response

    errors = ErrorCollector()
    result = search_restaurants("TEST_KEY", "제주", errors)

    assert result == []
    error_list = errors.to_list()
    assert len(error_list) == 1
    assert error_list[0]["type"] == "QUOTA_ERROR"


@patch("travel.places.requests.get")
def test_search_restaurants_timeout(mock_get):
    """Timeout exception → returns [], records NETWORK_ERROR"""
    mock_get.side_effect = requests.exceptions.Timeout()

    errors = ErrorCollector()
    result = search_restaurants("TEST_KEY", "제주", errors)

    assert result == []
    error_list = errors.to_list()
    assert len(error_list) == 1
    assert error_list[0]["type"] == "NETWORK_ERROR"
    assert "timeout" in error_list[0]["message"]


@patch("travel.places.requests.get")
def test_search_restaurants_json_parse_error(mock_get):
    """200 with invalid JSON → returns [], records PARSE_ERROR"""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.side_effect = ValueError("Invalid JSON")
    mock_get.return_value = mock_response

    errors = ErrorCollector()
    result = search_restaurants("TEST_KEY", "제주", errors)

    assert result == []
    error_list = errors.to_list()
    assert len(error_list) == 1
    assert error_list[0]["type"] == "PARSE_ERROR"


@patch("travel.places.requests.get")
def test_search_restaurants_non_dict_response(mock_get):
    """200 with non-dict body (e.g. array) → returns [], records PARSE_ERROR, does not raise"""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = [1, 2, 3]  # Array instead of dict
    mock_get.return_value = mock_response

    errors = ErrorCollector()
    result = search_restaurants("TEST_KEY", "제주", errors)

    assert result == []
    error_list = errors.to_list()
    assert len(error_list) == 1
    assert error_list[0]["type"] == "PARSE_ERROR"


@patch("travel.places.requests.get")
def test_search_restaurants_non_list_documents(mock_get):
    """documents field is not a list → returns [], records PARSE_ERROR"""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"documents": "not a list"}
    mock_get.return_value = mock_response

    errors = ErrorCollector()
    result = search_restaurants("TEST_KEY", "제주", errors)

    assert result == []
    error_list = errors.to_list()
    assert len(error_list) == 1
    assert error_list[0]["type"] == "PARSE_ERROR"


@patch("travel.places.requests.get")
def test_search_restaurants_non_dict_document_entry(mock_get):
    """documents list contains non-dict entry → does not raise, skips bad entry"""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "documents": [
            KAKAO_ITEM,
            "not a dict",  # Bad entry
            {"place_name": "another place", "road_address_name": "another address"},
        ]
    }
    mock_get.return_value = mock_response

    errors = ErrorCollector()
    result = search_restaurants("TEST_KEY", "제주", errors)

    # Should return 2 valid items, skipping the string
    assert len(result) == 2
    assert result[0]["name"] == "흑돼지 맛집"
    assert result[1]["name"] == "another place"
    assert errors.is_empty()


@patch("travel.places.requests.get")
def test_search_restaurants_unicode_encode_error_degrades_gracefully(mock_get):
    """A non-latin-1 key can make requests.get raise UnicodeEncodeError while
    encoding headers. This module promises to never propagate an exception,
    so it must degrade to [] plus a recorded NETWORK_ERROR instead of crashing
    the run."""
    mock_get.side_effect = UnicodeEncodeError(
        "latin-1", "가나다", 0, 1, "ordinal not in range(256)"
    )

    errors = ErrorCollector()
    result = search_restaurants("BAD가KEY", "제주", errors)

    assert result == []
    error_list = errors.to_list()
    assert len(error_list) == 1
    assert error_list[0]["type"] == "NETWORK_ERROR"
    assert "UnicodeEncodeError" in error_list[0]["message"]
    assert "제주" in error_list[0]["message"]


@patch("travel.places.requests.get")
def test_search_restaurants_verifies_timeout_and_auth_header(mock_get):
    """Assert timeout=15 and Authorization header with KakaoAK"""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"documents": []}
    mock_get.return_value = mock_response

    errors = ErrorCollector()
    search_restaurants("MY_TEST_KEY_12345", "부산", errors, size=10)

    call_args = mock_get.call_args
    assert call_args.kwargs["timeout"] == 15
    assert call_args.kwargs["headers"]["Authorization"].startswith("KakaoAK ")
    assert call_args.kwargs["headers"]["Authorization"] == "KakaoAK MY_TEST_KEY_12345"
    # Verify query and size params
    assert call_args.kwargs["params"]["query"] == "부산 맛집"
    assert call_args.kwargs["params"]["size"] == 10
