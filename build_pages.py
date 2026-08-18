# -*- coding: utf-8 -*-
"""results/ 의 마크다운 리포트를 GitHub Pages용 정적 HTML로 변환한다.

웹 UI(web.py)와 같은 표현 계층(travel/render.py)을 재사용하므로 화면 모양이
로컬 웹 UI와 동일하다. Pages는 Python을 실행하지 못하므로 날짜 입력 폼 대신
이미 생성된 리포트를 골라 보는 목록 페이지를 만든다.

    python build_pages.py        # docs/ 아래에 index.html 과 리포트 HTML 생성
"""

import html
import json
import sys
from pathlib import Path

from travel.render import markdown_to_html, render_page
from travel.report import RESULTS_DIR

DOCS_DIR = Path("docs")
REPO_URL = "https://github.com/01044402345o-beep/hjj-A-1-2"
LIVE_URL = "https://hjj-a-1-2.onrender.com"


def collect_dates(results_dir=RESULTS_DIR):
    """리포트 마크다운이 있는 날짜를 최신순으로 모은다."""
    dates = [p.name[: -len("_travel_plan.md")] for p in Path(results_dir).glob("*_travel_plan.md")]
    return sorted(dates, reverse=True)


def read_errors(date, results_dir=RESULTS_DIR):
    path = Path(results_dir) / (date + "_raw.json")
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return []
    items = payload.get("errors") if isinstance(payload, dict) else None
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def report_page(date, markdown, errors):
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

    raw_link = REPO_URL + "/blob/main/results/" + date + "_raw.json"
    body = [
        '<h1 class="page">여행 리포트</h1>',
        '<p class="lede"><a href="./index.html">← 리포트 목록</a></p>',
        '<div class="badges">' + "".join(badges) + "</div>",
        '<section class="report">',
        markdown_to_html(markdown),
        "</section>",
        '<section><h2 class="sec">원본 데이터</h2>',
        '<p class="sub">이 리포트를 만든 원본 JSON(1차 추천 + 맛집 검색 결과 + errors)입니다.</p>',
        '<p><a href="' + html.escape(raw_link, quote=True) + '" target="_blank" rel="noopener">'
        + html.escape(date) + "_raw.json 보기 →</a></p></section>",
    ]
    return render_page(date + " 여행 리포트", "".join(body))


def index_page(entries):
    body = [
        '<h1 class="page">국내 여행 추천 리포트</h1>',
        '<p class="lede">LLM(Gemini)이 추천한 지역에 지도 API(Kakao Local)로 맛집을 붙여 만든 리포트입니다.</p>',
        '<section><h2 class="sec">직접 날짜를 넣어보려면</h2>',
        '<p class="sub">이 페이지는 이미 만들어 둔 리포트를 보여주는 정적 페이지입니다. '
        "새 날짜를 입력해 실제로 생성해 보려면 아래 데모를 이용하세요. 무료 서버라 "
        "첫 접속 시 깨어나는 데 50초 안팎 걸릴 수 있습니다.</p>",
        '<p><a href="' + LIVE_URL + '" target="_blank" rel="noopener">'
        "실행 데모 열기 →</a></p></section>",
        '<section><h2 class="sec">생성된 리포트</h2>',
        '<p class="sub">날짜를 누르면 리포트가 열립니다.</p><ul>',
    ]
    for date, cities, errors in entries:
        label = ", ".join(cities) if cities else "지역 정보 없음"
        note = "" if not errors else ' <span class="badge warn">오류 ' + str(len(errors)) + "건 기록</span>"
        body.append(
            '<li><a href="./report-' + html.escape(date, quote=True) + '.html">'
            + html.escape(date) + "</a> — " + html.escape(label) + note + "</li>"
        )
    body.append("</ul></section>")
    body += [
        '<section><h2 class="sec">직접 내려받아 실행하려면</h2>',
        '<p class="sub">제한 없이 실행하려면 저장소를 내려받아 사용하세요.</p>',
        "<pre>git clone " + REPO_URL + ".git\n"
        "cd hjj-A-1-2\n"
        "pip install -r requirements.txt\n"
        'python travel_planner.py --date "2026-09-19"   # CLI\n'
        "python web.py --mock                          # 웹 UI (키 없이 확인)</pre>",
        '<p><a href="' + REPO_URL + '" target="_blank" rel="noopener">GitHub 저장소 보기 →</a></p>',
        "</section>",
    ]
    return render_page("국내 여행 추천 리포트", "".join(body))


def main():
    dates = collect_dates()
    if not dates:
        print("results/ 에 리포트가 없습니다.", file=sys.stderr)
        return 1

    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    entries = []
    for date in dates:
        markdown = (Path(RESULTS_DIR) / (date + "_travel_plan.md")).read_text(encoding="utf-8")
        errors = read_errors(date)
        out = DOCS_DIR / ("report-" + date + ".html")
        out.write_text(report_page(date, markdown, errors), encoding="utf-8")
        print("생성: " + str(out))

        raw = Path(RESULTS_DIR) / (date + "_raw.json")
        cities = []
        if raw.exists():
            try:
                payload = json.loads(raw.read_text(encoding="utf-8"))
                cities = [
                    c.get("city", "")
                    for c in payload.get("recommendation", {}).get("recommended_cities", [])
                    if isinstance(c, dict)
                ]
            except (ValueError, OSError, AttributeError):
                cities = []
        entries.append((date, cities, errors))

    index = DOCS_DIR / "index.html"
    index.write_text(index_page(entries), encoding="utf-8")
    print("생성: " + str(index))
    print("\n총 " + str(len(dates)) + "개 리포트를 docs/ 에 정적 페이지로 만들었습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
