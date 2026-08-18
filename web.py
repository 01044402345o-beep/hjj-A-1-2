# -*- coding: utf-8 -*-
"""국내 여행 추천 프로그램의 간단한 로컬 웹 UI.

표준 라이브러리만 쓴다. 파이프라인은 travel_planner.run()을 그대로 호출하므로
CLI와 웹이 같은 코드를 공유한다.

    python web.py             # .env 의 실제 API 키로 동작
    python web.py --mock      # 키 없이 가짜 응답으로 화면만 확인
    python web.py --port 9000
"""

import argparse
import contextlib
import html
import io
import json
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from travel.config import MissingKeyError, format_setup_guide, load_keys
from travel.render import markdown_to_html, render_page
from travel.report import RESULTS_DIR, raw_path, report_path
from travel_planner import parse_date, run

MAX_BODY = 8192  # 폼 본문은 아주 작다. 그 이상은 받지 않는다.
_RUN_LOCK = threading.Lock()  # run()은 결과 파일을 공유하므로 한 번에 하나만 돈다


def form_page(date="", error="", notice=""):
    parts = ['<h1 class="page">국내 여행 추천</h1>']
    parts.append(
        '<p class="lede">여행 날짜를 넣으면 추천 지역과 지역별 맛집을 모아 리포트를 만듭니다.</p>'
    )
    if notice:
        parts.append(
            '<section><h2 class="sec">알림</h2><pre>' + html.escape(notice) + "</pre></section>"
        )
    parts.append('<section><h2 class="sec">날짜 선택</h2>')
    parts.append('<p class="sub">예: 2026-09-19</p>')
    parts.append('<form method="post" action="/plan">')
    parts.append(
        '<input type="date" name="date" value="' + html.escape(date, quote=True) + '" required>'
    )
    parts.append(
        '<label class="check"><input type="checkbox" name="refresh" value="1">'
        " 캐시 무시하고 새로 호출</label>"
    )
    parts.append('<button type="submit">리포트 만들기</button>')
    parts.append("</form>")
    if error:
        parts.append('<p class="error">' + html.escape(error) + "</p>")
    parts.append("</section>")
    return render_page("국내 여행 추천", "".join(parts))


def result_page(date, log, markdown, raw_text, errors):
    badges = ['<span class="badge">' + html.escape(date) + "</span>"]
    for item in errors:
        badges.append(
            '<span class="badge warn">'
            + html.escape(str(item.get("type", "")))
            + ": "
            + html.escape(str(item.get("message", "")))[:80]
            + "</span>"
        )
    if not errors:
        badges.append('<span class="badge">오류 없음</span>')

    body = [
        '<h1 class="page">여행 리포트</h1>',
        '<p class="lede"><a href="/">← 다른 날짜로 다시 만들기</a></p>',
        '<div class="badges">' + "".join(badges) + "</div>",
        '<section><h2 class="sec">실행 로그</h2>',
        '<p class="sub">일부 API가 실패해도 중단하지 않고 3단계를 끝까지 진행합니다.</p>',
        "<pre>" + html.escape(log) + "</pre></section>",
        '<section class="report"><h2 class="sec">생성된 리포트</h2>',
        '<p class="sub">results/' + html.escape(date) + "_travel_plan.md</p>",
        markdown_to_html(markdown),
        "</section>",
    ]
    if raw_text:
        body += [
            '<section><h2 class="sec">원본 데이터</h2>',
            '<p class="sub">results/' + html.escape(date) + "_raw.json</p>",
            "<details><summary>JSON 펼쳐 보기</summary><pre>"
            + html.escape(raw_text)
            + "</pre></details></section>",
        ]
    return render_page(date + " 여행 리포트", "".join(body))


def error_page(title, detail):
    body = [
        '<h1 class="page">' + html.escape(title) + "</h1>",
        '<p class="lede"><a href="/">← 처음으로</a></p>',
        "<section><pre>" + html.escape(detail) + "</pre></section>",
    ]
    return render_page(title, "".join(body))


def read_errors(date, results_dir):
    """저장된 원본 JSON에서 오류 목록만 꺼낸다. 없거나 손상되었으면 빈 목록."""
    path = raw_path(date, results_dir)
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return []
    items = payload.get("errors") if isinstance(payload, dict) else None
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def make_handler(use_mock, results_dir):
    keys_holder = {}

    class Handler(BaseHTTPRequestHandler):
        server_version = "TravelPlannerWeb/1.0"

        def _send(self, status, body):
            encoded = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self):
            path = urllib.parse.urlparse(self.path).path
            if path != "/":
                self._send(404, error_page("찾을 수 없는 주소", path + " 는 없는 경로입니다."))
                return
            self._send(200, form_page(notice=self._key_notice()))

        def do_POST(self):
            path = urllib.parse.urlparse(self.path).path
            if path != "/plan":
                self._send(404, error_page("찾을 수 없는 주소", path + " 는 없는 경로입니다."))
                return

            fields = self._read_form()
            date_value = (fields.get("date", [""])[0] or "").strip()
            refresh = bool(fields.get("refresh"))

            try:
                date = parse_date(date_value)
            except argparse.ArgumentTypeError as exc:
                self._send(400, form_page(date=date_value, error=str(exc)))
                return

            try:
                keys = self._keys()
            except MissingKeyError as exc:
                self._send(
                    200,
                    error_page("API 키가 설정되지 않았습니다", format_setup_guide(exc.missing)),
                )
                return

            buffer = io.StringIO()
            # run()은 결과 파일을 공유하므로 요청이 겹쳐도 한 번에 하나만 돌린다
            with _RUN_LOCK:
                with contextlib.redirect_stdout(buffer):
                    try:
                        code = run(date, refresh, keys, results_dir)
                    except Exception as exc:  # 웹 UI가 통째로 죽지 않게 흡수한다
                        code = 1
                        print("[예외] " + type(exc).__name__ + ": " + str(exc))
            log = buffer.getvalue()

            report_file = report_path(date, results_dir)
            if code != 0 or not report_file.exists():
                self._send(
                    200, error_page("리포트를 만들지 못했습니다", log or "원인을 알 수 없습니다.")
                )
                return

            markdown = report_file.read_text(encoding="utf-8")
            raw_file = raw_path(date, results_dir)
            raw_text = raw_file.read_text(encoding="utf-8") if raw_file.exists() else ""
            self._send(
                200,
                result_page(date, log, markdown, raw_text, read_errors(date, results_dir)),
            )

        def _read_form(self):
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return {}
            if length <= 0 or length > MAX_BODY:
                return {}
            raw = self.rfile.read(length).decode("utf-8", errors="replace")
            return urllib.parse.parse_qs(raw)

        def _keys(self):
            if use_mock:
                from travel.mock_api import KEYS

                return KEYS
            if "keys" not in keys_holder:
                keys_holder["keys"] = load_keys()
            return keys_holder["keys"]

        def _key_notice(self):
            if use_mock:
                return "모의(mock) 모드입니다. 실제 API를 호출하지 않고 가짜 응답으로 동작합니다."
            try:
                self._keys()
            except MissingKeyError as exc:
                return format_setup_guide(exc.missing)
            return ""

    return Handler


def create_server(port=8000, use_mock=False, results_dir=RESULTS_DIR):
    """127.0.0.1 에만 바인딩된 서버를 만든다. port=0 이면 임의 포트."""
    if use_mock:
        from travel.mock_api import install

        install()
    return ThreadingHTTPServer(
        ("127.0.0.1", port), make_handler(use_mock, Path(results_dir))
    )


def build_parser():
    parser = argparse.ArgumentParser(prog="web.py", description="여행 추천 웹 UI를 띄웁니다.")
    parser.add_argument("--port", type=int, default=8000, help="포트 (기본 8000)")
    parser.add_argument("--mock", action="store_true", help="API 키 없이 가짜 응답으로 동작")
    parser.add_argument("--open", action="store_true", help="시작할 때 브라우저를 엽니다")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    httpd = create_server(args.port, args.mock, RESULTS_DIR)
    url = "http://127.0.0.1:" + str(httpd.server_address[1]) + "/"
    mode = "모의(mock)" if args.mock else "실제 API"
    print(mode + " 모드로 실행 중: " + url + "  (Ctrl+C 로 종료)")
    if args.open:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n종료합니다.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
