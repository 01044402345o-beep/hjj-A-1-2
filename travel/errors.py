"""실행 중 발생한 오류를 수집하고 분류한다. 다른 모듈에 의존하지 않는다."""


def classify_http_error(status):
    """HTTP 상태 코드를 오류 유형 문자열로 매핑한다.

    지도 API와 LLM API가 같은 기준으로 오류를 분류하도록 여기에 둔다.
    """
    if status in (401, 403):
        return "AUTH_ERROR"
    if status == 429:
        return "QUOTA_ERROR"
    if 500 <= status < 600:
        return "SERVER_ERROR"
    return "HTTP_ERROR"


class ErrorCollector:
    """오류를 {step, type, message} 형태로 순서대로 모은다."""

    def __init__(self):
        self._items = []

    def add(self, step, type_, message):
        """오류 하나를 기록한다.

        step: config / llm_recommend / place_search / llm_report
        type_: MISSING_KEY / PARSE_ERROR / AUTH_ERROR / QUOTA_ERROR /
               SERVER_ERROR / NETWORK_ERROR / EMPTY_RESULT / REPORT_ERROR
        """
        self._items.append({"step": step, "type": type_, "message": str(message)})

    def to_list(self):
        """수집한 오류 목록의 복사본을 돌려준다."""
        return list(self._items)

    def is_empty(self):
        return len(self._items) == 0
