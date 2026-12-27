#!/bin/sh
# Interactive Pi desktop entry. No physical CAN transmission: internal loopback.
cd "$(dirname "$0")/../.." || exit 1
printf 'Arduino + MCP2515: USB and SocketCAN internal loopback tests\n'
status=0
sudo -v && python3 tools/raspberry_pi/test_arduino.py &&
    sudo -n python3 tools/raspberry_pi/socketcan_arduino.py || status=$?
if [ "$status" = 0 ]; then
    printf '\nCAN TESTS PASSED; adapter returned to closed mode.\n'
else
    printf '\nCAN TESTS FAILED (exit %s).\n' "$status"
fi
printf 'Press Enter to close this window.\n'
read -r response
exit "$status"
