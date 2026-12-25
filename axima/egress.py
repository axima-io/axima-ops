# -*- coding: utf-8 -*-
"""axima-ops egress · 本地出站守卫 / Local outbound egress guard.

一个纯标准库的本机 HTTP 代理 + 策略引擎：任何走这个代理的程序（curl、浏览器、
MCP 子进程、Agent 工具）出站前都会经过：
  1. 主机策略：deny_hosts / allow_hosts / 私网·回环·元数据地址拦截（防 SSRF）
  2. 内容扫描：body / headers 中的密钥、Token、私钥、邮箱、手机号（命中即拦截）
  3. 审计：JSONL 追加日志（只记 kinds 与计数，绝不记原文）

边界（诚实）：
  - HTTPS 的 CONNECT 隧道只能做主机级检查，看不到加密内容；要看内容需配合
    MITM 证书或让工具走 HTTP 明文。
  - 只有主动设置代理（HTTP_PROXY / 系统代理）的程序才会被管到，不拦截任意进程。
"""
from __future__ import annotations

import json
import os
import re
import socket
import socketserver
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# 敏感内容规则（只记类别，不记值）/ secret & PII patterns (kinds only)
# ---------------------------------------------------------------------------

SECRET_RULES: List[Tuple[str, re.Pattern]] = [
    ("private_key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}\b")),
    ("api_key", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("api_key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b")),
    ("api_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("api_key", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("bearer", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{16,}")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("phone_cn", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
]

DEFAULT_METADATA_HOSTS = ("169.254.169.254", "metadata.google.internal", "metadata")


def scan_text(text: str, extra_patterns: Optional[Sequence[str]] = None) -> Dict[str, int]:
    """返回 {kind: count}，不返回值本身。"""
    counts: Dict[str, int] = {}
    if not text:
        return counts
    for kind, pat in SECRET_RULES:
        n = len(pat.findall(text))
        if n:
            counts[kind] = counts.get(kind, 0) + n
    for pat in extra_patterns or []:
        n = len(re.findall(pat, text))
        if n:
            counts["custom"] = counts.get("custom", 0) + n
    return counts


# ---------------------------------------------------------------------------
# 策略 / Policy
# ---------------------------------------------------------------------------

def _host_matches(host: str, patterns: Sequence[str]) -> bool:
    host = (host or "").lower().rstrip(".")
    for raw in patterns or []:
        p = raw.lower().strip().rstrip(".")
        if not p:
            continue
        if p.startswith("*."):
            if host.endswith(p[1:]) or host == p[2:]:
                return True
        elif host == p:
            return True
    return False


def _is_private_target(host: str) -> bool:
    """localhost / 私网 / 回环 / 链路本地 / 元数据地址。"""
    h = (host or "").lower().strip("[]")
    if h in ("localhost",) or h.endswith(".localhost") or h in DEFAULT_METADATA_HOSTS:
        return True
    try:
        infos = socket.getaddrinfo(h, None)
    except OSError:
        return False
    for info in infos:
        ip = info[4][0]
        try:
            import ipaddress
            addr = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved or addr.is_multicast:
            return True
    return False


@dataclass
class Policy:
    allow_hosts: List[str] = field(default_factory=list)      # 空 = 不限制
    deny_hosts: List[str] = field(default_factory=list)       # 支持 *.example.com
    block_secrets: bool = True
    block_private: bool = True
    allow_private: bool = False                               # 测试/内网场景可放开
    extra_patterns: List[str] = field(default_factory=list)
    audit_log: str = ""                                       # JSONL 路径，空 = 不写

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "Policy":
        data = data or {}
        return cls(
            allow_hosts=list(data.get("allow_hosts") or []),
            deny_hosts=list(data.get("deny_hosts") or []),
            block_secrets=bool(data.get("block_secrets", True)),
            block_private=bool(data.get("block_private", True)),
            allow_private=bool(data.get("allow_private", False)),
            extra_patterns=list(data.get("extra_patterns") or []),
            audit_log=str(data.get("audit_log") or ""),
        )

    @classmethod
    def load(cls, path: Optional[str]) -> "Policy":
        if not path:
            return cls()
        with open(path, "r", encoding="utf-8") as fh:
            return cls.from_dict(json.load(fh))


@dataclass
class Decision:
    allowed: bool
    host: str
    reason: str = "ok"
    findings: Dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {"allowed": self.allowed, "host": self.host, "reason": self.reason,
                "findings": self.findings}


def check_outbound(method: str, url: str, headers: Optional[Dict[str, str]] = None,
                   body: str = "", policy: Optional[Policy] = None) -> Decision:
    """判断一次出站请求是否放行（只看主机与内容，不发请求）。"""
    policy = policy or Policy()
    host = ""
    m = re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://(?:[^/@]+@)?(\[[^\]]+\]|[^/:?#]+)", url or "")
    if m:
        host = m.group(1).strip("[]").lower()

    if not host:
        return Decision(False, host, "invalid URL")

    if _host_matches(host, policy.deny_hosts):
        return Decision(False, host, "blocked host (deny list): " + host)

    if policy.block_private and not policy.allow_private and _is_private_target(host):
        return Decision(False, host, "blocked private/loopback/metadata address: " + host)

    if policy.allow_hosts and not _host_matches(host, policy.allow_hosts):
        return Decision(False, host, "host not in allowlist: " + host)

    if policy.block_secrets:
        blob_parts = [body or ""]
        for k, v in (headers or {}).items():
            blob_parts.append("%s: %s" % (k, v))
        findings = scan_text("\n".join(blob_parts), policy.extra_patterns)
        if findings:
            return Decision(False, host, "sensitive data in outbound payload: " +
                            ",".join(sorted(findings)), findings)

    return Decision(True, host, "ok")


# ---------------------------------------------------------------------------
# 审计日志 / Audit log (JSONL, never stores payload)
# ---------------------------------------------------------------------------

class AuditLog:
    def __init__(self, path: str = ""):
        self.path = path
        self._lock = threading.Lock()
        self.records: List[Dict[str, Any]] = []

    def write(self, method: str, host: str, path: str, decision: Decision) -> None:
        rec = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "method": method,
            "host": host,
            "path": path,
            "allowed": decision.allowed,
            "reason": decision.reason,
            "findings": decision.findings,
        }
        with self._lock:
            self.records.append(rec)
            if self.path:
                with open(self.path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------------------
# 代理 / Proxy server
# ---------------------------------------------------------------------------

class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "axima-egress/0.1"

    # 由 make_server 注入 / injected by make_server
    policy: Policy
    audit: AuditLog
    forwarder = staticmethod(lambda req: urllib.request.urlopen(req, timeout=15))

    def log_message(self, fmt, *args):  # 静音默认访问日志
        return

    def _send_json(self, code: int, obj: Dict[str, Any]) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return b""
        return self.rfile.read(length)

    def _handle(self) -> None:
        body = self._read_body()
        if self.path.startswith("http://") or self.path.startswith("https://"):
            url = self.path  # absolute-form（标准代理客户端）/ absolute-form proxy request
        else:
            url = "http://%s%s" % (self.headers.get("Host", ""), self.path)
        headers = {k: v for k, v in self.headers.items() if k.lower() not in
                   ("proxy-connection", "connection", "host", "content-length", "accept-encoding")}
        try:
            body_text = body.decode("utf-8", errors="replace")
        except Exception:
            body_text = ""
        decision = check_outbound(self.command, url, headers, body_text, self.policy)
        req_path = "/" + url.split("://", 1)[-1].partition("/")[2] if "://" in url else self.path
        self.audit.write(self.command, decision.host, req_path, decision)
        if not decision.allowed:
            self._send_json(403, {"error": "blocked by axima-egress", **decision.to_dict()})
            return
        try:
            req = urllib.request.Request(url, data=body if body else None,
                                         headers=headers, method=self.command)
            with self.forwarder(req) as resp:
                data = resp.read()
                self.send_response(resp.status)
                ctype = resp.headers.get("Content-Type", "application/octet-stream")
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(data)
        except urllib.error.HTTPError as exc:
            data = exc.read()
            self.send_response(exc.code)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)
        except Exception as exc:
            self._send_json(502, {"error": "upstream failed", "detail": str(exc)[:200]})

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _handle

    def do_CONNECT(self) -> None:
        # HTTPS 隧道：只能做主机级检查，内容加密看不到
        target = self.path  # host:port
        host = target.split(":")[0].lower()
        decision = check_outbound("CONNECT", "https://" + host + "/", None, "", self.policy)
        self.audit.write("CONNECT", host, target, decision)
        if not decision.allowed:
            self._send_json(403, {"error": "blocked by axima-egress", **decision.to_dict()})
            return
        try:
            up_host, up_port = target.rsplit(":", 1)
            upstream = socket.create_connection((up_host, int(up_port)), timeout=15)
        except Exception as exc:
            self._send_json(502, {"error": "connect failed", "detail": str(exc)[:200]})
            return
        self.send_response(200, "Connection Established")
        self.end_headers()
        self._tunnel(self.connection, upstream)

    @staticmethod
    def _tunnel(client: socket.socket, upstream: socket.socket) -> None:
        def pipe(src, dst):
            try:
                while True:
                    data = src.recv(65536)
                    if not data:
                        break
                    dst.sendall(data)
            except OSError:
                pass
            finally:
                try:
                    dst.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
        t = threading.Thread(target=pipe, args=(client, upstream), daemon=True)
        t.start()
        pipe(upstream, client)
        t.join(timeout=5)
        upstream.close()


def make_server(host: str = "127.0.0.1", port: int = 8787,
                policy: Optional[Policy] = None,
                audit: Optional[AuditLog] = None) -> ThreadingHTTPServer:
    """创建守卫代理（不阻塞）。返回的 server 可 .serve_forever() 或 .shutdown()。"""
    pol = policy or Policy()
    au = audit or AuditLog(pol.audit_log)

    class Handler(_Handler):
        pass

    Handler.policy = pol
    Handler.audit = au
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    srv.policy = pol
    srv.audit = au
    return srv


# ---------------------------------------------------------------------------
# 独立命令行 / standalone CLI
# ---------------------------------------------------------------------------

def main(argv: Optional[Sequence[str]] = None) -> int:
    import argparse
    p = argparse.ArgumentParser(prog="axima-egress", description="Local outbound egress guard (stdlib).")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("serve", help="start the guard proxy")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8787)
    s.add_argument("--policy", help="policy.json")

    c = sub.add_parser("check", help="dry-run one outbound request")
    c.add_argument("--url", required=True)
    c.add_argument("--method", default="GET")
    c.add_argument("--body", default="")
    c.add_argument("--body-file")
    c.add_argument("--policy")

    args = p.parse_args(argv)
    if args.cmd == "check":
        body = args.body
        if args.body_file:
            with open(args.body_file, "r", encoding="utf-8", errors="replace") as fh:
                body = fh.read()
        d = check_outbound(args.method, args.url, None, body, Policy.load(args.policy))
        print(json.dumps(d.to_dict(), ensure_ascii=False, indent=2))
        return 0 if d.allowed else 1
    if args.cmd == "serve":
        pol = Policy.load(args.policy)
        srv = make_server(args.host, args.port, pol)
        print("axima-egress listening on http://%s:%d" % (args.host, args.port))
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            srv.server_close()
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
