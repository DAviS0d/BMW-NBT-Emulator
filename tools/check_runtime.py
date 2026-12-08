"""Report native QEMU/renderer configuration on Windows and Linux."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "work/graphics-port/qemu"))
import runtime_platform as host


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accelerator", choices=("auto", "tcg", "kvm", "whpx"), default="auto")
    parser.add_argument("--json", action="store_true", help="Print structured output (the default)")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = {"platform": sys.platform, "renderer": str(host.renderer_path()),
              "renderer_exists": host.renderer_path().is_file()}
    failed = False
    try:
        report["qemu"] = str(host.qemu_path())
        report["accelerator"], report["reason"] = host.select_accelerator(args.accelerator)
        if host.WINDOWS:
            detail = subprocess.run(
                [sys.executable, str(ROOT / "tools/check_hypervisor.py"), "--json"],
                capture_output=True, text=True, timeout=60, creationflags=host.NO_WINDOW)
            report["windows_diagnostics"] = json.loads(detail.stdout)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        report["error"] = str(error)
        failed = True
    text = json.dumps(report, indent=2)
    print(text)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
