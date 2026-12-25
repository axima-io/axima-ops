# -*- coding: utf-8 -*-
"""axima-ops egress 测试 / tests for the local outbound guard (pure stdlib)."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "axima"))

from axima import egress as eg  # noqa: E402

_PASS = 0
_FAIL = 0


def check(name, cond, detail=""):
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print("[PASS] %s" % name)
    else:
        _FAIL += 1
        print("[FAIL] %s %s" % (name, detail))


def test_scan_and_policy():
    counts = eg.scan_text("key ghp_" + "a" * 36 + " mail a@b.com")
    check("scan finds api_key", counts.get("api_key") == 1, str(counts))
    check("scan finds email", counts.get("email") == 1, str(counts))
    check("scan returns counts only", "a" * 36 not in json.dumps(counts))

    d = eg.check_outbound("GET", "https://api.example.com/v1/items")
    check("clean url allowed", d.allowed, d.reason)

    pol = eg.Policy(deny_hosts=["evil.example.com", "*.tracker.test"])
    check("deny exact", not eg.check_outbound("GET", "https://evil.example.com/x", policy=pol).allowed)
    check("deny wildcard", not eg.check_outbound("GET", "https://a.b.tracker.test/x", policy=pol).allowed)
    check("deny does not over-match", eg.check_outbound("GET", "https://good.example.com/x", policy=pol).allowed)

    check("private ip blocked", not eg.check_outbound("GET", "http://127.0.0.1:8080/x").allowed)
    check("metadata blocked", not eg.check_outbound("GET", "http://169.254.169.254/latest/meta-data/").allowed)
    check("localhost blocked", not eg.check_outbound("GET", "http://localhost/x").allowed)
    check("allow_private opens", eg.check_outbound("GET", "http://127.0.0.1:8080/x",
                                                    policy=eg.Policy(allow_private=True)).allowed)

    pol2 = eg.Policy(allow_hosts=["api.example.com"])
    check("allowlist permits listed", eg.check_outbound("GET", "https://api.example.com/x", policy=pol2).allowed)
    check("allowlist rejects others", not eg.check_outbound("GET", "https://other.example.com/x", policy=pol2).allowed)

    secret = "sk-proj-" + "b" * 24
    d2 = eg.check_outbound("POST", "https://api.example.com/v1/chat", {"Content-Type": "application/json"},
                           '{"prompt":"hello"}', eg.Policy())
    check("clean post allowed", d2.allowed, d2.reason)
    d3 = eg.check_outbound("POST", "https://api.example.com/v1/chat", {"Content-Type": "application/json"},
                           '{"key":"%s"}' % secret, eg.Policy())
    check("secret body blocked", not d3.allowed and "api_key" in d3.findings, str(d3.to_dict()))
    check("block reason does not leak secret", secret not in json.dumps(d3.to_dict()))

    d4 = eg.check_outbound("GET", "https://api.example.com/", {"Authorization": "Bearer " + "x" * 24}, "", eg.Policy())
    check("bearer header blocked", not d4.allowed and "bearer" in d4.findings, str(d4.to_dict()))

    d5 = eg.check_outbound("POST", "https://api.example.com/", None, "ref INTERNAL-1234",
                           eg.Policy(extra_patterns=[r"INTERNAL-\d{4}"]))
    check("custom pattern blocked", not d5.allowed and "custom" in d5.findings, str(d5.to_dict()))

    check("invalid url blocked", not eg.check_outbound("GET", "not a url").allowed)


def test_audit_log():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "audit.jsonl")
        log = eg.AuditLog(path)
        secret = "ghp_" + "c" * 36
        d = eg.check_outbound("POST", "https://api.example.com/", None, "token " + secret)
        log.write("POST", d.host, "/", d)
        raw = open(path, encoding="utf-8").read()
        rec = json.loads(raw.strip())
        check("audit records decision", rec["allowed"] is False and "api_key" in rec["findings"])
        check("audit never stores payload", secret not in raw)


class _Upstream(BaseHTTPRequestHandler):
    hits = 0

    def log_message(self, *a):
        return

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n)
        type(self).hits += 1
        out = b"echo:" + body
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _proxy_post(proxy_port, url, body):
    # 直接向代理发 absolute-form 请求，避免 urllib 对 localhost 的代理绕过
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", proxy_port, timeout=10)
    try:
        conn.request("POST", url, body=body.encode("utf-8"), headers={"Content-Type": "text/plain"})
        resp = conn.getresponse()
        data = resp.read().decode("utf-8", errors="replace")
        return resp.status, data
    finally:
        conn.close()


def test_proxy_end_to_end():
    _Upstream.hits = 0
    up_port = _free_port()
    upstream = ThreadingHTTPServer(("127.0.0.1", up_port), _Upstream)
    upstream.daemon_threads = True
    threading.Thread(target=upstream.serve_forever, daemon=True).start()

    with tempfile.TemporaryDirectory() as td:
        audit_path = os.path.join(td, "audit.jsonl")
        pol = eg.Policy(allow_private=True, allow_hosts=["127.0.0.1"], audit_log=audit_path)
        proxy = eg.make_server("127.0.0.1", 0, pol)
        proxy_port = proxy.server_address[1]
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        try:
            url = "http://127.0.0.1:%d/submit" % up_port
            code, text = _proxy_post(proxy_port, url, "hello world")
            check("clean request forwarded 200", code == 200 and text == "echo:hello world", "%s %s" % (code, text))
            check("upstream hit once", _Upstream.hits == 1)

            secret = "sk-" + "d" * 28
            code2, text2 = _proxy_post(proxy_port, url, "here is " + secret)
            check("secret request blocked 403", code2 == 403, "%s %s" % (code2, text2[:120]))
            check("blocked request never reaches upstream", _Upstream.hits == 1)
            payload = json.loads(text2)
            check("403 body has findings kind", "api_key" in payload.get("findings", {}), text2[:160])
            check("403 body does not leak secret", secret not in text2)

            lines = [json.loads(x) for x in open(audit_path, encoding="utf-8").read().splitlines() if x.strip()]
            check("audit has 2 records", len(lines) == 2, str(len(lines)))
            check("audit records allowed then blocked",
                  lines[0]["allowed"] is True and lines[1]["allowed"] is False and "api_key" in lines[1]["findings"])
            check("audit file has no secret", secret not in open(audit_path, encoding="utf-8").read())
        finally:
            proxy.shutdown()
            proxy.server_close()
            upstream.shutdown()
            upstream.server_close()

    # 默认策略（不允许私网）经代理访问本机 → 403
    proxy2 = eg.make_server("127.0.0.1", 0, eg.Policy())
    p2 = proxy2.server_address[1]
    threading.Thread(target=proxy2.serve_forever, daemon=True).start()
    try:
        code3, text3 = _proxy_post(p2, "http://127.0.0.1:%d/x" % up_port, "clean")
        check("default policy blocks private target", code3 == 403 and "private" in text3, "%s %s" % (code3, text3[:120]))
    finally:
        proxy2.shutdown()
        proxy2.server_close()


def test_connect_host_policy():
    pol = eg.Policy(deny_hosts=["evil.example.com"])
    proxy = eg.make_server("127.0.0.1", 0, pol)
    port = proxy.server_address[1]
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
            s.sendall(b"CONNECT evil.example.com:443 HTTP/1.1\r\nHost: evil.example.com:443\r\n\r\n")
            data = s.recv(4096).decode("utf-8", errors="replace")
        check("CONNECT to denied host gets 403", data.startswith("HTTP/1.1 403") or " 403 " in data.split("\r\n")[0], data[:120])
    finally:
        proxy.shutdown()
        proxy.server_close()


def test_standalone_cli():
    with tempfile.TemporaryDirectory() as td:
        pol = os.path.join(td, "policy.json")
        with open(pol, "w", encoding="utf-8") as fh:
            json.dump({"allow_private": True}, fh)
        p = subprocess.run([sys.executable, os.path.join(HERE, "axima", "egress.py"), "check",
                            "--url", "http://127.0.0.1:9999/x", "--policy", pol],
                           capture_output=True, text=True, encoding="utf-8")
        check("cli check clean exit 0", p.returncode == 0, p.stdout + p.stderr)
        p2 = subprocess.run([sys.executable, os.path.join(HERE, "axima", "egress.py"), "check",
                             "--url", "http://127.0.0.1:9999/x", "--body", "key sk-" + "e" * 28,
                             "--policy", pol], capture_output=True, text=True, encoding="utf-8")
        out = json.loads(p2.stdout)
        check("cli check secret exit 1", p2.returncode == 1 and out["allowed"] is False, p2.stdout)
        check("cli output has no secret", "e" * 28 not in p2.stdout)


def main():
    test_scan_and_policy()
    test_audit_log()
    test_proxy_end_to_end()
    test_connect_host_policy()
    test_standalone_cli()
    print("[PASS] axima-ops egress: %d passed, %d failed" % (_PASS, _FAIL))
    if _FAIL:
        sys.exit(1)


if __name__ == "__main__":
    main()
