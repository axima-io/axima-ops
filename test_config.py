"""axima-ops-config 测试."""
from __future__ import annotations
import os, sys, tempfile, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import ConfigRule, check_config, diff_config, load_config, parse_config, get_path


def test_parse_json():
    assert parse_config('{"a": 1, "b": true}', "json") == {"a": 1, "b": True}


def test_parse_toml():
    import sys as _s
    if _s.version_info < (3, 11):
        return
    assert parse_config('port = 8080\n[server]\nhost = "x"', "toml") == {"port": 8080, "server": {"host": "x"}}


def test_parse_ini_env_yaml():
    assert parse_config("[db]\nhost=localhost", "ini")["db"]["host"] == "localhost"
    assert parse_config("export A=1\nB='hello'", "env") == {"A": "1", "B": "hello"}
    y = parse_config("server:\n  port: 8080\n  host: localhost", "yaml")
    assert y["server"]["port"] == 8080


def test_load_real_file():
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "app.json")
        open(p, "w").write('{"port": 8080}')
        assert load_config(p) == {"port": 8080}
        p2 = os.path.join(tmp, "app.env")
        open(p2, "w").write("PORT=9000\nDEBUG=true")
        assert load_config(p2)["PORT"] == "9000"


def test_dotted_path_and_rules():
    cfg = {"server": {"port": 8080, "host": "localhost"}}
    assert get_path(cfg, "server.port") == (True, 8080)
    rules = [ConfigRule("server.port", required=True, type_="int", minimum=1, maximum=65535),
             ConfigRule("server.host", required=True, type_="str"),
             ConfigRule("secret", forbidden=True)]
    assert check_config(cfg, rules) == []
    assert len(check_config({"server": {"port": 99999}}, rules)) >= 2


def test_bool_not_int():
    rules = [ConfigRule("x", type_="int")]
    assert len(check_config({"x": True}, rules)) == 1


def test_diff_nested():
    d = diff_config({"a": {"x": 1, "y": 2}}, {"a": {"x": 9, "z": 3}})
    assert d["changed"] == ["a.x"] and d["added"] == ["a.z"] and d["removed"] == ["a.y"]


def test_rule_from_dict_type_alias():
    r = ConfigRule.from_dict({"key": "port", "required": True, "type": "int", "minimum": 1})
    assert r.type_ == "int" and r.required
    assert check_config({"port": 3}, [r]) == []
    assert len(check_config({"port": 0}, [r])) == 1


def main():
    tests = [test_parse_json, test_parse_toml, test_parse_ini_env_yaml,
             test_load_real_file, test_dotted_path_and_rules, test_bool_not_int, test_diff_nested, test_rule_from_dict_type_alias]
    fails = 0
    for fn in tests:
        try: fn(); print(f"[PASS] {fn.__name__}")
        except Exception: fails += 1; print(f"[FAIL] {fn.__name__}"); traceback.print_exc()
    if fails: print(f"[FAIL] axima-ops-config: {fails} failed"); return 1
    print("[PASS] axima-ops-config all tests passed")
    return 0


if __name__ == "__main__": raise SystemExit(main())
