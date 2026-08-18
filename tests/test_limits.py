# -*- coding: utf-8 -*-
"""DailyLimiter 동작 검증."""

import threading

import pytest

from travel.limits import DailyLimiter


def test_한도_안에서는_허용한다():
    limiter = DailyLimiter(3, clock=lambda: "2026-08-18")
    assert [limiter.consume() for _ in range(3)] == [True, True, True]


def test_한도를_넘으면_거부한다():
    limiter = DailyLimiter(2, clock=lambda: "2026-08-18")
    limiter.consume()
    limiter.consume()
    assert limiter.consume() is False
    assert limiter.remaining() == 0


def test_날짜가_바뀌면_초기화된다():
    day = {"value": "2026-08-18"}
    limiter = DailyLimiter(1, clock=lambda: day["value"])
    assert limiter.consume() is True
    assert limiter.consume() is False

    day["value"] = "2026-08-19"
    assert limiter.remaining() == 1
    assert limiter.consume() is True


def test_remaining은_소비에_따라_줄어든다():
    limiter = DailyLimiter(5, clock=lambda: "2026-08-18")
    assert limiter.remaining() == 5
    limiter.consume()
    assert limiter.remaining() == 4


def test_한도가_0이면_아무것도_허용하지_않는다():
    limiter = DailyLimiter(0, clock=lambda: "2026-08-18")
    assert limiter.consume() is False
    assert limiter.remaining() == 0


def test_음수_한도는_거부한다():
    with pytest.raises(ValueError):
        DailyLimiter(-1)


def test_동시_요청에도_한도를_넘지_않는다():
    limiter = DailyLimiter(10, clock=lambda: "2026-08-18")
    granted = []
    lock = threading.Lock()

    def worker():
        ok = limiter.consume()
        with lock:
            granted.append(ok)

    threads = [threading.Thread(target=worker) for _ in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert granted.count(True) == 10
    assert granted.count(False) == 40
