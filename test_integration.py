"""axima-ops 统一 CLI/MCP 集成测试."""
from __future__ import annotations
import importlib.util, os, sys, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_cli_plugin():
    base = os.path.dirname(os.path.abspath(__file__))
    host_path = os.path.join(base, "..", "axima-cli", "cli.py")
    if os.path.exists(host_path):
        _load("cli", host_path)
    else:
        class _Command:
            def __init__(self, name, description, handler, module=""):
                self.name, self.handler = name, handler
        sys.modules["cli"] = type("cli", (), {"Command": _Command})
    class FakeCLI:
        def __init__(self): self.cmds = {}
        def register(self, cmd): self.cmds[cmd.name] = cmd
    host = _load("_axima_plugin_cli", os.path.join(base, "cli.py"))
    cli = FakeCLI()
    host.register(cli)
    assert len(cli.cmds) == 5


def test_mcp_plugin():
    base = os.path.dirname(os.path.abspath(__file__))
    class FakeServer:
        def __init__(self): self.tools = {}
        def register(self, t): self.tools[t.name] = t
    class Tool:
        def __init__(self, name, description, input_schema, handler):
            self.name, self.handler = name, handler
    sys.modules["mcp"] = type("mcp", (), {"Tool": Tool})
    plugin = _load("_axima_mcp_plugin", os.path.join(base, "mcp_tool.py"))
    srv = FakeServer()
    plugin.register(srv)
    assert len(srv.tools) == 5
    for t in srv.tools.values():
        assert isinstance(t.handler({}), dict)


def main():
    tests = [test_cli_plugin, test_mcp_plugin]
    fails = 0
    for fn in tests:
        try:
            fn(); print(f"[PASS] {fn.__name__}")
        except Exception:
            fails += 1; print(f"[FAIL] {fn.__name__}"); traceback.print_exc()
    if fails:
        print(f"[FAIL] axima-ops integration: {fails} failed"); return 1
    print("[PASS] axima-ops integration all tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
