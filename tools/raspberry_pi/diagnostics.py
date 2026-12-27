"""Read-only Pi diagnostics. Never opens a serial port or changes CAN state."""
import glob
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import subprocess


def command(args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=10)
        return {"exit_code": result.returncode, "stdout": result.stdout.strip(),
                "stderr": result.stderr.strip()}
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"exit_code": -1, "stdout": "", "stderr": str(error)}


def serial_devices():
    aliases = {}
    for alias in sorted(glob.glob('/dev/serial/by-id/*')):
        aliases.setdefault(os.path.realpath(alias), []).append(alias)
    devices = []
    for port in sorted(glob.glob('/dev/ttyACM*') + glob.glob('/dev/ttyUSB*')):
        probe = command(['udevadm', 'info', '--query=property', '--name=' + port])
        properties = dict(line.split('=', 1) for line in probe['stdout'].splitlines()
                          if '=' in line)
        devices.append({"port": port, "stable_paths": aliases.get(port, []),
                        "accessible": os.access(port, os.R_OK | os.W_OK),
                        "vendor": properties.get('ID_VENDOR_FROM_DATABASE', properties.get('ID_VENDOR', '')),
                        "model": properties.get('ID_MODEL_FROM_DATABASE', properties.get('ID_MODEL', '')),
                        "vendor_id": properties.get('ID_VENDOR_ID', ''),
                        "product_id": properties.get('ID_MODEL_ID', '')})
    return devices


def can_links(kind):
    # Some iproute2 versions emit empty objects for nonmatching links when
    # combining JSON output and `type`. Filter the full structured list here.
    result = command(['ip', '-j', '-details', 'link', 'show'])
    if result['exit_code'] == 0:
        try:
            links = json.loads(result['stdout'])
            result['stdout'] = json.dumps([
                link for link in links
                if link.get('linkinfo', {}).get('info_kind') == kind
            ])
        except (ValueError, TypeError, AttributeError) as error:
            result.update(exit_code=-1, stderr='Invalid ip JSON: ' + str(error))
    return result


def snapshot():
    model = Path('/proc/device-tree/model')
    release = Path('/etc/os-release')
    return {
        "hostname": socket.gethostname(), "system": platform.system(),
        "architecture": platform.machine(), "python": platform.python_version(),
        "model": model.read_text().rstrip('\0') if model.exists() else '',
        "os_release": release.read_text() if release.exists() else '',
        "tools": {name: shutil.which(name) for name in
                  ('python3', 'ip', 'candump', 'cansend', 'slcand', 'scp',
                   'qemu-system-x86_64', 'gcc', 'pkg-config')},
        "tkinter": importlib.util.find_spec('tkinter') is not None,
        "socketcan_api": hasattr(socket, 'AF_CAN'),
        "can_interfaces": can_links('can'),
        "virtual_can_interfaces": can_links('vcan'),
        "serial_devices": serial_devices(),
        "display": {name: os.environ.get(name) for name in
                    ('DISPLAY', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR')},
    }


if __name__ == '__main__':
    print(json.dumps(snapshot(), indent=2, ensure_ascii=False))
