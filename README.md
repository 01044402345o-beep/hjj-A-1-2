# 국내 여행 추천 CLI 프로그램

여행 날짜를 입력하면 LLM(Gemini)이 국내 여행지를 2~3곳 추천하고, 지도/장소 API(Kakao
Local)로 지역별 맛집을 검색한 뒤, 이 둘을 종합해 마크다운 형식의 여행 리포트를
생성하는 커맨드라인 프로그램입니다.

## 목차

1. [프로그램 개요](#1-프로그램-개요)
2. [사용 API](#2-사용-api)
3. [설치](#3-설치)
4. [API 키 발급](#4-api-키-발급)
5. [키 설정](#5-키-설정)
6. [실행 방법](#6-실행-방법)
7. [결과물 확인](#7-결과물-확인)
8. [보너스 과제 구현 (선택 과제)](#8-보너스-과제-구현-선택-과제)
9. [에러 처리 정책](#9-에러-처리-정책)
10. [보안 주의사항](#10-보안-주의사항)
11. [설계 선택 근거](#11-설계-선택-근거)
12. [테스트 실행](#12-테스트-실행)
13. [실행 검증 상태](#13-실행-검증-상태)
14. [부록. 공개 배포 (선택 · 과제 요구사항 아님)](#부록-공개-배포-선택--과제-요구사항-아님)

## 1. 프로그램 개요

`travel_planner.py --date YYYY-MM-DD` 를 실행하면 다음 3단계로 동작합니다.

```
[1/3] 1차 추천 생성 (Gemini, POST)
        │  날짜를 바탕으로 추천 지역 2~3곳 + 날씨 요약 + 행사/축제 + 추천 이유를
        │  JSON으로 받는다.
        ▼
[2/3] 맛집 검색 (Kakao Local, GET)
        │  추천된 각 지역마다 "{지역} 맛집" 키워드로 검색해 최대 5곳씩 가져온다.
        │  실패하거나 0건이어도 중단하지 않고 다음 단계로 진행한다.
        ▼
[3/3] 최종 리포트 생성 (Gemini, POST)
        │  1차 추천 + 맛집 목록 + 그동안 쌓인 오류 목록을 데이터로 넘겨
        │  마크다운 리포트를 작성한다. 실패하면 템플릿 기반 리포트로 대체한다.
        ▼
   results/{date}_raw.json, results/{date}_travel_plan.md 저장
```

이 프로그램의 평가 초점은 "정상 동작"이 아니라 "일부 API가 실패하거나 결과가
0건이어도 실행이 중단되지 않고 끝까지 리포트를 만들어내는지"입니다.

## 2. 사용 API

| API | 용도 | 메서드 | 인증 |
|---|---|---|---|
| Gemini (`gemini-3.6-flash`) | 1차 지역 추천, 최종 리포트 생성 | **POST** | 헤더 `x-goog-api-key` |
| Kakao Local 키워드 검색 | 지역별 맛집 검색 | **GET** | 헤더 `Authorization: KakaoAK {키}` |

두 API는 요청 방식이 대조적입니다.

- **Gemini(POST)**: 요청 본문(body)에 JSON(`{"contents": [...]}`)을 담아 보냅니다.
  대화형 프롬프트처럼 구조화된 데이터를 전달해야 하므로 body가 필요합니다.
- **Kakao Local(GET)**: 검색어와 옵션(`query`, `size`)을 URL 쿼리스트링으로 붙여
  보냅니다. 단순 조회이며 body가 없어도 요청이 완결됩니다.

같은 HTTP 통신이라도 "본문에 JSON을 담아 보내는 POST"와 "쿼리스트링만으로 끝나는
GET"의 차이를 두 실제 API를 통해 비교해 볼 수 있습니다.

## 3. 설치

Python 3.10 이상이 필요합니다.

```bash
pip install -r requirements.txt
```

런타임 의존성은 `requests`와 `python-dotenv` 두 가지뿐입니다.

## 4. API 키 발급

| 서비스 | 발급 위치 | 비고 |
|---|---|---|
| Gemini | https://aistudio.google.com/apikey | Google 계정으로 로그인 후 API 키 생성 |
| Kakao Local | https://developers.kakao.com | 애플리케이션 등록 후 "REST API 키"를 사용 (JavaScript 키 아님) |

## 5. 키 설정

프로그램은 `GEMINI_API_KEY`와 `KAKAO_REST_API_KEY` 두 환경변수를 읽습니다. 아래
값 `YOUR_KEY`는 예시일 뿐이며 실제 키 값은 코드나 문서, 결과물 어디에도 적지
않습니다.

### 방법 1: `.env` 파일

프로젝트 루트에 `.env` 파일을 만들고 아래 내용을 채웁니다.

```
GEMINI_API_KEY=YOUR_KEY
KAKAO_REST_API_KEY=YOUR_KEY
```

`.env`는 `.gitignore`에 포함되어 있어 커밋되지 않습니다.

### 방법 2: 셸 환경변수

**Windows PowerShell**

```powershell
$env:GEMINI_API_KEY="YOUR_KEY"
$env:KAKAO_REST_API_KEY="YOUR_KEY"
```

**macOS / Linux (bash/zsh)**

```bash
export GEMINI_API_KEY="YOUR_KEY"
export KAKAO_REST_API_KEY="YOUR_KEY"
```

이 방식은 현재 터미널 세션에만 적용됩니다.

## 6. 실행 방법

```bash
python travel_planner.py --date "2026-03-15"
```

| 옵션 | 필수 | 설명 |
|---|---|---|
| `--date YYYY-MM-DD` | 예 | 여행 날짜. `YYYY-MM-DD` 형식이 아니면 usage 출력 후 종료 코드 2. 미지정 시에도 종료 코드 2. 단일 하이픈 표기 `-date "2026-03-15"` 도 같은 옵션으로 받습니다. |
| `--refresh` | 아니오 | 저장된 원본 JSON 캐시를 무시하고 API를 새로 호출한다. |

예시 출력(정상 실행 시):

```
[1/3] 1차 추천 생성 중(LLM)...
    - recommended_cities: ['제주', '강릉']
[2/3] 맛집 검색 중(지도/장소 API)...
    - 제주: 맛집 5곳 검색 완료
    - 강릉: 데이터 없음 (리포트는 계속 진행합니다)
[3/3] 최종 리포트 생성 중(LLM)...
    - 리포트 생성 완료

완료! results\2026-03-15_travel_plan.md 를 확인하세요.
```

API 키가 하나라도 설정되지 않은 경우, API를 호출하지 않고 즉시 키 설정 안내
메시지를 표준 오류(stderr)에 출력한 뒤 종료 코드 1로 종료합니다.

## 7. 결과물 확인

실행 결과는 `results/` 디렉터리에 날짜별로 저장됩니다(이 디렉터리는
`.gitignore`에 포함되어 커밋되지 않습니다).

- **`results/{date}_raw.json`** — 원본 데이터. 다음 키를 가진 JSON 객체입니다.
  - `date`: 요청한 날짜
  - `generated_at`: 생성 시각(ISO 형식). 캐시를 재사용하는 실행에서는 데이터를
    처음 가져온 시각이 그대로 유지되며, API를 다시 호출한 시각으로
    덮어쓰지 않습니다.
  - `recommendation`: 1차 추천 결과(`recommended_city`, `weather`, `events`,
    `reason`, `recommended_cities` 등)
  - `restaurants_by_city`: 지역명을 키로 하는 맛집 배열(각 항목은
    `name`/`address`/`category`/`url`/`x`/`y`)
  - `errors`: 실행 중 수집된 오류 목록(`step`/`type`/`message`)
- **`results/{date}_travel_plan.md`** — 사람이 읽는 최종 마크다운 리포트.
  추천 지역, 지역별 상세(추천 이유/날씨/행사/맛집/1일 일정), 오류 요약 섹션을
  포함합니다.

## 8. 보너스 과제 구현 (선택 과제)

과제 명세의 보너스 과제 **두 가지를 모두 구현**했습니다.

### 8-1. 복수 지역 추천

1차 추천에서 지역을 1곳이 아니라 **2~3곳**으로 받고, 각 지역마다 맛집을 따로
검색해 리포트에 지역별로 정리합니다.

| 항목 | 내용 |
|---|---|
| 구현 위치 | `travel/llm.py` (`recommended_cities` 스키마 · `normalize_recommendation`), `travel_planner.py` (지역별 반복 검색), `travel/report.py` (지역별 섹션) |
| 데이터 구조 | `recommendation.recommended_cities` = `[{city, weather, events, reason}, ...]`, `restaurants_by_city` = `{지역명: [맛집, ...]}` |
| 필수 스키마와의 관계 | 과제가 요구하는 최상위 `recommended_city` / `weather` / `events` / `reason` 은 **첫 번째 지역에서 파생해 그대로 유지**합니다. 보너스 확장이 필수 요구사항을 깨지 않습니다. |
| 확인 방법 | `results/2026-09-19_raw.json` 의 `recommended_cities` 배열(3개), 리포트의 `### 경주` / `### 평창` / `### 제주` 지역별 섹션 |

지역마다 검색이 독립적이라 **한 지역이 실패해도 나머지 지역은 정상 처리**됩니다.
`results/2026-10-03_raw.json` 이 그 예로, 세 지역 모두 `AUTH_ERROR` 가 기록되었지만
리포트는 끝까지 생성되었습니다.

### 8-2. 결과 캐싱

같은 `--date` 로 다시 실행하면 저장된 원본 JSON을 재사용해 **Gemini 1차 추천과
Kakao 맛집 검색을 모두 건너뜁니다.**

| 항목 | 내용 |
|---|---|
| 구현 위치 | `travel_planner.py` 의 `load_cached()`, `travel/report.py` 의 `load_raw()` |
| 캐시 적중 조건 | `results/{date}_raw.json` 이 존재하고, `recommendation.recommended_cities` 와 `restaurants_by_city` 가 올바른 구조일 것 |
| 캐시 미스 처리 | 파일이 없거나 JSON이 깨졌거나 구조가 어긋나면 캐시를 무시하고 API를 새로 호출합니다(예외를 던지지 않습니다) |
| 무시하는 방법 | `--refresh` 옵션 |
| 확인 방법 | 같은 날짜로 두 번 실행 → 두 번째 실행에 `[캐시] 저장된 원본 데이터를 재사용합니다.` 출력 |

```bash
python travel_planner.py --date "2026-09-19"   # 1회차: API 호출
python travel_planner.py --date "2026-09-19"   # 2회차: [캐시] 메시지, 1~2단계 미호출
python travel_planner.py --date "2026-09-19" --refresh   # 캐시 무시하고 전체 재실행
```

**최종 리포트는 캐시 사용 여부와 무관하게 항상 다시 생성됩니다.** 캐시가 아끼는 것은
1차 추천과 맛집 검색이며, 저장된 데이터로 리포트만 다시 만들어 보는 것이 명세가 말하는
"리포트를 재생성한다"에 해당하기 때문입니다.

캐시를 재사용하면 저장돼 있던 오류 목록도 함께 복원됩니다. 이때 `step`/`type`/`message`
가 완전히 같은 항목은 저장 직전에 중복 제거하므로(`dedupe_errors`), 같은 날짜를 여러 번
재실행해도 오류 목록이 계속 늘어나지 않습니다.

## 9. 에러 처리 정책

실행을 **중단**시키는 오류와, 기록만 남기고 **계속 진행**하는 오류를 구분합니다.

| 상황 | 발생 위치 | 처리 | 종료 코드 |
|---|---|---|---|
| `--date` 형식 오류 / 미지정 | argparse | usage 출력 후 즉시 종료 | 2 |
| API 키(`GEMINI_API_KEY`, `KAKAO_REST_API_KEY`) 미설정 | 시작 시점 | API 호출 없이 설정 안내(`format_setup_guide`) 출력 후 종료 | 1 |
| 1차 추천(Gemini) 호출 실패(네트워크/HTTP/응답구조/JSON 파싱) | `llm_recommend` 단계 | 실패 종류와 관계없이 프롬프트를 단순화해 **1회만 재시도**. 재시도까지 실패하면 실패 유형과 대응 방법(`remedy_for`)을 출력한 뒤 종료 | 1 |
| 맛집 검색(Kakao) 실패(인증/쿼터/서버/네트워크/파싱 오류) | `place_search` 단계 | 해당 지역만 빈 목록 처리, 오류를 기록하고 **계속 진행**. 리포트에는 `데이터 없음 (장소 검색 결과 0건)`로 표시 | - |
| 맛집 검색 결과 0건 | `place_search` 단계 | 위와 동일하게 `데이터 없음 (장소 검색 결과 0건)`로 표시하고 계속 진행 | - |
| 최종 리포트(Gemini) 생성 실패 | `llm_report` 단계 | 오류를 기록하고 **템플릿 기반 폴백 리포트**(`build_fallback_report`)로 대체, 계속 진행 | - |

`ErrorCollector`가 수집하는 오류의 `type` 값 중 코드에서 실제로 `errors.add(...)`
호출을 통해 발생하는 값은 다음과 같습니다.

| type | 의미 |
|---|---|
| `AUTH_ERROR` | HTTP 401/403 (인증 실패, 예: 잘못된 키) — `place_search`, `llm_recommend` |
| `QUOTA_ERROR` | HTTP 429 (쿼터/호출 한도 초과) — `place_search`, `llm_recommend` |
| `SERVER_ERROR` | HTTP 5xx — `place_search`, `llm_recommend` |
| `HTTP_ERROR` | 401/403/429/5xx가 아닌 그 외 HTTP 오류(예: 400, 404) — `place_search`, `llm_recommend` |
| `NETWORK_ERROR` | 타임아웃 또는 네트워크 예외 — `place_search`, `llm_recommend` |
| `EMPTY_RESULT` | 검색 결과 0건 — `place_search` 단계 |
| `PARSE_ERROR` | 응답이 유효한 JSON이 아니거나 예상한 구조가 아닐 때 — `place_search`, `llm_recommend` |
| `REPORT_ERROR` | 최종 리포트 생성 실패(빈 응답 포함) — `llm_report` 단계 |

지도 API와 LLM API는 `travel/errors.py`의 `classify_http_error()` 하나를 공유해
같은 기준으로 상태 코드를 분류합니다. 인증 실패와 호출 한도 초과는 대응 방법이
다르므로(키 점검 vs 잠시 후 재시도) 구분해서 기록하며, 종료 시 `remedy_for()`가
유형에 맞는 안내를 출력합니다.

> `llm_report` 단계만 유형 대신 `REPORT_ERROR`를 씁니다. 이 단계의 실패는 원인과
> 무관하게 항상 템플릿 폴백으로 처리되어 대응 방법이 갈리지 않기 때문이며, 구체적인
> 원인은 `message`에 그대로 남습니다.

모든 오류는 `errors` 배열(`step`/`type`/`message`)에 순서대로 누적되어
`results/{date}_raw.json`과 리포트의 "오류 요약" 섹션에 함께 기록됩니다.
캐시를 재사용하는 실행에서는 캐시에 저장돼 있던 오류가 다시 재생된 뒤 이번
실행에서 새로 발생한 오류와 합쳐지는데, `results/{date}_raw.json`에 저장하기
직전 `step`/`type`/`message`가 완전히 같은 항목은 중복 제거합니다. 그래서
같은 `--date`를 여러 번 캐시 재사용으로 재실행해도 오류 목록이 매번 늘어나지
않습니다(서로 다른 오류는 몇 건이 겹치더라도 모두 남습니다).

## 10. 보안 주의사항

- API 키는 코드, README, `results/` 산출물 등 어디에도 실제 값으로 적지
  않습니다. 이유는 세 가지입니다.
  1. **공유 사고 방지**: 결과 파일이나 코드를 다른 사람과 공유(예: 저장소 push,
     스크린샷, 리포트 전달)했을 때 키가 함께 유출되는 것을 막습니다.
  2. **키 교체 시 코드 수정 불필요**: 키가 환경변수/`.env`로 분리되어 있으므로
     키를 재발급하거나 교체해도 코드를 건드릴 필요가 없습니다.
  3. **과금/쿼터 사고 예방**: 키가 유출되면 제3자가 과금 또는 쿼터를 소진시킬 수
     있으므로, 키를 코드에 하드코딩하지 않는 것이 사고를 예방하는 가장 기본적인
     조치입니다.
- `.gitignore`에 `.env`(및 `.env.local`)와 `results/`가 포함되어 있어 키와
  실행 결과물이 실수로 커밋되지 않습니다.

## 11. 설계 선택 근거

- **SDK 대신 `requests` 직접 호출**: 벤더 SDK를 쓰면 HTTP 요청/응답 구조가
  라이브러리 뒤로 숨겨집니다. 이 과제는 실제 REST 요청(헤더, 메서드, body/쿼리
  스트링, 상태 코드)을 직접 다루는 것이 목적이므로 `requests`로 직접 호출하고
  응답을 그대로 처리합니다.
- **Gemini의 `responseMimeType: "application/json"` 강제 옵션 미사용**: 이
  옵션을 켜면 Gemini가 항상 유효한 JSON만 반환하도록 강제되어, 파싱 실패와
  재시도 로직(`extract_json` 실패 → `build_retry_prompt` 재시도)이 사실상
  실행되지 않게 됩니다. 프롬프트만으로 JSON 출력을 유도하고 파싱 실패 가능성을
  남겨 두어, "실패해도 복구하는" 경로가 실제로 살아 있고 테스트 가능하도록
  의도적으로 이 옵션을 사용하지 않았습니다.

## 12. 테스트 실행

```bash
pip install -r requirements-dev.txt
python -m pytest tests/ -v
```

## 13. 실행 검증 상태

아래 항목을 **실제 Gemini / Kakao API 키로 직접 실행**해 검증했습니다.

| 시나리오 | 상태 |
|---|---|
| `--date` 형식 오류 (`2026/03/15`) → usage + 종료 코드 2 | 검증 완료 |
| `--date` 미지정 → 필수 인자 오류 + 종료 코드 2 | 검증 완료 |
| 키 미설정 상태로 실행 → 설정 안내 출력 + 종료 코드 1 | 검증 완료 |
| 정상 실행 (`--date 2026-09-19 --refresh`) → 3개 지역 추천, 지역별 맛집 5곳, `errors: []` | 검증 완료 |
| 잘못된 Kakao 키로 `--refresh` 실행 → 3개 지역 모두 `AUTH_ERROR`(HTTP 401) 기록, 리포트는 정상 생성 | 검증 완료 |
| 리포트에서 맛집 "데이터 없음 (장소 검색 결과 0건)" 및 오류 요약 확인 | 검증 완료 |
| 같은 날짜 재실행 → `[캐시]` 메시지, 1~2단계 API 미호출 | 검증 완료 |
| `--refresh` 재실행 → 캐시 무시하고 전체 재실행 | 검증 완료 |
| 리포트 생성 단계에서 Gemini HTTP 503 발생 → `REPORT_ERROR` 기록 후 템플릿 폴백 리포트 생성 | 검증 완료(실제 503 발생) |

캐싱 동작(코드 기준): 같은 `--date`로 재실행하면 저장된 `results/{date}_raw.json`이
유효한 형태(`recommendation`/`restaurants_by_city`가 올바른 구조)일 때 이를
재사용하며 Gemini/Kakao API를 모두 건너뜁니다. 다만 **최종 리포트는 캐시 사용
여부와 무관하게 항상 다시 생성**됩니다. `--refresh`를 주면 캐시 존재 여부와
관계없이 무시하고 처음부터 다시 실행합니다. 캐시 파일이 손상되었거나(JSON 파싱
실패) 필수 구조(`recommendation.recommended_cities` 등)를 만족하지 않으면
캐시 미스로 처리되어 API를 새로 호출합니다.

전체 자동 테스트(`pytest`)는 162개 모두 통과했으며, `.env`를 제외한 저장소 전체
파일을 실제 키 문자열로 검색해 **키가 어디에도 남아 있지 않음**을 확인했습니다.

실행 환경 메모: Gemini는 `gemini-3.6-flash`를 사용합니다. `gemini-2.5-flash`는
호출 시 `HTTP 404 — no longer available to new users` 응답과 함께 상위 모델로의
교체를 안내받아 변경했습니다. 또한 이 모델은 응답까지 40초 안팎이 걸리는 경우가
있어 LLM 호출 타임아웃을 15초에서 90초로 늘렸습니다(Kakao 호출은 15초 그대로).

## 부록. 공개 배포 (선택 · 과제 요구사항 아님)

**배포 주소: https://hjj-a-1-2.onrender.com**

내려받거나 키를 설정하지 않아도 브라우저에서 바로 날짜를 입력해 볼 수 있습니다.
무료 플랜이라 15분간 접속이 없으면 서버가 잠들고, 다음 접속 때 깨어나는 데 50초
안팎이 걸립니다. 첫 화면이 늦게 뜨는 것은 정상입니다.

저장소에는 CLI 외에 `web.py` 가 함께 들어 있습니다. 표준 라이브러리(`http.server`)
로 만든 보조 화면이며, 날짜를 받으면 **CLI와 똑같은 `travel_planner.run()` 을 그대로
호출**하고 생성된 리포트를 렌더링합니다. 파이프라인 로직을 복제하지 않으므로 CLI와
결과가 같습니다. 이 부록은 그 화면을 인터넷에 올린 설정을 설명합니다.

과제 명세는 "터미널에서 실행 가능해야 한다(웹 UI 구현은 요구하지 않음)"이며,
**제출 대상은 CLI 프로그램과 `results/` 산출물, 이 README입니다.** 아래 내용은
평가 항목이 아니며, `web.py` · `travel/render.py` · `travel/mock_api.py` ·
`travel/limits.py` · `build_pages.py` · `render.yaml` 을 지워도 CLI 동작과
테스트는 그대로입니다.

`render.yaml` 이 배포 설정이며, **API 키는 이 저장소가 아니라 호스팅 서비스의
환경변수에 넣습니다.**

### 쿼터 보호 장치

공개 주소에 키가 걸린 서비스를 올리면 접속자가 호출할 때마다 키 소유자의 쿼터가
소모됩니다. 이를 막기 위해 배포 모드(`--public`)에서는 로컬 실행과 다르게 동작합니다.

| 동작 | 로컬 실행 | `--public` 배포 |
| --- | --- | --- |
| 이미 생성된 날짜 요청 | 캐시를 읽되 리포트 LLM은 재호출 | **API 호출 없음.** 저장된 파일을 그대로 제공 |
| 새 날짜 생성 | 무제한 | 하루 8회 (`DEFAULT_DAILY_LIMIT`), 초과 시 안내 후 거부 |
| "캐시 무시" 체크박스 | 표시됨 | 숨김 (API 강제 호출 경로를 막음) |
| 바인딩 주소 | `127.0.0.1` (외부 접근 불가) | `0.0.0.0` (호스팅 필수) |
| 추천 지역 수 | 모델이 준 만큼 (2~3곳) | **2곳** (`PUBLIC_MAX_CITIES`) |

하루 8회는 임의의 값이 아니라 **LLM 제공자의 실제 한도에서 역산한 값**입니다. 리포트
1개를 만들 때 Gemini를 2회 호출하고(1차 추천 + 리포트 생성), Gemini 무료 등급의 일일
한도가 모델당 20회이므로 8회 생성 = 16회 호출이 됩니다. 나머지는 CLI 실행용 여유분입니다.
이 값을 올리려면 먼저 사용 중인 등급의 쿼터를 확인해야 합니다.

한도 카운터는 프로세스 메모리에만 있어 서버가 재시작되면 초기화됩니다. 완벽한 차단이
아니라 실수나 가벼운 남용으로 쿼터가 소진되는 것을 막기 위한 장치입니다.

추천 지역을 2곳으로 줄이는 것은 응답 시간 때문입니다. 무료 호스팅은 요청 하나가
100초 안팎을 넘기면 끊는데, 지역이 늘수록 리포트 생성 LLM의 입출력이 길어져
응답이 느려집니다. **이 제한은 배포 모드에만 적용되며 CLI 실행과 `results/`
제출물은 영향을 받지 않습니다.**

### 배포 방법 (Render 기준)

1. https://render.com 에서 GitHub 계정으로 가입
2. **New → Web Service** → 이 저장소 선택
3. `render.yaml` 이 자동으로 인식됩니다 (Build/Start 명령을 직접 칠 필요 없음)
4. **Environment** 탭에서 키 두 개를 입력합니다. 이 값은 저장소에 저장되지 않습니다.
   - `GEMINI_API_KEY`
   - `KAKAO_REST_API_KEY`
5. **Create Web Service** → 배포가 끝나면 `https://<서비스명>.onrender.com` 주소가 발급됩니다

무료 플랜은 15분간 요청이 없으면 서버가 잠들고, 다음 접속 때 깨어나는 데 50초 안팎
걸립니다. 첫 화면이 늦게 뜨는 것은 정상입니다.

### 로컬에서 배포 모드를 확인하려면

```bash
python web.py                   # .env 의 실제 키로 로컬 실행 (기본 포트 8000)
python web.py --mock            # 키 없이 가짜 응답으로 화면만 확인
python web.py --public          # 127.0.0.1 에 바인딩된 채로 배포 모드 제한만 확인
```

서버는 기본적으로 `127.0.0.1` 에만 바인딩되어 외부에서 접근할 수 없고, API 키는
화면과 로그 어디에도 출력하지 않습니다.
