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
