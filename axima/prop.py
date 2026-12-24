"""属性测试 / 不变量引擎 / Property-based invariant testing.

对函数生成样本并检查不变量（如交换律、幂等律、roundtrip），失败时给出
可复现的反例。纯标准库、确定性 seed，做全系列质量地基。
Generate samples and check invariants (commutativity, idempotence, roundtrip),
returning a reproducible counterexample on failure. Standard library only.

标准库实现，零重依赖 / Standard library only, no heavy deps.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence


@dataclass
class Counterexample:
    """一个反例 / A counterexample."""

    args: tuple
    expected: Any
    actual: Any

    def to_dict(self) -> Dict[str, Any]:
        return {"args": list(self.args), "expected": self.expected, "actual": self.actual}


@dataclass
class Property:
    """一条属性 / A property."""

    name: str
    predicate: Callable[..., bool]

    def check(self, *args: Any) -> bool:
        return bool(self.predicate(*args))


class ForAll:
    """样本生成器 / Sample generator."""

    def __init__(self, *generators: Callable[[random.Random], Any], seed: int = 42) -> None:
        self.generators = generators
        self.seed = seed

    def samples(self, count: int) -> List[tuple]:
        rng = random.Random(self.seed)
        return [tuple(g(rng) for g in self.generators) for _ in range(count)]


def ints(lo: int = -100, hi: int = 100) -> Callable[[random.Random], int]:
    return lambda rng: rng.randint(lo, hi)


def strings(alphabet: str = "abc中文", lo: int = 0, hi: int = 8) -> Callable[[random.Random], str]:
    def gen(rng: random.Random) -> str:
        return "".join(rng.choice(alphabet) for _ in range(rng.randint(lo, hi)))
    return gen


def check_property(prop: Property, forall: ForAll, count: int = 100) -> Optional[Counterexample]:
    """运行属性检查；返回首个反例或 None / Run property; return first counterexample or None."""
    for args in forall.samples(count):
        if not prop.check(*args):
            return Counterexample(args, True, False)
    return None


def commutativity(fn: Callable[[Any, Any], Any], forall: ForAll, count: int = 100) -> Optional[Counterexample]:
    """检查交换律 f(a,b) == f(b,a) / Check commutativity."""
    p = Property("commutativity", lambda a, b: fn(a, b) == fn(b, a))
    return check_property(p, forall, count)


def associativity(fn: Callable[[Any, Any], Any], forall: ForAll, count: int = 100) -> Optional[Counterexample]:
    """检查结合律 f(f(a,b),c) == f(a,f(b,c)) / Check associativity."""
    p = Property("associativity", lambda a, b, c: fn(fn(a, b), c) == fn(a, fn(b, c)))
    return check_property(p, forall, count)


def idempotence(fn: Callable[[Any], Any], forall: ForAll, count: int = 100) -> Optional[Counterexample]:
    """检查幂等律 f(f(x)) == f(x) / Check idempotence."""
    p = Property("idempotence", lambda x: fn(fn(x)) == fn(x))
    return check_property(p, forall, count)


def roundtrip(encode: Callable[[Any], Any], decode: Callable[[Any], Any],
              forall: ForAll, count: int = 100) -> Optional[Counterexample]:
    """检查编解码可逆 decode(encode(x)) == x / Check inverse property."""
    p = Property("roundtrip", lambda x: decode(encode(x)) == x)
    return check_property(p, forall, count)
