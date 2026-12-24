"""真实目录增量同步 / Directory incremental sync.

按 SHA-256 比对源/目标两目录，生成 copy / update / delete 计划，dry_run
预览，apply=True 时真实执行。纯标准库，可验证（同步后再比对应为 0 差异）。
SHA-256-based diff of two directories producing a copy/update/delete plan,
with dry-run preview and optional real execution. Standard library only.

标准库实现，零重依赖 / Standard library only, no heavy deps.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _scan(root: str) -> Dict[str, Tuple[str, int]]:
    """相对路径 -> (sha256, size) / relative path -> (sha256, size)."""
    out: Dict[str, Tuple[str, int]] = {}
    for dirpath, _, names in os.walk(root):
        for name in names:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root).replace("\\", "/")
            out[rel] = (file_sha256(full), os.path.getsize(full))
    return out


@dataclass
class SyncPlan:
    """同步计划 / A sync plan."""

    copy: List[str] = field(default_factory=list)    # 目标缺失
    update: List[str] = field(default_factory=list)  # 内容不同
    delete: List[str] = field(default_factory=list)  # 目标多余（delete_extras）
    same: List[str] = field(default_factory=list)    # 一致

    def to_dict(self) -> Dict[str, Any]:
        return {"copy": self.copy, "update": self.update, "delete": self.delete, "same": self.same}

    @property
    def changes(self) -> int:
        return len(self.copy) + len(self.update) + len(self.delete)


def plan_sync(src: str, dst: str, delete_extras: bool = False) -> SyncPlan:
    """生成同步计划（不修改任何文件）/ Build a plan without modifying files."""
    s, d = _scan(src), _scan(dst)
    plan = SyncPlan()
    for rel in sorted(s):
        if rel not in d:
            plan.copy.append(rel)
        elif s[rel] != d[rel]:
            plan.update.append(rel)
        else:
            plan.same.append(rel)
    if delete_extras:
        plan.delete = sorted(set(d) - set(s))
    return plan


def sync_dirs(src: str, dst: str, delete_extras: bool = False, apply: bool = False) -> Dict[str, Any]:
    """同步目录；apply=False 仅返回计划，apply=True 真实执行。"""
    plan = plan_sync(src, dst, delete_extras)
    if apply:
        os.makedirs(dst, exist_ok=True)
        for rel in plan.copy + plan.update:
            s_full = os.path.join(src, rel)
            d_full = os.path.join(dst, rel)
            os.makedirs(os.path.dirname(d_full), exist_ok=True)
            shutil.copy2(s_full, d_full)
        for rel in plan.delete:
            p = os.path.join(dst, rel)
            try:
                os.remove(p)
            except OSError:
                pass
        # 执行后复核：应无 copy/update/delete
        after = plan_sync(src, dst, delete_extras)
        return {"plan": plan.to_dict(), "applied": True, "verified": after.changes == 0}
    return {"plan": plan.to_dict(), "applied": False, "verified": None}
