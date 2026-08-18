"""API 키 없이 화면을 확인하기 위한 가짜 응답.

`python web.py --mock` 또는 CLI 데모에서만 쓴다. requests의 두 진입점
(Gemini POST / Kakao GET)만 바꿔 끼우므로 파이프라인 코드는 그대로 실행된다.
강릉은 HTTP 429, 경주는 검색 0건으로 만들어 일부 실패 상황을 재현한다.
"""

import json

import travel.llm as llm
import travel.places as places

RECOMMENDATION = {
    "recommended_cities": [
        {
            "city": "제주",
            "weather": "낮 25도 안팎으로 선선하며 맑은 날이 많습니다.",
            "events": ["제주올레걷기축제", "탐라문화제"],
            "reason": "성수기가 지나 붐빔이 줄고 숙소 가격도 내려갑니다. 오름 트래킹과 해안 드라이브에 좋은 시기입니다.",
        },
        {
            "city": "강릉",
            "weather": "낮 24도 내외로 맑고 건조하며 바다 수온이 아직 따뜻합니다.",
            "events": ["강릉커피축제(일정 변동 가능)"],
            "reason": "KTX로 서울에서 2시간이면 닿습니다. 안목해변 카페거리와 경포호 산책로가 좋습니다.",
        },
        {
            "city": "경주",
            "weather": "일교차가 크지만 한낮은 23~26도로 걷기 좋습니다.",
            "events": ["신라문화제"],
            "reason": "첨성대 일대와 황리단길을 도보로 둘러보기 좋고 유적 답사를 함께 할 수 있습니다.",
        },
    ]
}

KAKAO_DOCUMENTS = [
    {
        "place_name": "흑돼지거리 O식당",
        "road_address_name": "제주특별자치도 제주시 관덕로",
        "category_name": "음식점 > 한식 > 육류,고기",
        "place_url": "http://place.map.kakao.com/000000001",
        "x": "126.5219",
        "y": "33.5115",
    },
    {
        "place_name": "동문시장 회국수집",
        "road_address_name": "제주특별자치도 제주시 관덕로14길",
        "category_name": "음식점 > 한식 > 국수",
        "place_url": "http://place.map.kakao.com/000000002",
        "x": "126.5271",
        "y": "33.5110",
    },
    {
        "place_name": "애월 해안 브런치",
        "road_address_name": "제주특별자치도 제주시 애월읍 애월해안로",
        "category_name": "음식점 > 양식",
        "place_url": "http://place.map.kakao.com/000000003",
        "x": "126.3097",
        "y": "33.4636",
    },
]


class FakeResponse:
    def __init__(self, status_code, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text or (
            json.dumps(payload, ensure_ascii=False) if payload is not None else ""
        )

    def json(self):
        if self._payload is None:
            raise ValueError("본문이 JSON이 아닙니다")
        return self._payload


def _gemini_response(text):
    return FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": text}]}}]})


def _report_markdown(date, data):
    """리포트 단계 응답. 모델이 쓸 법한 마크다운을 데이터로부터 조립한다."""
    lines = [
        f"# {date} 국내 여행 추천 리포트",
        "",
        "> 모의(mock) 모드로 생성된 리포트입니다. 실제 API 응답이 아닙니다.",
        "",
        "## 추천 지역",
        "",
        ", ".join(c["city"] for c in data["recommendation"]["recommended_cities"]),
        "",
        "## 지역별 상세",
        "",
    ]
    for city in data["recommendation"]["recommended_cities"]:
        name = city["city"]
        lines += [
            f"### {name}",
            "",
            "**추천 이유**",
            "",
            city["reason"],
            "",
            "**날씨 요약**",
            "",
            city["weather"],
            "",
            "**행사/축제**",
            "",
        ]
        lines += [f"- {e}" for e in city["events"]] or ["- 정보 없음"]
        lines += ["", "**맛집 추천**", ""]
        found = data["restaurants_by_city"].get(name) or []
        if found:
            lines += ["| 이름 | 주소 | 카테고리 | 링크 |", "| --- | --- | --- | --- |"]
            for item in found:
                lines.append(
                    f"| {item['name']} | {item['address']} | {item['category']} "
                    f"| [바로가기]({item['url']}) |"
                )
        else:
            lines.append("데이터 없음 (장소 검색 결과 0건)")
        lines += [
            "",
            "**1일 일정 제안**",
            "",
            f"- 오전: {name} 주요 명소 도보 산책",
            "- 오후: 점심 식사 후 인근 관광지 이동",
            "- 저녁: 지역 대표 음식으로 저녁 식사",
            "",
        ]

    lines += ["## 오류 요약(errors)", ""]
    errors = data.get("errors") or []
    lines += [f"- `{e['step']}` / `{e['type']}`: {e['message']}" for e in errors] or [
        "- 없음"
    ]
    lines.append("")
    return "\n".join(lines)


def fake_post(url, headers=None, json=None, timeout=None):
    """Gemini POST 대역. 프롬프트를 보고 1차 추천인지 최종 리포트인지 가른다."""
    import json as _json

    prompt = json["contents"][0]["parts"][0]["text"]
    if "여행 리포트를 마크다운으로" in prompt:
        start, end = prompt.find("{"), prompt.rfind("}")
        data = _json.loads(prompt[start : end + 1])
        return _gemini_response(_report_markdown(data["date"], data))
    # 모델이 코드펜스를 붙이는 상황까지 재현한다
    return _gemini_response(
        "```json\n" + _json.dumps(RECOMMENDATION, ensure_ascii=False) + "\n```"
    )


def fake_get(url, headers=None, params=None, timeout=None):
    """Kakao GET 대역. 지역별로 성공 / 429 / 0건을 나눠 돌려준다."""
    query = params.get("query", "")
    if query.startswith("강릉"):
        return FakeResponse(429, text='{"errorType":"RequestThrottled"}')
    if query.startswith("경주"):
        return FakeResponse(200, {"documents": []})
    return FakeResponse(200, {"documents": KAKAO_DOCUMENTS})


def install():
    """두 모듈이 들고 있는 requests 진입점을 가짜로 바꾼다."""
    llm.requests.post = fake_post
    places.requests.get = fake_get


KEYS = {"gemini": "MOCK", "kakao": "MOCK"}
