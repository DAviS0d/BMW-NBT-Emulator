#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
sketch="${1:-arduino_can}"
case "$sketch" in *[!a-z_]*|'') echo 'Invalid sketch name' >&2; exit 1;; esac
build=arduino-build
if [ "$sketch" != arduino_can ]; then build="$sketch-build"; fi
mkdir -p "outputs/raspberry-pi/$build"
python3 - "$sketch" <<'PY'
from pathlib import Path
import shutil
import sys
source = Path('vendor/MCP_CAN_lib')
dest = Path('outputs/raspberry-pi/arduino-libraries/MCP_CAN_lib')
shutil.copytree(source, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns('.git', 'examples'))
# Conservative SPI clock for the Uno/shield connection; keep the pinned vendor
# checkout intact. This changes SPI transport timing, not CAN bus bitrate.
path = dest / 'mcp_can.cpp'
text = path.read_text()
if 'SPISettings(10000000,' not in text:
    raise SystemExit('Unexpected MCP_CAN source; review SPI clock patch')
path.write_text(text.replace('SPISettings(10000000,', 'SPISettings(1000000,'))
if sys.argv[1] == 'arduino_can_autowp_probe':
    shutil.copytree(Path('vendor/autowp-mcp2515'),
                    Path('outputs/raspberry-pi/arduino-libraries/autowp-mcp2515'),
                    dirs_exist_ok=True, ignore=shutil.ignore_patterns('.git', '.settings', 'examples'))
PY
arduino-builder -compile -hardware /usr/share/arduino/hardware \
    -tools /usr/bin -libraries "$PWD/outputs/raspberry-pi/arduino-libraries" \
    '-prefs=tools.ctags.pattern=/usr/bin/arduino-ctags -u --language-force=c++ -f - --c++-kinds=svpf --fields=KSTtzns --line-directives "{source_file}"' \
    -prefs=compiler.cpp.extra_flags=-DDEBUG_MODE=0 \
    -fqbn arduino:avr:uno -build-path "$PWD/outputs/raspberry-pi/$build" \
    "$PWD/firmware/$sketch/$sketch.ino"
