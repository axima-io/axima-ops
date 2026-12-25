"""axima-ops 统一 CLI / MCP 插件：5 个运维命令。

由 axima-ops-config / rotate / retry / sync / prop 合并而来。
Each command still operates on real files/commands (no demo stubs).
"""

from __future__ import annotations
import argparse, importlib, json, subprocess, sys, time
from config import ConfigRule, load_config, check_config
from rotate import RotatePolicy, rotate_file, archive_list
from retry import Backoff, RetryPolicy, retry
from sync import sync_dirs
from prop import ForAll, ints, commutativity, associativity, idempotence


def _cmd_config(args):
    extra = list(args.extra)
    if not extra:
        print("usage: ops-config-check <config-file> [rules.json]")
        return 2
    cfg = load_config(extra[0])
    rules = [ConfigRule.from_dict(r) for r in json.load(open(extra[1], encoding="utf-8"))] if len(extra) > 1 else []
    v = check_config(cfg, rules)
    print(json.dumps({"file": extra[0], "keys": len(cfg), "rules": len(rules), "violations": v},
                     ensure_ascii=False, indent=2))
    return 1 if v else 0


def _cmd_rotate(args):
    extra = list(args.extra)
    if not extra:
        print("usage: ops-rotate <log-file> [--max-bytes N] [--max-lines N] [--backups N] [--no-gzip] [--dry-run]")
        return 2
    p = argparse.ArgumentParser(prog="ops-rotate")
    p.add_argument("path")
    p.add_argument("--max-bytes", type=int, default=10 * 1024 * 1024)
    p.add_argument("--max-lines", type=int, default=0)
    p.add_argument("--backups", type=int, default=5)
    p.add_argument("--no-gzip", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(extra)
    pol = RotatePolicy(a.max_bytes, a.max_lines, a.backups, not a.no_gzip)
    rep = rotate_file(a.path, pol, a.dry_run)
    print(json.dumps({**rep.to_dict(), "archives_now": archive_list(a.path, pol.compress)},
                     ensure_ascii=False, indent=2))
    return 0


def _cmd_retry(args):
    extra = list(args.extra)
    if not extra:
        print("usage: ops-retry -- <command> [--attempts N] [--base-delay S]")
        return 2
    p = argparse.ArgumentParser(prog="ops-retry")
    p.add_argument("--attempts", type=int, default=3)
    p.add_argument("--base-delay", type=float, default=0.2)
    p.add_argument("--factor", type=float, default=2.0)
    p.add_argument("--max-delay", type=float, default=10.0)
    p.add_argument("--jitter", type=float, default=0.0)
    p.add_argument("command", nargs=argparse.REMAINDER)
    a = p.parse_args(extra)
    cmd = a.command[1:] if a.command and a.command[0] == "--" else a.command
    if not cmd:
        print("no command given")
        return 2
    def run():
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"exit {r.returncode}: {r.stderr.strip()[:200]}")
        return r.stdout.strip()
    res = retry(run, RetryPolicy(a.attempts, a.base_delay, a.factor, a.max_delay, a.jitter),
                sleep=time.sleep)
    print(json.dumps(res.to_dict(), ensure_ascii=False, indent=2))
    return 0 if res.ok else 1


def _cmd_sync(args):
    extra = list(args.extra)
    if len(extra) < 2:
        print("usage: ops-sync <src> <dst> [--delete] [--apply]")
        return 2
    p = argparse.ArgumentParser(prog="ops-sync")
    p.add_argument("src"); p.add_argument("dst")
    p.add_argument("--delete", action="store_true")
    p.add_argument("--apply", action="store_true")
    a = p.parse_args(extra)
    print(json.dumps(sync_dirs(a.src, a.dst, a.delete, a.apply), ensure_ascii=False, indent=2))
    return 0


def _cmd_prop(args):
    extra = list(args.extra)
    if not extra:
        print("usage: ops-prop <module:function> [--prop commutativity|associativity|idempotence] [--n 100]")
        return 2
    p = argparse.ArgumentParser(prog="ops-prop")
    p.add_argument("target")
    p.add_argument("--prop", default="idempotence", choices=["commutativity", "associativity", "idempotence"])
    p.add_argument("--n", type=int, default=100)
    a = p.parse_args(extra)
    mod, _, attr = a.target.partition(":")
    if not attr:
        raise ValueError("use module:function")
    fn = getattr(importlib.import_module(mod), attr)
    arity = {"commutativity": 2, "associativity": 3, "idempotence": 1}[a.prop]
    check = {"commutativity": commutativity, "associativity": associativity, "idempotence": idempotence}[a.prop]
    ce = check(fn, ForAll(*([ints()] * arity), seed=1), a.n)
    print(json.dumps({"target": a.target, "property": a.prop, "samples": a.n,
                      "holds": ce is None, "counterexample": None if ce is None else ce.to_dict()},
                     ensure_ascii=False, indent=2))
    return 0 if ce is None else 1


def _cmd_egress_check(args):
    extra = list(args.extra)
    p = argparse.ArgumentParser(prog="ops-egress-check")
    p.add_argument("--url", required=True)
    p.add_argument("--method", default="GET")
    p.add_argument("--body", default="")
    p.add_argument("--policy")
    a = p.parse_args(extra)
    from egress import Policy, check_outbound
    d = check_outbound(a.method, a.url, None, a.body, Policy.load(a.policy))
    print(json.dumps(d.to_dict(), ensure_ascii=False, indent=2))
    return 0 if d.allowed else 1


def register(cli):
    C = __import__("cli").Command
    cli.register(C("ops-config-check", "Validate a real config file", _cmd_config, "axima-ops"))
    cli.register(C("ops-rotate", "Rotate a real log file", _cmd_rotate, "axima-ops"))
    cli.register(C("ops-retry", "Run a command with backoff", _cmd_retry, "axima-ops"))
    cli.register(C("ops-sync", "Incremental directory sync", _cmd_sync, "axima-ops"))
    cli.register(C("ops-prop", "Property-check a callable", _cmd_prop, "axima-ops"))
    cli.register(C("ops-egress-check", "Dry-run an outbound request through the egress guard", _cmd_egress_check, "axima-ops"))


CMDS = {"ops-config-check": _cmd_config, "ops-rotate": _cmd_rotate,
        "ops-retry": _cmd_retry, "ops-sync": _cmd_sync, "ops-prop": _cmd_prop,
        "ops-egress-check": _cmd_egress_check}


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0] not in CMDS:
        print("usage: cli.py {" + "|".join(CMDS) + "} [args...]")
        return 2
    return CMDS[a[0]](type("A", (), {"extra": a[1:]})())


if __name__ == "__main__":
    raise SystemExit(main())
