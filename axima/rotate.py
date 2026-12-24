"""真实日志轮转 / Log rotation with gzip & retention.

按大小或行数切分真实日志文件，gzip 压缩归档，按保留数量清理旧归档。
全部纯标准库，CLI 可直接对真实日志文件做轮转，dry_run 可先预览。
Rotate real log files by size/lines, gzip archives, prune by retention count.
Standard library only; CLI operates on real files.

标准库实现，零重依赖 / Standard library only, no heavy deps.
"""

from __future__ import annotations

import gzip
import os
import shutil
from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass
class RotatePolicy:
    """轮转策略 / Rotation policy."""

    max_bytes: int = 10 * 1024 * 1024  # 超此大小触发（0=不按大小）
    max_lines: int = 0  # 超此行数触发（0=不按行数）
    backups: int = 5  # 保留归档数（0=无限）
    compress: bool = True  # gzip 归档
    encoding: str = "utf-8"


@dataclass
class RotateReport:
    """一次轮转结果 / Result of one rotation."""

    rotated: bool
    source: str
    archives: List[str]
    removed: List[str]
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"rotated": self.rotated, "source": self.source,
                "archives": self.archives, "removed": self.removed, "reason": self.reason}


def _archive_name(path: str, index: int, compress: bool) -> str:
    ext = ".gz" if compress else ""
    return f"{path}.{index}{ext}"


def archive_list(path: str, compress: bool = True) -> List[str]:
    """列出已有归档（按序号升序）/ List existing archives by index."""
    prefix = os.path.basename(path) + "."
    folder = os.path.dirname(path) or "."
    out: List[Tuple[int, str]] = []
    for name in os.listdir(folder):
        if not name.startswith(prefix):
            continue
        rest = name[len(prefix):]
        if compress:
            if not rest.endswith(".gz"):
                continue
            num = rest[:-3]
        else:
            num = rest
        if num.isdigit():
            out.append((int(num), os.path.join(folder, name)))
    return [p for _, p in sorted(out)]


def prune_archives(path: str, backups: int, compress: bool = True, dry_run: bool = False) -> List[str]:
    """按保留数量清理最旧归档（序号最大=最旧）/ Prune oldest archives beyond retention."""
    if backups <= 0:
        return []
    arcs = archive_list(path, compress)
    # 序号越大越旧；保留最新 backups 个（序号最小）
    to_remove = sorted(arcs, key=lambda p: int(p.split(".")[-2] if compress else p.split(".")[-1]), reverse=True)[backups:]
    if not dry_run:
        for p in to_remove:
            try:
                os.remove(p)
            except OSError:
                pass
    return to_remove


def _should_rotate(path: str, policy: RotatePolicy) -> str:
    if not os.path.exists(path):
        return ""
    size = os.path.getsize(path)
    if policy.max_bytes > 0 and size >= policy.max_bytes:
        return f"size {size} >= {policy.max_bytes}"
    if policy.max_lines > 0:
        with open(path, "r", encoding=policy.encoding, errors="replace") as f:
            for i, _ in enumerate(f, 1):
                if i >= policy.max_lines:
                    return f"lines {i} >= {policy.max_lines}"
    return ""


def rotate_file(path: str, policy: Optional[RotatePolicy] = None, dry_run: bool = False) -> RotateReport:
    """执行轮转：归档滚动 .1 -> .2 ...，当前文件成为 .1，重建空源文件。"""
    policy = policy or RotatePolicy()
    reason = _should_rotate(path, policy)
    if not reason:
        return RotateReport(False, path, [], [], "no threshold reached")

    existing = archive_list(path, policy.compress)
    # 从旧到新滚动（先删超出保留的，再从大到小 +1）
    arcs = sorted(existing, key=lambda p: int(p.split(".")[-2] if policy.compress else p.split(".")[-1]), reverse=True)
    removed: List[str] = []
    for arc in arcs:
        num = int(arc.split(".")[-2] if policy.compress else arc.split(".")[-1])
        if policy.backups > 0 and num + 1 > policy.backups:
            removed.append(arc)
            continue
        target = _archive_name(path, num + 1, policy.compress)
        if not dry_run:
            os.replace(arc, target)

    new_arc = _archive_name(path, 1, policy.compress)
    if not dry_run:
        with open(path, "rb") as src:
            data = src.read()
        if policy.compress:
            with gzip.open(new_arc, "wb") as dst:
                dst.write(data)
        else:
            shutil.copyfile(path, new_arc)
        # 清空源文件（保留 inode/权限）
        with open(path, "wb"):
            pass
    return RotateReport(True, path, [new_arc], removed, reason)


class Rotator:
    """策略封装 / Policy wrapper."""

    def __init__(self, policy: Optional[RotatePolicy] = None) -> None:
        self.policy = policy or RotatePolicy()

    def rotate(self, path: str, dry_run: bool = False) -> RotateReport:
        return rotate_file(path, self.policy, dry_run)

    def prune(self, path: str, dry_run: bool = False) -> List[str]:
        return prune_archives(path, self.policy.backups, self.policy.compress, dry_run)
