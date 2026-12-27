#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
mkdir -p outputs/raspberry-pi/bin
host=work/bridge-v2/host
cc -std=c11 -D_GNU_SOURCE -O2 -Wall -Wextra -pthread \
    $host/main.c $host/logx.c $host/channel_posix.c $host/dmaring.c \
    $host/idle.c $host/validate.c $host/render.c $host/publish.c \
    $host/shaders.c -lEGL -lGLESv2 \
    -o outputs/raspberry-pi/bin/nbt-glhost
