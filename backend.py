"""Axima 极简 PEP517 backend：纯标准库，只打 axima/ namespace 包。

顶层通用名（compress.py/mcp.py 等兼容 shim）绝不入 wheel，避免撞名与覆盖。
"""
import os
import zipfile

_NAME = "axima-ops"
_DIST = "axima_ops"
_VERSION = "0.1.0"


def _metadata():
    return (
        "Metadata-Version: 2.1\n"
        f"Name: {_NAME}\n"
        f"Version: {_VERSION}\n"
        f"Summary: Axima axima-ops module\n"
        "License: MIT\n"
        "Requires-Python: >=3.8\n"
        "Author: alanchan-io\n"
        "\n"
    )


def prepare_metadata_for_build_wheel(metadata_directory, config_settings=None):
    d = f"{_DIST}-{_VERSION}.dist-info"
    os.makedirs(os.path.join(metadata_directory, d), exist_ok=True)
    with open(os.path.join(metadata_directory, d, "METADATA"), "w", encoding="utf-8") as f:
        f.write(_metadata())
    return d


def build_wheel(wheel_directory, metadata_directory=None, config_settings=None):
    whl = f"{_DIST}-{_VERSION}-py3-none-any.whl"
    path = os.path.join(wheel_directory, whl)
    files = {}
    for root, _, fs in os.walk("axima"):
        for fn in fs:
            if fn.endswith(".py"):
                p = os.path.join(root, fn)
                files[p.replace("\\", "/")] = open(p, "rb").read()
    di = f"{_DIST}-{_VERSION}.dist-info"
    files[f"{di}/METADATA"] = _metadata().encode("utf-8")
    files[f"{di}/WHEEL"] = (
        "Wheel-Version: 1.0\nGenerator: axima-backend\n"
        "Root-Is-Purelib: true\nTag: py3-none-any\n\n"
    ).encode("utf-8")
    files[f"{di}/RECORD"] = b""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return whl
