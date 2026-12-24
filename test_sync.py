"""axima-ops-sync 测试."""
from __future__ import annotations
import os, sys, tempfile, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sync import file_sha256, plan_sync, sync_dirs


def test_file_sha256():
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "a")
        open(p, "wb").write(b"hello")
        assert file_sha256(p) == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"


def test_plan_copy_update_delete():
    with tempfile.TemporaryDirectory() as s, tempfile.TemporaryDirectory() as d:
        open(os.path.join(s, "new.txt"), "w").write("new")
        open(os.path.join(s, "same.txt"), "w").write("same")
        open(os.path.join(s, "chg.txt"), "w").write("v2")
        open(os.path.join(d, "same.txt"), "w").write("same")
        open(os.path.join(d, "chg.txt"), "w").write("v1")
        open(os.path.join(d, "extra.txt"), "w").write("extra")
        plan = plan_sync(s, d, delete_extras=True)
        assert plan.copy == ["new.txt"] and plan.update == ["chg.txt"]
        assert plan.delete == ["extra.txt"] and plan.same == ["same.txt"]
        assert plan.changes == 3


def test_apply_and_verify():
    with tempfile.TemporaryDirectory() as s, tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(s, "sub"))
        open(os.path.join(s, "sub", "a.txt"), "w").write("hello")
        open(os.path.join(s, "b.txt"), "w").write("world")
        res = sync_dirs(s, d, apply=True)
        assert res["applied"] and res["verified"]
        assert open(os.path.join(d, "sub", "a.txt")).read() == "hello"
        assert plan_sync(s, d).changes == 0


def test_dry_run_no_change():
    with tempfile.TemporaryDirectory() as s, tempfile.TemporaryDirectory() as d:
        open(os.path.join(s, "a.txt"), "w").write("x")
        res = sync_dirs(s, d, apply=False)
        assert not res["applied"] and res["plan"]["copy"] == ["a.txt"]
        assert os.listdir(d) == []


def test_apply_with_delete():
    with tempfile.TemporaryDirectory() as s, tempfile.TemporaryDirectory() as d:
        open(os.path.join(s, "keep.txt"), "w").write("k")
        open(os.path.join(d, "old.txt"), "w").write("o")
        res = sync_dirs(s, d, delete_extras=True, apply=True)
        assert res["verified"] and os.listdir(d) == ["keep.txt"]


def main():
    tests = [test_file_sha256, test_plan_copy_update_delete, test_apply_and_verify,
             test_dry_run_no_change, test_apply_with_delete]
    fails = 0
    for fn in tests:
        try: fn(); print(f"[PASS] {fn.__name__}")
        except Exception: fails += 1; print(f"[FAIL] {fn.__name__}"); traceback.print_exc()
    if fails: print(f"[FAIL] axima-ops-sync: {fails} failed"); return 1
    print("[PASS] axima-ops-sync all tests passed")
    return 0


if __name__ == "__main__": raise SystemExit(main())
