"""Install launchers in the Pi user's application menu and Desktop."""
from pathlib import Path
import shutil

root = Path(__file__).resolve().parents[2]
for name, script, title in (('bmw-nbt', 'nbt.py', 'BMW NBT Emulator'),
                             ('bmw-nbt-diagnostics', 'desktop.py', 'BMW NBT Diagnostics'),
                             ('bmw-can-test', 'test-can.sh', 'BMW CAN Loopback Test')):
    # Desktop Entry escaping differs from shell escaping; use quoted absolute
    # paths and escape the characters allowed inside double-quoted Exec args.
    path = str(root / 'tools/raspberry_pi' / script)
    quoted = path.replace('\\', '\\\\').replace('"', '\\"').replace('`', '\\`').replace('$', '\\$').replace('%', '%%')
    terminal = script.endswith('.sh')
    interpreter = '/bin/sh' if terminal else '/usr/bin/python3'
    text = (f'[Desktop Entry]\nType=Application\nName={title}\n'
            f'Exec={interpreter} "{quoted}"\nIcon=applications-multimedia\n'
            f'Terminal={str(terminal).lower()}\nCategories=AudioVideo;\n')
    applications = Path.home() / '.local/share/applications'
    applications.mkdir(parents=True, exist_ok=True)
    desktop = applications / (name + '.desktop')
    if desktop.exists() and desktop.read_text() != text:
        shutil.copyfile(desktop, desktop.with_suffix('.desktop.previous'))
    desktop.write_text(text)
    desktop.chmod(0o755)
    home_desktop = Path.home() / 'Desktop'
    if home_desktop.is_dir():
        target = home_desktop / desktop.name
        if target.exists() and target.read_text() != text:
            shutil.copyfile(target, target.with_suffix('.desktop.previous'))
        shutil.copyfile(desktop, target)
        target.chmod(0o755)
print('DESKTOP_LAUNCHERS_INSTALLED')
