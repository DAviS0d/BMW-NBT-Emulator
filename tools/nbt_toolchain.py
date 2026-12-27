"""Discover the native Zig compiler used for the freestanding QNX adapters."""
from functools import lru_cache
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess

from lfs_pointer import is_downloaded

ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def zig_path():
    override = os.environ.get("NBT_ZIG")
    bundled = ROOT / "work/graphics-port/toolchain/zig-x86_64-windows-0.15.2/zig.exe"
    if override:
        candidate = shutil.which(override)
        if not candidate:
            raise FileNotFoundError(f"NBT_ZIG executable not found: {override}")
    elif os.name == "nt" and is_downloaded(bundled):
        candidate = bundled
    else:
        candidate = shutil.which("zig")
    if not candidate:
        module = importlib.util.find_spec("ziglang")
        if module and module.origin:
            candidate = Path(module.origin).parent / "zig"
    if not candidate or not Path(candidate).is_file():
        raise FileNotFoundError(
            "Guest adapter builds need Zig 0.15.2. Install it on PATH, set NBT_ZIG, "
            "or install ziglang==0.15.2 in the Python virtual environment.")
    version = subprocess.check_output([str(candidate), "version"], text=True).strip()
    if version != "0.15.2":
        raise RuntimeError(f"Guest adapter builds require Zig 0.15.2, found {version}")
    return str(Path(candidate).resolve())
