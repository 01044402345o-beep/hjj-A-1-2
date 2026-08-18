"""리포트 마크다운을 HTML로 옮기고 페이지 껍데기를 씌운다.

웹 UI 전용 표현 계층이다. HTTP도 파일 입출력도 알지 못한다. 리포트가 쓰는
마크다운 부분집합(헤딩, 인용, 표, 목록, 굵게, 링크, 인라인 코드)만 다룬다.
"""

import html
import re

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
_CODE_RE = re.compile(r"`([^`]+)`")

# 링크 스킴을 제한한다. 리포트 본문은 LLM 응답에서 오므로 신뢰할 수 없는 입력이다.
_SAFE_SCHEME_RE = re.compile(r"^(https?://|/|#)")


def _inline(text):
    """인라인 마크업을 변환한다. 원문은 항상 먼저 이스케이프한다."""
    out = html.escape(text)

    def link(match):
        label, url = match.group(1), html.unescape(match.group(2))
        if not _SAFE_SCHEME_RE.match(url):
            return label
        return f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">{label}</a>'

    out = _LINK_RE.sub(link, out)
    out = _BOLD_RE.sub(r"<strong>\1</strong>", out)
    out = _CODE_RE.sub(r"<code>\1</code>", out)
    return out


def _table(rows):
    """마크다운 표 행 목록을 <table>로 바꾼다. 두 번째 줄(구분선)은 버린다."""
    head, body = rows[0], rows[2:]
    parts = ["<div class='table-wrap'><table><thead><tr>"]
    parts += [f"<th>{_inline(c)}</th>" for c in head]
    parts.append("</tr></thead><tbody>")
    for row in body:
        parts.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in row) + "</tr>")
    parts.append("</tbody></table></div>")
    return "".join(parts)


def _split_row(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def markdown_to_html(markdown):
    """리포트 마크다운을 HTML 조각으로 변환한다."""
    if not isinstance(markdown, str):
        return ""

    lines = markdown.split("\n")
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]

        if not line.strip():
            i += 1
            continue

        heading = _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            out.append(f"<h{level}>{_inline(heading.group(2))}</h{level}>")
            i += 1
            continue

        if line.startswith(">"):
            out.append(f"<blockquote>{_inline(line.lstrip('> '))}</blockquote>")
            i += 1
            continue

        if line.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                rows.append(_split_row(lines[i]))
                i += 1
            if len(rows) >= 2:
                out.append(_table(rows))
            else:
                out.append(f"<p>{_inline(rows[0][0] if rows else '')}</p>")
            continue

        if line.lstrip().startswith("- "):
            items = []
            while i < len(lines) and lines[i].lstrip().startswith("- "):
                items.append(f"<li>{_inline(lines[i].lstrip()[2:])}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue

        out.append(f"<p>{_inline(line)}</p>")
        i += 1

    return "\n".join(out)


STYLE = """
:root { --bg:#faf9f7; --fg:#1f1d1b; --muted:#6b6560; --line:#e3ded7; --card:#fff;
        --accent:#8a5a2b; --warn:#a1521a; --err:#b3261e; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#171513; --fg:#eeeae5; --muted:#a49c93; --line:#332f2b; --card:#201d1a;
          --accent:#d9a15f; --warn:#e0a06a; --err:#f2b8b5; }
}
* { box-sizing:border-box }
body { margin:0; background:var(--bg); color:var(--fg);
       font:16px/1.7 "Segoe UI","Malgun Gothic",system-ui,sans-serif; }
.wrap { max-width:860px; margin:0 auto; padding:40px 20px 80px }
h1.page { font-size:1.5rem; margin:0 0 4px }
p.lede { color:var(--muted); margin:0 0 28px }
section { background:var(--card); border:1px solid var(--line); border-radius:12px;
          padding:22px 26px; margin-bottom:22px }
h2.sec { margin:0 0 4px; font-size:1.02rem }
p.sub { margin:0 0 16px; color:var(--muted); font-size:.87rem }
form { display:flex; flex-wrap:wrap; gap:12px; align-items:center }
input[type=date] { font:inherit; padding:8px 10px; border:1px solid var(--line);
                   border-radius:8px; background:var(--bg); color:var(--fg) }
button { font:inherit; padding:9px 18px; border:0; border-radius:8px;
         background:var(--accent); color:#fff; cursor:pointer }
button:hover { filter:brightness(1.08) }
label.check { color:var(--muted); font-size:.9rem; display:flex; align-items:center; gap:6px }
.badges { display:flex; flex-wrap:wrap; gap:8px; margin:0 0 22px }
.badge { font-size:.8rem; border:1px solid var(--line); border-radius:999px;
         padding:4px 12px; color:var(--muted); background:var(--card) }
.badge.warn { color:var(--warn); border-color:var(--warn) }
.error { color:var(--err); margin:12px 0 0; font-size:.92rem }
.report h1 { font-size:1.3rem; border-bottom:1px solid var(--line); padding-bottom:10px }
.report h2 { font-size:1.06rem; margin-top:30px }
.report h3 { font-size:1rem; margin-top:24px; color:var(--accent) }
blockquote { margin:0; padding:8px 14px; border-left:3px solid var(--accent); color:var(--muted) }
.table-wrap { overflow-x:auto }
table { border-collapse:collapse; width:100%; font-size:.88rem; margin:10px 0 }
th,td { border:1px solid var(--line); padding:8px 10px; text-align:left; vertical-align:top }
th { background:color-mix(in srgb, var(--line) 40%, transparent) }
a { color:var(--accent) }
code { background:color-mix(in srgb, var(--line) 50%, transparent);
       padding:1px 5px; border-radius:4px; font-size:.85em }
pre { background:color-mix(in srgb, var(--line) 35%, transparent); padding:14px;
      border-radius:8px; overflow-x:auto; font-size:.82rem; line-height:1.5; margin:0 }
details summary { cursor:pointer; color:var(--muted); font-size:.9rem }
details[open] summary { margin-bottom:10px }
"""


def render_page(title, body):
    """공통 페이지 껍데기. body는 이미 안전한 HTML이어야 한다."""
    return (
        "<!doctype html>\n"
        '<html lang="ko"><head><meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f"<title>{html.escape(title)}</title>\n"
        f"<style>{STYLE}</style></head>\n"
        f'<body><div class="wrap">{body}</div></body></html>'
    )
