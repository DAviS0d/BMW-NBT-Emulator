#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
python3 -m py_compile tools/raspberry_pi/*.py
sh tools/raspberry_pi/test-vcan.sh
sh tools/raspberry_pi/build-renderer.sh
cc -std=c11 -D_GNU_SOURCE -O2 -Wall -Wextra -pthread -I work/bridge-v2/host \
    work/bridge-v2/tests/test_linux_dma.c work/bridge-v2/host/dmaring.c \
    work/bridge-v2/host/logx.c work/bridge-v2/host/idle.c -o outputs/raspberry-pi/bin/test-linux-dma
outputs/raspberry-pi/bin/test-linux-dma
EGL_PLATFORM=surfaceless NBT_GLHOST="$PWD/outputs/raspberry-pi/bin/nbt-glhost" \
    python3 work/bridge-v2/tests/test_host_e2e.py
