# -*- coding: utf-8 -*-
from travel.render import markdown_to_html, render_page


def test_heading_becomes_h_tag():
    assert "<h2>추천 지역</h2>" in markdown_to_html("## 추천 지역")


def test_table_becomes_table_rows():
    md = "\n".join(
        [
            "| 이름 | 주소 |",
            "| --- | --- |",
            "| 흑돼지집 | 제주시 중앙로 |",
        ]
    )
    html = markdown_to_html(md)
    assert "<th>이름</th>" in html
    assert "<td>흑돼지집</td>" in html
    assert "| ---" not in html


def test_bullet_list_becomes_ul():
    html = markdown_to_html("- 탐라문화제\n- 올레축제")
    assert html.count("<li>") == 2
    assert "<ul>" in html


def test_link_and_bold_are_converted():
    html = markdown_to_html("**맛집** [바로가기](http://x.test/1)")
    assert "<strong>맛집</strong>" in html
    assert '<a href="http://x.test/1"' in html


def test_html_in_markdown_is_escaped():
    html = markdown_to_html("<script>alert(1)</script>")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_render_page_includes_title_and_body():
    page = render_page("리포트 제목", "<p>본문</p>")
    assert page.startswith("<!doctype html>")
    assert "<title>리포트 제목</title>" in page
    assert "<p>본문</p>" in page
