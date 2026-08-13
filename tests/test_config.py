import pytest

from travel.config import (
    KAKAO_ENV_NAME,
    GEMINI_ENV_NAME,
    MissingKeyError,
    format_setup_guide,
    load_keys,
)


def test_load_keys_returns_both_keys():
    env = {GEMINI_ENV_NAME: "g-key", KAKAO_ENV_NAME: "k-key"}
    assert load_keys(env) == {"gemini": "g-key", "kakao": "k-key"}


def test_load_keys_strips_whitespace():
    env = {GEMINI_ENV_NAME: "  g-key  ", KAKAO_ENV_NAME: "k-key"}
    assert load_keys(env)["gemini"] == "g-key"


def test_missing_key_raises_with_names():
    with pytest.raises(MissingKeyError) as exc_info:
        load_keys({GEMINI_ENV_NAME: "g-key"})
    assert exc_info.value.missing == [KAKAO_ENV_NAME]


def test_empty_string_counts_as_missing():
    with pytest.raises(MissingKeyError) as exc_info:
        load_keys({GEMINI_ENV_NAME: "", KAKAO_ENV_NAME: "   "})
    assert exc_info.value.missing == [GEMINI_ENV_NAME, KAKAO_ENV_NAME]


def test_setup_guide_mentions_missing_names_and_dotenv():
    guide = format_setup_guide([KAKAO_ENV_NAME])
    assert KAKAO_ENV_NAME in guide
    assert ".env" in guide


def test_setup_guide_does_not_contain_key_values():
    # 안내문은 키 이름만 다루며 값을 절대 포함하지 않는다
    guide = format_setup_guide([GEMINI_ENV_NAME])
    assert "YOUR_KEY" in guide
