"""axima-ops-retry 测试."""
from __future__ import annotations
import os, sys, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from retry import Backoff, CircuitBreaker, RetryPolicy, retry


def test_backoff_exponential():
    b = Backoff(base=0.1, factor=2.0, max_delay=1.0)
    assert b.delays(4) == [0.1, 0.2, 0.4, 0.8]


def test_backoff_jitter_reproducible():
    a = Backoff(base=1.0, factor=1.0, jitter=0.5, seed=7).delays(3)
    b = Backoff(base=1.0, factor=1.0, jitter=0.5, seed=7).delays(3)
    assert a == b and all(0.5 <= d <= 1.5 for d in a)


def test_retry_success_after_failures():
    calls = []
    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise ValueError("temp")
        return "ok"
    slept = []
    r = retry(flaky, RetryPolicy(attempts=4, base_delay=0.01), sleep=slept.append)
    assert r.ok and r.value == "ok" and r.attempts == 3 and len(slept) == 2


def test_retry_exhausted():
    r = retry(lambda: 1 / 0, RetryPolicy(attempts=3, base_delay=0), sleep=lambda _: None)
    assert not r.ok and r.attempts == 3 and len(r.errors) == 3


def test_circuit_breaker_states():
    now = [0.0]
    cb = CircuitBreaker(threshold=2, cooldown=10.0, clock=lambda: now[0])
    assert cb.state == "closed"
    try: cb.call(lambda: 1 / 0)
    except ZeroDivisionError: pass
    try: cb.call(lambda: 1 / 0)
    except ZeroDivisionError: pass
    assert cb.state == "open" and not cb.allow()
    now[0] = 11.0
    assert cb.allow() and cb.state == "half_open"
    assert cb.call(lambda: 42) == 42 and cb.state == "closed"


def test_circuit_half_open_refail():
    now = [0.0]
    cb = CircuitBreaker(threshold=1, cooldown=5.0, clock=lambda: now[0])
    try: cb.call(lambda: 1 / 0)
    except ZeroDivisionError: pass
    now[0] = 6.0
    assert cb.allow() and cb.state == "half_open"
    try: cb.call(lambda: 1 / 0)
    except ZeroDivisionError: pass
    assert cb.state == "open"


def main():
    tests = [test_backoff_exponential, test_backoff_jitter_reproducible,
             test_retry_success_after_failures, test_retry_exhausted,
             test_circuit_breaker_states, test_circuit_half_open_refail]
    fails = 0
    for fn in tests:
        try: fn(); print(f"[PASS] {fn.__name__}")
        except Exception: fails += 1; print(f"[FAIL] {fn.__name__}"); traceback.print_exc()
    if fails: print(f"[FAIL] axima-ops-retry: {fails} failed"); return 1
    print("[PASS] axima-ops-retry all tests passed")
    return 0


if __name__ == "__main__": raise SystemExit(main())
