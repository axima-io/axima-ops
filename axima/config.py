"""真实配置文件解析与合规检查 / Config parsing & compliance.

支持 JSON / TOML（标准库 tomllib）/ INI / .env / YAML 子集解析，声明式
规则校验（必填、类型、取值域、正则、禁止键、范围），附带配置 diff。
全部纯标准库，CLI 可直接处理真实配置文件。
JSON / TOML / INI / .env / YAML-subset parsing, declarative compliance rules
and config diff. Standard library only; CLI works on real config files.

标准库实现，零重依赖 / Standard library only, no heavy deps.
"""

from __future__ import annotations

import configparser
import json
import os
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover
    tomllib = None  # type: ignore


@dataclass
class ConfigRule:
    """一条配置规则 / One compliance rule."""

    key: str  # 支持点号路径 "server.port"
    required: bool = False
    type_: Optional[str] = None  # str|int|float|bool|list|dict
    allowed: Optional[List[Any]] = None
    pattern: Optional[str] = None
    forbidden: bool = False
    minimum: Optional[float] = None
    maximum: Optional[float] = None

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ConfigRule":
        """从 JSON 规则构造；兼容 type / type_ 两种键名。"""
        d = dict(d)
        if "type_" in d and "type" not in d:
            d["type"] = d.pop("type_")
        type_ = d.pop("type", None)
        return cls(type_=type_, **d)

    def to_dict(self) -> Dict[str, Any]:
        return {k: v for k, v in {
            "key": self.key, "required": self.required, "type": self.type_,
            "allowed": self.allowed, "pattern": self.pattern, "forbidden": self.forbidden,
            "minimum": self.minimum, "maximum": self.maximum,
        }.items() if v is not None or k == "required"}


@dataclass
class Violation:
    key: str
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return {"key": self.key, "reason": self.reason}


def _split_key(path: str) -> List[str]:
    return [p for p in path.split(".") if p]


def get_path(cfg: Dict[str, Any], key: str) -> Tuple[bool, Any]:
    """按点号路径取值 / Get value by dotted path."""
    cur: Any = cfg
    for part in _split_key(key):
        if not isinstance(cur, dict) or part not in cur:
            return False, None
        cur = cur[part]
    return True, cur


def _parse_env(text: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("export "):
            s = s[len("export "):].strip()
        if "=" not in s:
            continue
        k, v = s.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            v = v[1:-1]
        out[k.strip()] = v
    return out


def _parse_yaml_subset(text: str) -> Dict[str, Any]:
    """极简 YAML 子集：缩进键: 值（含扁平 key: value 与两层嵌套）。"""
    root: Dict[str, Any] = {}
    stack: List[Tuple[int, Dict[str, Any]]] = [(-1, root)]
    for line in text.splitlines():
        if not line.strip() or line.strip().startswith("#") or line.strip() == "---":
            continue
        indent = len(line) - len(line.lstrip(" "))
        body = line.strip()
        if ":" not in body:
            continue
        key, _, val = body.partition(":")
        key, val = key.strip(), val.strip()
        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1] if stack else root
        if val == "":
            child: Dict[str, Any] = {}
            parent[key] = child
            stack.append((indent, child))
        else:
            parent[key] = _coerce(val)
    return root


def _coerce(val: str) -> Any:
    if val.lower() in ("true", "yes", "on"):
        return True
    if val.lower() in ("false", "no", "off"):
        return False
    if val.lower() in ("null", "~"):
        return None
    if re.fullmatch(r"[+-]?\d+", val):
        return int(val)
    if re.fullmatch(r"[+-]?\d*\.\d+", val):
        return float(val)
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        return val[1:-1]
    return val


def parse_config(text: str, fmt: str = "auto") -> Dict[str, Any]:
    """解析配置文本；fmt=auto 时按文件名/内容推断。"""
    fmt = fmt.lower()
    if fmt == "auto":
        fmt = _guess_format(text)
    if fmt == "json":
        obj = json.loads(text)
        if not isinstance(obj, dict):
            raise ValueError("JSON config must be an object")
        return obj
    if fmt == "toml":
        if tomllib is None:
            raise ValueError("TOML requires Python 3.11+ (tomllib)")
        return tomllib.loads(text)
    if fmt == "ini":
        cp = configparser.ConfigParser()
        cp.read_string(text)
        return {s: dict(cp.items(s)) for s in cp.sections()} | (
            {"DEFAULT": dict(cp.defaults())} if cp.defaults() else {})
    if fmt == "env":
        return _parse_env(text)
    if fmt == "yaml":
        return _parse_yaml_subset(text)
    raise ValueError(f"unsupported format: {fmt}")


def _guess_format(text: str) -> str:
    s = text.lstrip()
    if s.startswith("{") or s.startswith("["):
        return "json"
    if "=" in s and not s.startswith("#") and "{" not in s:
        first = s.splitlines()[0] if s.splitlines() else ""
        if first.startswith("["):
            return "ini"
        return "env"
    if re.search(r"^\s*[\w.-]+\s*:\s*", s, re.M):
        return "yaml" if not s.startswith("[") else "yaml"
    return "json"


def load_config(path: str, fmt: str = "auto") -> Dict[str, Any]:
    """从文件加载配置 / Load config from a file."""
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    if fmt == "auto" and ext in ("json", "toml", "ini", "cfg", "env", "yaml", "yml"):
        fmt = {"cfg": "ini", "yml": "yaml"}.get(ext, ext)
    with open(path, "r", encoding="utf-8") as f:
        return parse_config(f.read(), fmt)


def _type_ok(val: Any, type_: str) -> bool:
    if type_ == "bool":
        return isinstance(val, bool)
    if type_ == "int":
        return isinstance(val, int) and not isinstance(val, bool)
    if type_ == "float":
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    mapping = {"str": str, "list": list, "dict": dict}
    return isinstance(val, mapping[type_]) if type_ in mapping else True


def check_config(config: Dict[str, Any], rules: List[ConfigRule]) -> List[Dict[str, Any]]:
    """执行规则集，返回违规列表 / Check rules, return violations."""
    out: List[Violation] = []
    for r in rules:
        present, val = get_path(config, r.key)
        if r.forbidden:
            if present:
                out.append(Violation(r.key, "forbidden key present"))
            continue
        if r.required and not present:
            out.append(Violation(r.key, "required key missing"))
            continue
        if not present:
            continue
        if r.type_ and not _type_ok(val, r.type_):
            out.append(Violation(r.key, f"expected type {r.type_}"))
            continue
        if r.allowed is not None and val not in r.allowed:
            out.append(Violation(r.key, f"value not in {r.allowed}"))
        if r.pattern and not re.search(r.pattern, str(val)):
            out.append(Violation(r.key, f"does not match {r.pattern}"))
        if r.minimum is not None and isinstance(val, (int, float)) and val < r.minimum:
            out.append(Violation(r.key, f"below minimum {r.minimum}"))
        if r.maximum is not None and isinstance(val, (int, float)) and val > r.maximum:
            out.append(Violation(r.key, f"above maximum {r.maximum}"))
    return [v.to_dict() for v in out]


class ConfigChecker:
    """规则集封装 / Rule-set wrapper."""

    def __init__(self, rules: Optional[List[ConfigRule]] = None) -> None:
        self.rules: List[ConfigRule] = list(rules or [])

    def add(self, rule: ConfigRule) -> "ConfigChecker":
        self.rules.append(rule)
        return self

    def check(self, config: Dict[str, Any]) -> List[Dict[str, Any]]:
        return check_config(config, self.rules)


def diff_config(old: Dict[str, Any], new: Dict[str, Any], prefix: str = "") -> Dict[str, List[str]]:
    """对比两份配置（递归到嵌套 dict）/ Recursive diff of two configs."""
    added: List[str] = []
    removed: List[str] = []
    changed: List[str] = []
    keys = set(old) | set(new)
    for k in sorted(keys):
        path = f"{prefix}.{k}" if prefix else k
        if k not in old:
            added.append(path)
        elif k not in new:
            removed.append(path)
        elif isinstance(old[k], dict) and isinstance(new[k], dict):
            sub = diff_config(old[k], new[k], path)
            added += sub["added"]; removed += sub["removed"]; changed += sub["changed"]
        elif old[k] != new[k]:
            changed.append(path)
    return {"added": added, "removed": removed, "changed": changed}
