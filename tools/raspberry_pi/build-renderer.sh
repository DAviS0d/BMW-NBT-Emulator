#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
mkdir -p outputs/raspberry-pi/bin
cc -std=gnu11 -O2 -Wall -Wextra -pthread \
    work/bridge-v2/host/main.c work/bridge-v2/host/linux_platform.c \
    work/bridge-v2/host/linux_channel.c work/bridge-v2/host/dmaring.c \
    work/bridge-v2/host/render.c work/bridge-v2/host/shaders.c \
    work/bridge-v2/host/validate.c -lEGL -lGLESv2 \
    -o outputs/raspberry-pi/bin/nbt-glhost
