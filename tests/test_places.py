from travel.places import classify_http_error, normalize_place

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
