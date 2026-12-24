"""重试、退避与熔断 / Retry, backoff and circuit breaker.

真实调用任意函数，支持指数退避 + 抖动 + 可注入时钟/睡眠（测试用），
以及三态熔断（closed/open/half_open）。纯标准库、确定性可测。
Call any function with exponential backoff + jitter and a three-state circuit
breaker (closed/open/half_open). Injectable clock/sleep for deterministic tests.

标准库实现，零重依赖 / Standard library only, no heavy deps.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Any, Callable, List, Optional, Tuple, Type

_EXCEPTIONS = (Exception,)


@dataclass
class RetryPolicy:
    """重试策略 / Retry policy."""

    attempts: int = 3  # 总尝试次数（含首次）
    base_delay: float = 0.1  # 初始退避秒
    factor: float = 2.0  # 指数因子
    max_delay: float = 30.0  # 退避上限
    jitter: float = 0.0  # 抖动比例 [0,1]
    exceptions: Tuple[Type[BaseException], ...] = _EXCEPTIONS
    seed: Optional[int] = None


class Backoff:
    """指数退避序列生成器 / Exponential backoff sequence."""

    def __init__(self, base: float = 0.1, factor: float = 2.0,
                 max_delay: float = 30.0, jitter: float = 0.0, seed: Optional[int] = None) -> None:
        self.base, self.factor, self.max_delay, self.jitter = base, factor, max_delay, jitter
        self._rng = random.Random(seed)
        self._n = 0

    def next(self) -> float:
        d = min(self.base * (self.factor ** self._n), self.max_delay)
        self._n += 1
        if self.jitter > 0:
            d *= 1 + self._rng.uniform(-self.jitter, self.jitter)
        return max(0.0, d)

    def delays(self, count: int) -> List[float]:
        return [self.next() for _ in range(count)]


@dataclass
class RetryResult:
    """重试结果 / Retry outcome."""

    ok: bool
    value: Any = None
    attempts: int = 0
    delays: List[float] = None  # type: ignore
    errors: List[str] = None  # type: ignore

    def __post_init__(self) -> None:
        if self.delays is None:
            self.delays = []
        if self.errors is None:
            self.errors = []

    def to_dict(self) -> Dict[str, Any]:
        return {"ok": self.ok, "value": self.value, "attempts": self.attempts,
                "delays": self.delays, "errors": self.errors}


def retry(fn: Callable[[], Any], policy: Optional[RetryPolicy] = None,
          sleep: Callable[[float], None] = time.sleep,
          on_retry: Optional[Callable[[int, Exception, float], None]] = None) -> RetryResult:
    """按策略重试函数；sleep 可注入以便测试 / Retry fn per policy."""
    policy = policy or RetryPolicy()
    if policy.attempts < 1:
        raise ValueError("attempts >= 1")
    bo = Backoff(policy.base_delay, policy.factor, policy.max_delay, policy.jitter, policy.seed)
    delays: List[float] = []
    errors: List[str] = []
    for i in range(policy.attempts):
        try:
            return RetryResult(True, fn(), i + 1, delays, errors)
        except policy.exceptions as exc:
            errors.append(f"{type(exc).__name__}: {exc}")
            if i == policy.attempts - 1:
                break
            d = bo.next()
            delays.append(d)
            if on_retry:
                on_retry(i + 1, exc, d)
            sleep(d)
    return RetryResult(False, None, policy.attempts, delays, errors)


class CircuitBreaker:
    """三态熔断器 / Three-state circuit breaker.

    closed -> (连续失败 >= threshold) -> open -> (冷却 cooldown 秒) -> half_open
    half_open 成功 -> closed；再失败 -> open。
    """

    def __init__(self, threshold: int = 3, cooldown: float = 30.0,
                 clock: Callable[[], float] = time.time) -> None:
        self.threshold = threshold
        self.cooldown = cooldown
        self._clock = clock
        self.state = "closed"
        self.failures = 0
        self._opened_at = 0.0
        self._half_open = False

    def _maybe_reset(self) -> None:
        if self.state == "open" and (self._clock() - self._opened_at) >= self.cooldown:
            self.state = "half_open"
            self._half_open = True

    def allow(self) -> bool:
        self._maybe_reset()
        return self.state != "open"

    def call(self, fn: Callable[[], Any]) -> Any:
        """经熔断保护调用；熔断打开时抛 RuntimeError / Call with breaker protection."""
        if not self.allow():
            raise RuntimeError("circuit open")
        try:
            val = fn()
        except Exception:
            self._on_fail()
            raise
        self._on_success()
        return val

    def _on_success(self) -> None:
        self.failures = 0
        self.state = "closed"
        self._half_open = False

    def _on_fail(self) -> None:
        if self._half_open:
            self.state = "open"
            self._opened_at = self._clock()
            self._half_open = False
            self.failures += 1
            return
        self.failures += 1
        if self.failures >= self.threshold:
            self.state = "open"
            self._opened_at = self._clock()

    def to_dict(self) -> Dict[str, Any]:
        return {"state": self.state, "failures": self.failures}
