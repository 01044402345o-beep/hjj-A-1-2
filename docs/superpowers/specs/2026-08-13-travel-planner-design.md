# 국내 여행 추천 CLI 프로그램 — 설계 문서

작성일: 2026-08-13

## 1. 개요

사용자가 여행 날짜를 입력하면 LLM이 해당 시기에 여행하기 좋은 국내 지역 2~3곳을 추천하고,
지도 API로 각 지역의 맛집을 검색한 뒤, 최종 여행 리포트를 마크다운으로 생성하는 CLI 프로그램.

단일 API 호출이 아니라 LLM 출력을 구조화(JSON)하여 다음 API의 입력으로 연결하는 것이 핵심이다.

## 2. API 선택

| 용도 | 제공자 | 인증 방식 | HTTP |
|---|---|---|---|
| LLM | Google Gemini (`gemini-2.5-flash`) | 헤더 `x-goog-api-key` | POST + JSON 바디 |
| 장소 검색 | Kakao Local 키워드 검색 | 헤더 `Authorization: KakaoAK {키}` | GET + 쿼리스트링 |

SDK를 쓰지 않고 `requests`로 직접 호출한다. REST 요청/응답 구조를 직접 다루는 것이
과제 목표(GET/POST 차이 설명)에 직결되며, 한 프로그램 안에서 GET과 POST가 대비된다.

의존성은 `requests`, `python-dotenv` 두 개뿐이다.

## 3. CLI 인터페이스

```
python travel_planner.py --date "2026-03-15" [--refresh]
```

- `--date` (필수): `YYYY-MM-DD` 형식. `datetime.strptime`으로 검증하며,
  형식이 틀리면 usage를 출력하고 종료 코드 2로 종료한다.
- `--refresh` (선택): 캐시를 무시하고 API를 새로 호출한다.

진행 로그는 `[1/3]`, `[2/3]`, `[3/3]` 형태로 표준 출력에 표시하고,
마지막에 결과 파일 경로를 안내한다.

## 4. 데이터 흐름

```
--date "2026-03-15"
   │
   ├─ 캐시 확인: results/2026-03-15_raw.json 존재 && --refresh 아님 ──yes──┐
   │                                                                      │
   ├─[1/3] Gemini → 1차 추천 JSON                                          │
   ├─[2/3] Kakao Local → 도시별 맛집 5곳 (도시 수만큼 루프)                  │
   │                                                                      │
   └─ raw.json 저장 ─────────────────────────────────────────────────────┤
                                                                          │
      [3/3] Gemini → 최종 마크다운 리포트 ←────────────────────────────────┘
      results/2026-03-15_travel_plan.md 저장
```

캐시는 원본 JSON 단계까지만 적용한다. 리포트는 캐시 적중 시에도 항상 새로 생성한다.
그래야 프롬프트를 수정하며 API 비용 없이 리포트 품질만 반복 개선할 수 있다.

## 5. 데이터 스키마

### 5.1 1차 추천 JSON (LLM 출력)

```json
{
  "recommended_city": "제주",
  "recommended_cities": [
    {
      "city": "제주",
      "weather": "3월 중순 평균 15°C 내외, 바람이 있으나 비교적 온화함",
      "events": ["유채꽃 축제", "봄 시즌 지역 행사"],
      "reason": "봄꽃을 즐기기 좋은 시기입니다. ..."
    },
    {
      "city": "강릉",
      "weather": "...",
      "events": ["..."],
      "reason": "..."
    }
  ],
  "weather": "3월 중순 평균 15°C 내외, 바람이 있으나 비교적 온화함",
  "events": ["유채꽃 축제", "봄 시즌 지역 행사"],
  "reason": "봄꽃을 즐기기 좋은 시기입니다. ..."
}
```

최상위의 `recommended_city`, `weather`, `events`, `reason`은 필수 스키마 요구사항을
만족시키기 위한 필드이며, `recommended_cities[0]`의 값을 그대로 복사해 채운다.
LLM이 이 중복 필드를 빠뜨릴 경우 프로그램이 `recommended_cities[0]`에서 파생하여 보충한다.

**검증 규칙**: `recommended_cities`가 비어 있거나 배열이 아니면 파싱 실패로 간주하고 재시도한다.
도시 수는 2~3개를 요청하되, 1개만 오더라도 정상 처리한다.

### 5.2 맛집 아이템

Kakao Local 응답 필드를 다음과 같이 정규화한다.

| 내부 필드 | Kakao 응답 필드 | 타입 |
|---|---|---|
| `name` | `place_name` | string |
| `address` | `road_address_name` (없으면 `address_name`) | string |
| `category` | `category_name` | string |
| `url` | `place_url` | string |
| `x` | `x` (경도) | number |
| `y` | `y` (위도) | number |

Kakao는 `x`/`y`를 문자열로 반환하므로 `float`로 변환한다.
변환 실패 시 `None`을 넣고 진행한다.

### 5.3 원본 데이터 JSON (`results/{date}_raw.json`)

```json
{
  "date": "2026-03-15",
  "generated_at": "2026-03-15T10:30:00",
  "recommendation": { /* 5.1의 1차 추천 JSON 전체 */ },
  "restaurants_by_city": {
    "제주": [ /* 5.2의 맛집 아이템 배열, 0건 가능 */ ],
    "강릉": []
  },
  "errors": [
    {"step": "place_search", "type": "EMPTY_RESULT", "message": "0 results for query=강릉 맛집"}
  ]
}
```

## 6. 에러 처리 정책

오류는 `ErrorCollector`가 `{step, type, message}` 형태로 수집하며,
`step`은 `config` / `llm_recommend` / `place_search` / `llm_report` 중 하나다.

| 상황 | 유형 | 처리 |
|---|---|---|
| API 키 미설정 | `MISSING_KEY` | 즉시 종료(코드 1) + 설정 방법 출력. API 호출 이전에 검사 |
| 날짜 형식 오류 | — | usage 출력 후 종료(코드 2) |
| LLM JSON 파싱 실패 | `PARSE_ERROR` | "필수 키만 JSON으로" 프롬프트로 **1회만** 재시도. 재실패 시 종료(코드 1) |
| 지도 API 401/403 | `AUTH_ERROR` | 기록 후 해당 도시 맛집 0건으로 계속 진행 |
| 지도 API 429 | `QUOTA_ERROR` | 기록 후 계속 진행 |
| 지도 API 5xx | `SERVER_ERROR` | 기록 후 계속 진행 |
| 타임아웃/연결 실패 | `NETWORK_ERROR` | 기록 후 계속 진행 |
| 검색 결과 0건 | `EMPTY_RESULT` | 기록 후 계속 진행. 키워드를 바꿔 재검색하지 않는다 |
| 최종 리포트 LLM 실패 | `REPORT_ERROR` | 템플릿 기반 리포트로 폴백하여 저장 |

지도 API 오류는 **도시 단위로 격리**한다. 제주 검색이 실패해도 강릉 검색은 계속 시도한다.

리포트 LLM 실패 시 폴백은 요구사항에 없는 추가 사항이지만 포함한다.
여기서 종료하면 앞 단계의 모든 API 호출이 낭비되기 때문이다.

### JSON 파싱 전략

프롬프트로 JSON만 출력하도록 유도하고, 응답에서 ` ```json ` 코드펜스를 제거한 뒤
`json.loads`를 시도한다.

Gemini의 `responseMimeType: "application/json"` 옵션은 **의도적으로 사용하지 않는다**.
이를 쓰면 파싱 실패 재시도 로직이 실행되지 않는 죽은 코드가 되며,
외부 API 오류 대응은 이 과제의 학습 목표 중 하나다. 이 선택은 README에 명시한다.

### 타임아웃과 재시도

- 모든 HTTP 요청에 `timeout=15`를 설정한다.
- 네트워크 오류에 대한 자동 재시도는 하지 않는다. LLM JSON 파싱 실패 1회만이 유일한 재시도다.

## 7. 최종 리포트 구조

```markdown
# 2026-03-15 국내 여행 추천 리포트

## 추천 지역
## 지역별 상세
### 제주
- 추천 이유 / 날씨 요약 / 행사·축제 / 맛집 추천 / 1일 일정 제안(오전·오후·저녁)
### 강릉
- (동일 구조)
## 오류 요약(errors)
```

맛집이 0건인 지역은 맛집 섹션에 `데이터 없음 (장소 검색 결과 0건)`으로 표기한다.
`errors`가 빈 리스트면 오류 요약 섹션에 `없음`으로 표기한다.

리포트 생성 프롬프트에는 1차 추천 JSON과 맛집 목록을 JSON 문자열로 넣고,
위 구조를 그대로 따르도록 지시한다. LLM은 없는 맛집을 지어내지 말라고 명시적으로 지시한다.

## 8. 파일 구조

```
travel_planner.py     CLI 파싱, 날짜 검증, 키 확인, 3단계 오케스트레이션
travel/
  __init__.py
  config.py           .env 로드, 키 조회, 미설정 시 안내 메시지 출력
  llm.py              Gemini 호출, JSON 추출, 1회 재시도, 리포트 생성
  places.py           Kakao Local 검색, HTTP 상태코드 → 오류 유형 매핑, 응답 정규화
  report.py           프롬프트 조립, 폴백 템플릿, 파일 저장
  errors.py           ErrorCollector
results/              산출물 (gitignore)
docs/superpowers/specs/
.env.example          키 이름만, 값 없음
.gitignore            .env, results/, __pycache__/
README.md
requirements.txt
```

모듈을 나누는 근거: LLM 실패와 지도 API 실패의 처리 정책이 정반대다.
지도 실패는 진행하고 LLM 파싱 실패는 재시도 후 중단한다.
한 파일에 섞이면 이 규칙이 흐려진다.

각 모듈의 경계:
- `config.py`: 환경변수만 안다. HTTP를 모른다.
- `llm.py`: Gemini HTTP와 JSON 추출만 안다. 파일 저장을 모른다.
- `places.py`: Kakao HTTP와 정규화만 안다. LLM을 모른다.
- `report.py`: 마크다운 조립과 저장만 안다. HTTP를 직접 호출하지 않고 `llm.py`를 통한다.
- `errors.py`: 순수 데이터 수집. 의존성 없음.

## 9. 보안 — API 키 관리

- 키는 코드에 하드코딩하지 않는다. `.env` 또는 환경변수에서 읽는다.
- 필요한 키: `GEMINI_API_KEY`, `KAKAO_REST_API_KEY`
- `.env`는 `.gitignore`에 포함한다. `.env.example`에는 키 이름만 적고 값은 비운다.
- 오류 메시지와 로그에 키 값이나 요청 헤더 전문을 출력하지 않는다.
  HTTP 오류 로그는 상태 코드와 응답 본문 앞부분만 남긴다.
- `results/`의 산출물에는 키가 포함되지 않는다.

환경변수 설정 예시(README에 기재):
```
# Windows PowerShell (현재 세션)
$env:GEMINI_API_KEY="YOUR_KEY"
# macOS/Linux (현재 세션)
export GEMINI_API_KEY="YOUR_KEY"
```

## 10. 테스트 계획

자동화 테스트보다 실패 시나리오 수동 검증을 우선한다. 이 과제의 평가 지점은
"정상 동작"이 아니라 "실패 시에도 중단되지 않는가"이기 때문이다.

검증할 시나리오:
1. 정상 실행 — 두 파일이 `results/`에 생성되는가
2. 날짜 형식 오류 (`--date "2026/03/15"`) — usage 출력 후 종료하는가
3. 키 미설정 — API 호출 없이 즉시 종료하고 설정 방법을 안내하는가
4. Kakao 키를 틀린 값으로 설정 — `AUTH_ERROR` 기록 후 리포트가 생성되는가
5. 검색 0건 유도 — `EMPTY_RESULT` 기록 후 "데이터 없음"으로 표기되는가
6. 같은 날짜 재실행 — API 호출 없이 리포트만 재생성되는가
7. `--refresh` — 캐시를 무시하고 새로 호출하는가

단위 테스트는 순수 함수에 한해 작성한다: 날짜 검증, JSON 코드펜스 제거,
Kakao 응답 정규화, 폴백 리포트 템플릿.

## 11. README 포함 항목

- 프로그램 개요와 데이터 흐름
- 설치 방법 (`pip install -r requirements.txt`)
- API 키 발급 절차 (Gemini, Kakao 각각)
- 키 설정 방법 (`.env` 및 환경변수 두 가지)
- 실행 방법과 옵션 설명
- 결과물 확인 방법 (`results/` 구조)
- 키 유출 주의사항과 `.gitignore` 설명
- 설계 선택 근거 (SDK 미사용, JSON 강제 옵션 미사용)

## 12. 범위 밖 (YAGNI)

- 웹 UI
- 실제 날씨 API 연동 (LLM의 일반 지식으로 충분하다고 요구사항이 명시)
- 네트워크 오류 자동 재시도
- 맛집 0건일 때 키워드를 바꿔 재검색
- 다국어 지원
