#!/bin/sh
set -eu
cd "$(dirname "$0")"
# Unique name under the Linux 15-character interface name limit. Never reuse
# or remove an existing interface, and never send a frame on physical CAN.
interface="nbtv$$"
created=0
cleanup() {
    if [ "$created" = 1 ]; then
        sudo -n ip link delete dev "$interface"
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
sudo -n modprobe vcan
sudo -n ip link add dev "$interface" type vcan
created=1
sudo -n ip link set dev "$interface" up
python3 test_vcan.py "$interface"
