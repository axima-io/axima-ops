"""axima-ops-prop 算法测试."""
from __future__ import annotations
import os, sys, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from prop import (ForAll, Property, associativity, check_property,
                  commutativity, idempotence, ints, roundtrip, strings)


def test_commutativity_add():
    gen = ForAll(ints(), ints(), seed=1)
    assert commutativity(lambda a, b: a + b, gen, 50) is None


def test_commutativity_fails_concat():
    gen = ForAll(strings("ab", 1, 3), strings("ab", 1, 3), seed=1)
    ce = commutativity(lambda a, b: a + b, gen, 50)
    assert ce is not None and len(ce.args) == 2


def test_associativity():
    gen = ForAll(ints(), ints(), ints(), seed=2)
    assert associativity(lambda a, b: a + b, gen, 50) is None
    assert associativity(lambda a, b: a - b, gen, 50) is not None


def test_idempotence():
    gen = ForAll(ints(), seed=3)
    assert idempotence(abs, gen, 50) is None
    assert idempotence(lambda x: x + 1, gen, 50) is not None


def test_roundtrip():
    gen = ForAll(strings("abc中文", 0, 6), seed=4)
    assert roundtrip(lambda s: list(s), lambda xs: "".join(xs), gen, 50) is None
    assert roundtrip(lambda s: s.upper(), lambda s: s, gen, 50) is not None


def test_custom_property():
    gen = ForAll(ints(0, 100), seed=5)
    p = Property("non_negative", lambda x: x >= 0)
    assert check_property(p, gen, 50) is None


def test_reproducible_counterexamples():
    gen = ForAll(ints(), ints(), seed=7)
    a = commutativity(lambda x, y: x - y, gen, 30)
    b = commutativity(lambda x, y: x - y, gen, 30)
    assert a is not None and a.to_dict() == b.to_dict()


def main():
    tests = [test_commutativity_add, test_commutativity_fails_concat,
             test_associativity, test_idempotence, test_roundtrip,
             test_custom_property, test_reproducible_counterexamples]
    fails = 0
    for fn in tests:
        try: fn(); print(f"[PASS] {fn.__name__}")
        except Exception: fails += 1; print(f"[FAIL] {fn.__name__}"); traceback.print_exc()
    if fails: print(f"[FAIL] axima-ops-prop: {fails} failed"); return 1
    print("[PASS] axima-ops-prop all tests passed")
    return 0


if __name__ == "__main__": raise SystemExit(main())
