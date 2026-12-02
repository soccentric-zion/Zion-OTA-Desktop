"""Protobuf/gRPC stubs for zion.ota.v1.

Stubs are generated from the pinned ``proto/zion/ota/v1/ota.proto`` into ``gen/`` (git-ignored)
on first import in a source checkout, and shipped pre-generated in installers.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_PKG = Path(__file__).resolve().parents[1]
_GEN = _PKG / "gen"
_PROTO_ROOT = _PKG.parents[1] / "proto"          # <repo>/proto in a source checkout
_PROTO = _PROTO_ROOT / "zion" / "ota" / "v1" / "ota.proto"


def _toolchain() -> str:
    """Stubs are only valid for the protobuf runtime they were generated against."""
    from importlib.metadata import PackageNotFoundError, version
    out = []
    for dist in ("protobuf", "grpcio-tools"):
        try:
            out.append(f"{dist}={version(dist)}")
        except PackageNotFoundError:
            out.append(f"{dist}=none")
    return " ".join(out)


def _ensure() -> None:
    out = _GEN / "zion" / "ota" / "v1" / "ota_pb2_grpc.py"
    stamp = _GEN / ".toolchain"
    current = _toolchain()
    fresh = (out.exists() and (not _PROTO.exists() or out.stat().st_mtime >= _PROTO.stat().st_mtime))
    if fresh and (not _PROTO.exists() or (stamp.exists() and stamp.read_text() == current)):
        return                      # also covers a frozen app: gen/ is bundled and proto/ is absent
    if not _PROTO.exists():
        raise RuntimeError("generated gRPC stubs are missing and proto/ is not available")
    _GEN.mkdir(exist_ok=True)
    subprocess.run(
        [sys.executable, "-W", "ignore", "-m", "grpc_tools.protoc", f"-I{_PROTO_ROOT}",
         f"--python_out={_GEN}", f"--grpc_python_out={_GEN}", str(_PROTO)],
        check=True, capture_output=True)
    for d in ("zion", "zion/ota", "zion/ota/v1"):
        (_GEN / d / "__init__.py").touch()
    stamp.write_text(current)


_ensure()
if str(_GEN) not in sys.path:
    sys.path.insert(0, str(_GEN))

from zion.ota.v1 import ota_pb2 as pb          # noqa: E402
from zion.ota.v1 import ota_pb2_grpc as pb_grpc  # noqa: E402

__all__ = ["pb", "pb_grpc"]
