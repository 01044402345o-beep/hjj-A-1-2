"""API 키를 환경변수 또는 .env에서 읽어온다. HTTP를 알지 못한다."""

import os

from dotenv import load_dotenv

GEMINI_ENV_NAME = "GEMINI_API_KEY"
KAKAO_ENV_NAME = "KAKAO_REST_API_KEY"


class MissingKeyError(Exception):
    """필수 API 키가 설정되지 않았을 때 발생한다."""

    def __init__(self, missing):
        self.missing = missing
        super().__init__(f"missing API keys: {', '.join(missing)}")


def load_keys(env=None):
    """API 키를 읽어 {"gemini": ..., "kakao": ...}로 돌려준다.

    env가 None이면 .env를 로드한 뒤 os.environ을 사용한다.
    키가 없거나 공백뿐이면 MissingKeyError를 발생시킨다.
    """
    if env is None:
        load_dotenv()
        env = os.environ

    values = {}
    missing = []
    for label, name in (("gemini", GEMINI_ENV_NAME), ("kakao", KAKAO_ENV_NAME)):
        value = (env.get(name) or "").strip()
        if not value:
            missing.append(name)
        else:
            values[label] = value

    if missing:
        raise MissingKeyError(missing)
    return values


def format_setup_guide(missing):
    """키 설정 방법 안내문을 만든다. 실제 키 값은 포함하지 않는다."""
    lines = [
        "다음 환경변수가 설정되지 않았습니다: " + ", ".join(missing),
        "",
        "설정 방법 1) 프로젝트 루트에 .env 파일을 만들고 아래 형식으로 값을 채웁니다.",
    ]
    lines += [f"    {name}=YOUR_KEY" for name in missing]
    lines += [
        "",
        "설정 방법 2) 현재 터미널 세션에만 적용하려면:",
        "  Windows PowerShell:",
    ]
    lines += [f'    $env:{name}="YOUR_KEY"' for name in missing]
    lines += ["  macOS / Linux:"]
    lines += [f'    export {name}="YOUR_KEY"' for name in missing]
    lines += [
        "",
        "키 발급: Gemini는 https://aistudio.google.com/apikey ,",
        "         Kakao는 https://developers.kakao.com 에서 REST API 키를 발급받습니다.",
        ".env 파일은 .gitignore에 포함되어 있으므로 커밋되지 않습니다.",
    ]
    return "\n".join(lines)
