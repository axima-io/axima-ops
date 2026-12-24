"""axima-ops-rotate 测试."""
from __future__ import annotations
import gzip, os, sys, tempfile, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rotate import RotatePolicy, archive_list, prune_archives, rotate_file


def test_rotate_by_size():
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "app.log")
        open(p, "w").write("x" * 100)
        rep = rotate_file(p, RotatePolicy(max_bytes=50, backups=3, compress=True))
        assert rep.rotated and "size" in rep.reason
        assert os.path.getsize(p) == 0
        arcs = archive_list(p, True)
        assert len(arcs) == 1
        assert gzip.open(arcs[0], "rt").read() == "x" * 100


def test_rotate_by_lines():
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "app.log")
        open(p, "w").write("line\n" * 10)
        rep = rotate_file(p, RotatePolicy(max_lines=5, compress=False))
        assert rep.rotated and "lines" in rep.reason
        assert len(archive_list(p, False)) == 1


def test_no_rotate_below_threshold():
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "app.log")
        open(p, "w").write("small")
        rep = rotate_file(p, RotatePolicy(max_bytes=1000))
        assert not rep.rotated and open(p).read() == "small"


def test_rollover_and_retention():
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "app.log")
        pol = RotatePolicy(max_bytes=10, backups=2, compress=False)
        for i in range(4):
            open(p, "w").write(f"data{i}" * 3)
            rotate_file(p, pol)
        arcs = archive_list(p, False)
        assert len(arcs) <= 2  # 保留策略生效


def test_dry_run():
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "app.log")
        open(p, "w").write("x" * 100)
        rep = rotate_file(p, RotatePolicy(max_bytes=10), dry_run=True)
        assert rep.rotated and archive_list(p, True) == []
        assert open(p).read() == "x" * 100


def main():
    tests = [test_rotate_by_size, test_rotate_by_lines, test_no_rotate_below_threshold,
             test_rollover_and_retention, test_dry_run]
    fails = 0
    for fn in tests:
        try: fn(); print(f"[PASS] {fn.__name__}")
        except Exception: fails += 1; print(f"[FAIL] {fn.__name__}"); traceback.print_exc()
    if fails: print(f"[FAIL] axima-ops-rotate: {fails} failed"); return 1
    print("[PASS] axima-ops-rotate all tests passed")
    return 0


if __name__ == "__main__": raise SystemExit(main())
