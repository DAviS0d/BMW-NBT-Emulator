"""Host services shared by the Windows and Linux runtime."""
import ctypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

WINDOWS = sys.platform == "win32"
ROOT = Path(__file__).resolve().parents[3]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ANGLE = ROOT / "work/graphics-port/host/angle/angle-x64/bin"


def qemu_path():
    override = os.environ.get("NBT_QEMU")
    if override:
        found = shutil.which(override)
        if not found:
            raise FileNotFoundError(f"NBT_QEMU executable not found: {override}")
        return Path(found).resolve()
    if WINDOWS:
        return ROOT / "work/emulation-tools/qemu-portable/qemu-system-x86_64.exe"
    found = shutil.which("qemu-system-x86_64")
    if not found:
        raise FileNotFoundError("Install qemu-system-x86 (or set NBT_QEMU).")
    return Path(found).resolve()


def renderer_path():
    return Path(os.environ.get("NBT_RENDERER", str(
        ROOT / "work/bridge-v2/host" / ("nbt-glhost-v2.exe" if WINDOWS else "nbt-glhost-v2")
    ))).resolve()


def dependency_errors(paths):
    errors = []
    for path in paths:
        path = Path(path)
        if path.name == "shader-cache":
            if not path.is_dir() or not any(path.glob("*.glsl")):
                errors.append(f"{path}: missing firmware-derived GLSL shader cache")
        elif not path.is_file():
            errors.append(f"{path}: missing required file")
        else:
            with path.open("rb") as stream:
                if stream.read(80).startswith(b"version https://git-lfs.github.com/spec/v1"):
                    errors.append(f"{path}: Git LFS pointer, actual file content is missing")
    return errors


def process_identity(pid):
    if not isinstance(pid, int) or pid <= 0:
        raise ProcessLookupError("Invalid process ID")
    if not WINDOWS:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        if fields[0] == "Z":
            raise ProcessLookupError("Process has exited")
        return int(fields[19])
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.GetProcessTimes.argtypes = [ctypes.c_void_p] * 5
    kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        raise ProcessLookupError("Cannot open process")
    try:
        times = [ctypes.c_uint64() for _ in range(4)]
        exit_code = ctypes.c_uint32()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(exit_code)) or exit_code.value != 259:
            raise ProcessLookupError("Process has exited")
        if not kernel.GetProcessTimes(handle, *[ctypes.byref(v) for v in times]):
            raise OSError("Cannot query process lifetime")
        return times[0].value
    finally:
        kernel.CloseHandle(handle)


def process_alive(pid, identity=None):
    try:
        actual = process_identity(pid)
        return identity is None or actual == identity
    except (OSError, ValueError, IndexError):
        return False


def probe_accelerator(accelerator, qemu=None):
    allowed = ("tcg", "whpx") if WINDOWS else ("tcg", "kvm")
    if accelerator not in allowed:
        return False, f"{accelerator} is not available on {sys.platform}"
    command = [str(qemu or qemu_path()), "-machine", "pc", "-accel",
               "kvm,kernel-irqchip=on" if accelerator == "kvm" else accelerator,
               "-cpu", "qemu32", "-m", "64M", "-smp", "1",
               "-display", "none", "-nodefaults", "-S", "-monitor", "none", "-serial", "none"]
    try:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   creationflags=NO_WINDOW)
    except OSError as error:
        return False, str(error)
    try:
        try:
            _, stderr = process.communicate(timeout=1)
            return False, stderr.decode(errors="replace").strip() or "QEMU exited during initialization"
        except subprocess.TimeoutExpired:
            return True, f"QEMU initialized {accelerator}"
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            process.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()


def select_accelerator(requested="auto"):
    hardware = "whpx" if WINDOWS else "kvm"
    selected = hardware if requested == "auto" else requested
    ok, detail = probe_accelerator(selected)
    if ok:
        return selected, detail
    if requested != "auto":
        raise RuntimeError(f"Cannot use {requested}: {detail}")
    ok, software_detail = probe_accelerator("tcg")
    if not ok:
        raise RuntimeError(f"Cannot initialize {hardware}: {detail}; TCG: {software_detail}")
    return "tcg", f"{hardware} unavailable: {detail}; using TCG"


def retry_with_tcg(requested, selected, result, stopping=False):
    return (requested == "auto" and selected != "tcg" and not stopping
            and not result.get("startup_ready") and (
                result.get("infrastructure_fault") or
                result.get("hmi", {}).get("crash_signal") or
                result.get("hmi", {}).get("exit_code") is not None))


def gui_python(python=None):
    python = Path(python or sys.executable)
    candidate = python.with_name("pythonw.exe")
    return candidate if WINDOWS and candidate.is_file() else python


def open_folder(path):
    if WINDOWS:
        os.startfile(str(path))
    else:
        subprocess.Popen(["xdg-open", str(path)], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accelerator", choices=("auto", "tcg", "kvm", "whpx"), default="auto")
    args = parser.parse_args()
    selected, reason = select_accelerator(args.accelerator)
    print(json.dumps({"platform": sys.platform, "qemu": str(qemu_path()),
                      "renderer": str(renderer_path()), "accelerator": selected, "reason": reason},
                     indent=2))


if __name__ == "__main__":
    main()
