# -*- coding: utf-8 -*-
import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest

from web import create_server


@pytest.fixture
def server(tmp_path):
    """모의 모드로 임의 포트에 서버를 띄운다. 결과는 tmp_path에만 쓴다."""
    httpd = create_server(port=0, use_mock=True, results_dir=tmp_path)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()
    thread.join(timeout=5)


def get(url):
    with urllib.request.urlopen(url) as response:
        return response.status, response.read().decode("utf-8")


def post(url, fields):
    data = urllib.parse.urlencode(fields).encode("utf-8")
    try:
        with urllib.request.urlopen(url, data=data) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


def test_form_page_is_served(server):
    status, body = get(server + "/")
    assert status == 200
    assert 'name="date"' in body
    assert "<form" in body


def test_unknown_path_returns_404(server):
    with pytest.raises(urllib.error.HTTPError) as exc:
        get(server + "/nope")
    assert exc.value.code == 404


def test_invalid_date_returns_400_with_message(server):
    status, body = post(server + "/plan", {"date": "2026-3-5"})
    assert status == 400
    assert "YYYY-MM-DD" in body


def test_mock_run_returns_report_page(server):
    status, body = post(server + "/plan", {"date": "2026-09-19"})
    assert status == 200
    assert "2026-09-19 국내 여행 추천 리포트" in body
    assert "제주" in body


def test_mock_run_reports_failed_place_search_in_page(server):
    """맛집 검색이 실패해도 페이지가 나오고 실패가 오류로 드러나야 한다."""
    status, body = post(server + "/plan", {"date": "2026-09-19"})
    assert status == 200
    assert "QUOTA_ERROR" in body


def test_report_writes_result_files(server, tmp_path):
    post(server + "/plan", {"date": "2026-09-19"})
    assert (tmp_path / "2026-09-19_travel_plan.md").exists()
    assert (tmp_path / "2026-09-19_raw.json").exists()


# --- 공개 배포 모드 (--public) ---


@pytest.fixture
def public_server(tmp_path):
    """공개 모드 서버. 결과는 tmp_path에만 쓴다."""
    httpd = create_server(port=0, use_mock=True, results_dir=tmp_path, public=True)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", httpd
    httpd.shutdown()
    httpd.server_close()
    thread.join(timeout=5)


def test_public_form_hides_refresh_checkbox(public_server):
    """캐시 무시 옵션은 API를 강제 호출하므로 공개 모드에서 노출하지 않는다."""
    url, _ = public_server
    status, body = get(url + "/")
    assert status == 200
    assert 'name="refresh"' not in body
    assert "공개 데모 안내" in body


def test_local_form_keeps_refresh_checkbox(server):
    _, body = get(server + "/")
    assert 'name="refresh"' in body


def test_public_serves_stored_report_without_calling_api(public_server, tmp_path):
    """이미 저장된 날짜는 API를 호출하지 않고 파일을 그대로 돌려준다."""
    url, _ = public_server
    (tmp_path / "2026-09-19_travel_plan.md").write_text(
        "# 저장된 리포트\n\n본문", encoding="utf-8"
    )
    (tmp_path / "2026-09-19_raw.json").write_text(
        '{"errors": []}', encoding="utf-8"
    )

    status, body = post(url + "/plan", {"date": "2026-09-19"})
    assert status == 200
    assert "저장된 리포트" in body
    assert "API를 호출하지 않았습니다" in body
    # 모의 API가 돌았다면 나왔을 문구가 없어야 한다
    assert "QUOTA_ERROR" not in body


def test_public_refuses_new_dates_past_daily_limit(tmp_path):
    """한도를 넘긴 신규 생성은 거부하고 API를 호출하지 않는다."""
    httpd = create_server(port=0, use_mock=True, results_dir=tmp_path, public=True)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        import web

        # 한도를 1로 낮춰 두 번째 요청이 막히는지 본다
        from travel.limits import DailyLimiter

        limiter = DailyLimiter(1)
        httpd.RequestHandlerClass = web.make_handler(True, tmp_path, True, limiter)

        first = post(url + "/plan", {"date": "2026-09-19"})
        second = post(url + "/plan", {"date": "2026-10-03"})
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)

    assert first[0] == 200
    assert "국내 여행 추천 리포트" in first[1]
    assert second[0] == 200
    assert "오늘의 생성 한도" in second[1]
    assert not (tmp_path / "2026-10-03_travel_plan.md").exists()


def test_create_server_binds_localhost_by_default(tmp_path):
    httpd = create_server(port=0, use_mock=True, results_dir=tmp_path)
    try:
        assert httpd.server_address[0] == "127.0.0.1"
    finally:
        httpd.server_close()


def test_public_mode_limits_report_to_two_cities(public_server, tmp_path):
    """공개 모드는 응답 시간 확보를 위해 추천 지역을 2곳으로 줄인다."""
    import json

    url, _ = public_server
    status, body = post(url + "/plan", {"date": "2026-08-18"})
    assert status == 200

    payload = json.loads((tmp_path / "2026-08-18_raw.json").read_text(encoding="utf-8"))
    cities = payload["recommendation"]["recommended_cities"]
    assert len(cities) == 2


def test_local_mode_keeps_all_cities(server, tmp_path):
    """로컬 실행은 제한 없이 모델이 준 지역을 모두 쓴다."""
    import json

    post(server + "/plan", {"date": "2026-08-18"})
    payload = json.loads((tmp_path / "2026-08-18_raw.json").read_text(encoding="utf-8"))
    assert len(payload["recommendation"]["recommended_cities"]) == 3


def test_failure_page_shows_reason_from_stderr(tmp_path, monkeypatch):
    """실패 원인은 stderr로 나간다. 화면에 보이지 않으면 평가자가 원인을 알 수 없다."""
    import sys
    import threading as _threading

    import travel_planner
    import web

    def failing_run(date, refresh, keys, results_dir=None, max_cities=None):
        print("[1/3] 1차 추천 생성 중(LLM)...")
        print("[오류] 1차 추천을 생성하지 못했습니다 (QUOTA_ERROR): HTTP 429", file=sys.stderr)
        print(travel_planner.remedy_for("QUOTA_ERROR"), file=sys.stderr)
        return 1

    monkeypatch.setattr(web, "run", failing_run)

    httpd = web.create_server(port=0, use_mock=True, results_dir=tmp_path)
    thread = _threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        status, body = post(url + "/plan", {"date": "2026-09-19"})
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)

    assert status == 200
    assert "QUOTA_ERROR" in body
    assert "잠시 후 다시 시도" in body


def test_daily_limit_fits_gemini_free_tier_quota():
    """리포트 1개당 Gemini 2회 호출. 무료 등급 일일 한도(20회) 안에 들어와야 한다.

    이 값을 무심코 올리면 평가자가 데모에서 QUOTA_ERROR 화면을 보게 된다.
    """
    import web

    gemini_calls_per_report = 2
    gemini_free_tier_daily = 20
    assert web.DEFAULT_DAILY_LIMIT * gemini_calls_per_report <= gemini_free_tier_daily
