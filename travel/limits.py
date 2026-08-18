# -*- coding: utf-8 -*-
"""공개 배포 시 API 사용량을 제한한다. HTTP도 파일 입출력도 알지 못한다.

로컬 실행에서는 쓰이지 않는다. 공개 주소에 올라간 웹 UI가 외부 요청으로
LLM/지도 API를 무제한 호출해 키 소유자의 쿼터를 소모하는 것을 막는다.
"""

import threading
from datetime import datetime


class DailyLimiter:
    """하루 단위로 허용 횟수를 세는 카운터. 날짜가 바뀌면 자동으로 초기화된다.

    프로세스 메모리에만 기록하므로 서버가 재시작되면 카운터도 초기화된다.
    무료 호스팅의 콜드 스타트를 감안한 의도적인 단순화이며, 목적은 완벽한
    차단이 아니라 실수나 가벼운 남용으로 쿼터가 소진되는 것을 막는 것이다.
    """

    def __init__(self, max_per_day, clock=None):
        if max_per_day < 0:
            raise ValueError("max_per_day는 0 이상이어야 합니다")
        self.max_per_day = max_per_day
        self._clock = clock or (lambda: datetime.now().strftime("%Y-%m-%d"))
        self._day = None
        self._used = 0
        self._lock = threading.Lock()

    def _sync(self):
        """날짜가 바뀌었으면 카운터를 초기화한다. 호출자가 락을 잡고 있어야 한다."""
        today = self._clock()
        if today != self._day:
            self._day = today
            self._used = 0

    def remaining(self):
        """오늘 남은 횟수."""
        with self._lock:
            self._sync()
            return max(0, self.max_per_day - self._used)

    def consume(self):
        """한 번 사용한다. 한도가 남아 있으면 True, 소진되었으면 False."""
        with self._lock:
            self._sync()
            if self._used >= self.max_per_day:
                return False
            self._used += 1
            return True
