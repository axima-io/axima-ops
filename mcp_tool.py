"""axima-ops 统一 MCP 插件：5 个运维工具。"""
from mcp import Tool


def _config_check(args):
    from config import ConfigRule, check_config
    return {"violations": check_config(args.get("config", {}), [ConfigRule.from_dict(r) for r in args.get("rules", [])])}


def _rotate(args):
    from rotate import RotatePolicy, rotate_file
    path = args.get("path")
    if not path:
        return {"error": "path required"}
    pol = RotatePolicy(args.get("max_bytes", 10485760), args.get("max_lines", 0),
                       args.get("backups", 5), args.get("compress", True))
    return rotate_file(path, pol, args.get("dry_run", False)).to_dict()


def _backoff(args):
    from retry import Backoff
    return {"delays": Backoff(args.get("base", 0.1), args.get("factor", 2.0),
                              args.get("max_delay", 30.0), seed=args.get("seed")).delays(args.get("count", 5))}


def _sync_plan(args):
    from sync import plan_sync
    src, dst = args.get("src"), args.get("dst")
    if not (src and dst):
        return {"error": "src and dst required"}
    return plan_sync(src, dst, args.get("delete_extras", False)).to_dict()


def _prop_demo(args):
    from prop import ForAll, ints, commutativity
    ce = commutativity(lambda a, b: a + b, ForAll(ints(), ints(), seed=1), 50)
    return {"property": "add_commutativity", "holds": ce is None}


def _egress_check(args):
    from egress import Policy, check_outbound
    url = args.get("url")
    if not url:
        return {"error": "url required"}
    pol = Policy.from_dict(args.get("policy") or {})
    return check_outbound(args.get("method", "GET"), url, None, args.get("body", ""), pol).to_dict()


def register(server):
    server.register(Tool("ops_config_check", "Validate config against rules",
        {"type": "object", "properties": {"config": {"type": "object"}, "rules": {"type": "array"}}}, _config_check))
    server.register(Tool("ops_rotate", "Rotate a log file",
        {"type": "object", "properties": {"path": {"type": "string"}}}, _rotate))
    server.register(Tool("ops_backoff", "Compute backoff delays",
        {"type": "object", "properties": {"count": {"type": "integer"}}}, _backoff))
    server.register(Tool("ops_sync_plan", "Plan directory sync",
        {"type": "object", "properties": {"src": {"type": "string"}, "dst": {"type": "string"}}}, _sync_plan))
    server.register(Tool("ops_prop_demo", "Check integer addition commutativity",
        {"type": "object", "properties": {}}, _prop_demo))
    server.register(Tool("ops_egress_check", "Dry-run an outbound request through the egress guard",
        {"type": "object", "properties": {"url": {"type": "string"}, "method": {"type": "string"},
                                          "body": {"type": "string"}, "policy": {"type": "object"}}},
        _egress_check))
