# -*- coding: utf-8 -*-
"""국내 여행 추천 프로그램의 간단한 로컬 웹 UI.

표준 라이브러리만 쓴다. 파이프라인은 travel_planner.run()을 그대로 호출하므로
CLI와 웹이 같은 코드를 공유한다.

    python web.py             # .env 의 실제 API 키로 동작
    python web.py --mock      # 키 없이 가짜 응답으로 화면만 확인
    python web.py --port 9000

공개 배포(--public)에서는 키 소유자의 쿼터를 보호하기 위해 두 가지가 달라진다.
이미 만들어 둔 날짜는 API를 전혀 호출하지 않고 저장된 파일을 그대로 보여주고,
새 날짜 생성은 하루 허용 횟수를 넘기면 거부한다.
"""

import argparse
import contextlib
import html
import io
import json
import os
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from travel.config import MissingKeyError, format_setup_guide, load_keys
from travel.limits import DailyLimiter
from travel.render import markdown_to_html, render_page
from travel.report import RESULTS_DIR, raw_path, report_path
from travel_planner import parse_date, run

MAX_BODY = 8192  # 폼 본문은 아주 작다. 그 이상은 받지 않는다.
# --public 에서 하루에 허용할 신규 생성 횟수.
# 리포트 1개당 Gemini를 2회 호출한다(1차 추천 + 리포트 생성). Gemini 무료
# 등급의 일일 한도가 모델당 20회이므로, 8회 생성 = 16회 호출로 한도 안에
# 들어오면서 CLI 실행용 여유분도 남긴다. 이 값을 올리려면 먼저 쿼터를 확인할 것.
DEFAULT_DAILY_LIMIT = 8
REPO_URL = "https://github.com/01044402345o-beep/hjj-A-1-2"
# 공개 배포는 호스팅 응답 시간 제한이 있어 추천 지역 수를 줄인다.
# 지역이 늘수록 리포트 생성 LLM의 입출력이 길어져 응답이 느려진다.
PUBLIC_MAX_CITIES = 2
_RUN_LOCK = threading.Lock()  # run()은 결과 파일을 공유하므로 한 번에 하나만 돈다


def form_page(date="", error="", notice="", public=False, remaining=None):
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
    if not public:
        parts.append(
            '<label class="check"><input type="checkbox" name="refresh" value="1">'
            " 캐시 무시하고 새로 호출</label>"
        )
    parts.append('<button type="submit">리포트 만들기</button>')
    parts.append("</form>")
    if error:
        parts.append('<p class="error">' + html.escape(error) + "</p>")
    parts.append("</section>")
    if public:
        parts.append(
            '<section><h2 class="sec">공개 데모 안내</h2>'
            '<p class="sub">이미 만들어 둔 날짜는 저장된 결과를 그대로 보여주며 API를 '
            "호출하지 않습니다. 새 날짜는 하루 " + str(DEFAULT_DAILY_LIMIT) + "회까지 "
            "생성할 수 있습니다"
            + ("" if remaining is None else " (오늘 " + str(remaining) + "회 남음)")
            + ".</p></section>"
        )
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


def make_handler(use_mock, results_dir, public=False, limiter=None):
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
            self._send(
                200,
                form_page(
                    notice=self._key_notice(),
                    public=public,
                    remaining=limiter.remaining() if limiter else None,
                ),
            )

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
                self._send(
                    400,
                    form_page(
                        date=date_value,
                        error=str(exc),
                        public=public,
                        remaining=limiter.remaining() if limiter else None,
                    ),
                )
                return

            # 공개 모드에서는 저장된 결과를 그대로 돌려주고 API를 호출하지 않는다.
            if public:
                refresh = False
                stored = self._stored_result(date)
                if stored:
                    self._send(200, stored)
                    return
                if limiter and not limiter.consume():
                    self._send(200, self._limit_page())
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
            # run()은 결과 파일을 공유하므로 요청이 겹쳐도 한 번에 하나만 돌린다.
            # 실패 원인은 stderr로 나가므로 함께 캡처해야 화면에 보인다.
            with _RUN_LOCK:
                with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(
                    buffer
                ):
                    try:
                        code = run(
                            date,
                            refresh,
                            keys,
                            results_dir,
                            PUBLIC_MAX_CITIES if public else None,
                        )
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

        def _stored_result(self, date):
            """이미 저장된 리포트가 있으면 그 페이지를 만든다. 없으면 None.

            API를 한 번도 호출하지 않는 경로다.
            """
            report_file = report_path(date, results_dir)
            if not report_file.exists():
                return None
            markdown = report_file.read_text(encoding="utf-8")
            raw_file = raw_path(date, results_dir)
            raw_text = raw_file.read_text(encoding="utf-8") if raw_file.exists() else ""
            log = "[저장된 결과] 이 날짜는 이미 생성되어 있어 API를 호출하지 않았습니다."
            return result_page(
                date, log, markdown, raw_text, read_errors(date, results_dir)
            )

        def _limit_page(self):
            detail = "\n".join([
                "공개 데모는 API 비용과 쿼터를 보호하기 위해 새 리포트 생성을 "
                "하루 " + str(DEFAULT_DAILY_LIMIT) + "회로 제한합니다.",
                "",
                "이미 만들어 둔 날짜는 한도와 무관하게 언제든 열람할 수 있습니다.",
                "직접 무제한으로 실행하시려면 저장소를 내려받아 실행하세요:",
                "",
                "    git clone " + REPO_URL + ".git",
                "    pip install -r requirements.txt",
                '    python travel_planner.py --date "2026-09-19"',
            ])
            return error_page("오늘의 생성 한도를 모두 사용했습니다", detail)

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


def create_server(
    port=8000, use_mock=False, results_dir=RESULTS_DIR, host="127.0.0.1", public=False
):
    """서버를 만든다. port=0 이면 임의 포트.

    host 기본값은 127.0.0.1 이라 로컬에서만 접근할 수 있다. 공개 배포에서만
    호출자가 0.0.0.0 을 명시한다.
    """
    if use_mock:
        from travel.mock_api import install

        install()
    limiter = DailyLimiter(DEFAULT_DAILY_LIMIT) if public else None
    return ThreadingHTTPServer(
        (host, port), make_handler(use_mock, Path(results_dir), public, limiter)
    )


def build_parser():
    parser = argparse.ArgumentParser(prog="web.py", description="여행 추천 웹 UI를 띄웁니다.")
    # 호스팅 서비스는 포트를 PORT 환경변수로 지정한다. 로컬에서는 8000을 쓴다.
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("PORT") or 8000),
        help="포트 (기본 8000, PORT 환경변수가 있으면 그 값)",
    )
    parser.add_argument("--mock", action="store_true", help="API 키 없이 가짜 응답으로 동작")
    parser.add_argument("--open", action="store_true", help="시작할 때 브라우저를 엽니다")
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="바인딩 주소 (기본 127.0.0.1 = 로컬 전용. 배포 시에만 0.0.0.0)",
    )
    parser.add_argument(
        "--public",
        action="store_true",
        default=bool(os.environ.get("PUBLIC_DEMO")),
        help="공개 배포 모드. 저장된 날짜는 API를 호출하지 않고, "
        "신규 생성은 하루 " + str(DEFAULT_DAILY_LIMIT) + "회로 제한합니다.",
    )
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    httpd = create_server(args.port, args.mock, RESULTS_DIR, args.host, args.public)
    shown_host = "127.0.0.1" if args.host in ("0.0.0.0", "") else args.host
    url = "http://" + shown_host + ":" + str(httpd.server_address[1]) + "/"
    mode = "모의(mock)" if args.mock else "실제 API"
    if args.public:
        mode += " · 공개 데모(하루 " + str(DEFAULT_DAILY_LIMIT) + "회 제한)"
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
