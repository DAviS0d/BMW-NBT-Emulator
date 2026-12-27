#!/bin/sh
set -eu
[ "$(uname -s)" = Linux ] && [ "$(uname -m)" = aarch64 ] || {
    echo 'Expected Linux ARM64 on the Raspberry Pi' >&2; exit 1;
}
# No SSH/network settings, boot overlays, serial ports or physical CAN are changed.
sudo -n env DEBIAN_FRONTEND=noninteractive apt-get update
sudo -n env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends python3 python3-tk python3-venv \
    python3-can python3-serial can-utils iproute2 qemu-system-x86 \
    build-essential pkg-config libegl1-mesa-dev libgles2-mesa-dev \
    arduino-builder arduino-core-avr avrdude gcc-avr avr-libc git
# Keep the third-party library in the Pi checkout, pinned to the tested revision.
cd "$(dirname "$0")/../.."
mkdir -p vendor
if [ ! -d vendor/MCP_CAN_lib ]; then
    git clone https://github.com/coryjfowler/MCP_CAN_lib.git vendor/MCP_CAN_lib
    git -C vendor/MCP_CAN_lib checkout 34807287506afc6b4aef7c577392c1c4e32d1b45
fi
if [ ! -d vendor/autowp-mcp2515 ]; then
    git clone https://github.com/autowp/arduino-mcp2515.git vendor/autowp-mcp2515
    git -C vendor/autowp-mcp2515 checkout 737f0d536770dc7182bc18e0168f38a810f710a8
fi
