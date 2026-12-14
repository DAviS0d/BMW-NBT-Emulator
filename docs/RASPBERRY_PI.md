# Windows development and Raspberry Pi runtime

Develop in the Windows checkout. Transfer sources/assets over SSH/SCP and run
on the Pi. The user verified `davisod@192.168.5.73` on 2026-11-23; recheck the
address and host identity before connecting. The Pi is never localhost. Arduino
connects by USB to the Pi, not to a Windows COM port.

## Verified on the actual Pi

- Raspberry Pi 4 Model B Rev 1.5, aarch64, 7.6 GiB RAM, Debian 13 / Raspberry Pi
  desktop (labwc), Python 3.13.5 and QEMU 10.0.13.
- The original QNX x86 NBT firmware boots under QEMU TCG. The original BMW menu
  renders at 1280x480 through native EGL/GLES on the Pi V3D GPU.
- The native keyboard queue becomes ready. Acknowledged `down` moves selection
  from Multimedia to Radio; before/after captures were inspected. Cold boot
  takes about 100 seconds. `test_nbt.py` passed.
- Renderer protocol tests pass (`HOST_E2E_PASS`), including replies, pixel
  readback, orientation, invalid records and socket shutdown.
- Linux DMA boundaries and cursor/ring wrap pass (`LINUX_DMA_BOUNDS_AND_WRAP_PASS`).
  Virtual CAN round-trip also passed and removed its temporary interface.
- Uno R3 (`2341:0043`) is detected at `/dev/ttyACM0`, with stable by-id alias and
  access through `dialout`. Flash/EEPROM were backed up before authorized flashing.

The DiyMore MCP2515 shield is now verified at CS D10 / 16 MHz: 1,010 serial
loopback frames and 108 full SocketCAN hardware loopback frames passed, including
standard/extended identifiers, lengths 0-8 and RTR. Linux software echo was disabled
for the SocketCAN test. The temporary interface was removed and the controller
returned to closed mode. Nothing is connected to CAN-H/CAN-L, so external CAN
communication and vehicle/NBT message mapping remain untested.

Evidence stays in ignored `outputs/raspberry-pi/` locally/on the Pi. The successful
NBT input test is `runs/1795466819934312688`, with `before-input.ppm`,
`after-input.ppm`, `input-verification.json`, serial and renderer logs.

## Deploy from PowerShell

```powershell
./tools/raspberry_pi/remote.ps1 -PiHost 192.168.5.73 -Action Probe
py -3 tools/raspberry_pi/prepare_firmware.py
./tools/raspberry_pi/remote.ps1 -PiHost 192.168.5.73 -Action Deploy -WithFirmware
./tools/raspberry_pi/remote.ps1 -PiHost 192.168.5.73 -Action Install
./tools/raspberry_pi/remote.ps1 -PiHost 192.168.5.73 -Action Build
./tools/raspberry_pi/remote.ps1 -PiHost 192.168.5.73 -Action Test
./tools/raspberry_pi/remote.ps1 -PiHost 192.168.5.73 -Action InstallDesktop
```

OpenSSH verifies the known host key and prompts for credentials locally. Unknown
or changed keys stop execution. Credentials are never saved. Linux ARM64 is
checked before each action. APT uses noninteractive sudo and may update dependencies.
SSH, Ethernet/Wi-Fi and boot settings are not modified.

`Deploy` updates selected project files under `~/BMW-NBT-Emulator`. The optional
`-WithFirmware` transfers prepared private firmware-derived assets and verifies
the envelope SHA-256 before replacement. Original firmware files stay intact.
No firmware-derived assets or credentials are committed/published.

## Start NBT on the Pi desktop

Use **BMW NBT Emulator** in the application menu/Desktop, or run in a terminal
on the active Pi desktop:

```sh
python3 ~/BMW-NBT-Emulator/tools/raspberry_pi/nbt.py
```

Wait for cold boot. Up/Down moves selection, Enter selects, Esc/Backspace returns,
M opens Menu, O opens Option, Left/Right tilts, and F2-F5 select Radio/Media/Nav/Tel.
The window has Up, Down, Select, Back, Menu and Option buttons. Closing it stops
only its own QEMU/renderer and releases temporary shared RAM. Duplicate sessions
are refused. Live frames and RAM use `/dev/shm`; logs/final captures persist in
`outputs/raspberry-pi/runs`.

The Pi runner reuses the guest image, opcode executor, shaders and original MTP
input session. Linux transport, frame publication and DMA mapping are implemented
separately from Windows modules. The x86 guest needs TCG on ARM64, not WHPX/ARM KVM.
Menu/input verification does not establish Windows-level speed, original audio,
Bluetooth, navigation engine, projection, physical CAN/MOST or the Windows
integrated extensions. Those remain separate work.

## Repeatable tests

```sh
# Pi, read-only device diagnostics: does not open Arduino.
python3 ~/BMW-NBT-Emulator/tools/raspberry_pi/desktop.py
# Software tests; creates/removes an isolated temporary vcan interface.
sh ~/BMW-NBT-Emulator/tools/raspberry_pi/test-software.sh
# Boot a separate original NBT session; acknowledge input and verify rendering.
python3 ~/BMW-NBT-Emulator/tools/raspberry_pi/test_nbt.py
```

Do not run the NBT input test while the desktop emulator is running. Ordinary
SSH sessions lack desktop display variables/authorization. Run GUI apps from the
Pi desktop, as the desktop user. Serial detection uses `/dev/ttyACM*`,
`/dev/ttyUSB*`, udev properties and `/dev/serial/by-id`; it never opens a port.
Firmware tools require exactly one verified Uno and refuse ambiguity.

## Arduino firmware and current CAN limitation

The user identified the DiyMore CAN-BUS Shield V1.2 style board in a photo,
confirmed a 16 MHz oscillator, and authorized reset/flashing on 2026-11-23.
A pin/register challenge confirmed CS D10 (D9 did not respond), and 768 TX RAM
checks passed. The user confirmed CAN-H/CAN-L are not connected to anything yet.
The future physical bus bitrate is still unknown.

This specific controller returned stale RXB0 payloads on alternating messages.
The baseline issue reproduced with Cory Fowler and autowp drivers at
125/250/500/1000 kbit/s, including after a USB power cycle. The firmware now keeps
RXB0 reserved by setting CANINTF.RX0IF, enables BUKT rollover and reads only RXB1.
Both masks are zero, so all valid identifiers remain accepted. RX0IF is
deliberately never cleared; do not treat it as an ordinary pending message.
This avoids the observed stale data, but reduces the effective hardware queue
to **one RX buffer**. High-load/burst loss performance has not been characterized;
the serial ASCII transport also limits throughput.

`firmware/arduino_can/arduino_can.ino` implements SLCAN at 115200 baud, CR lines.
It boots closed in configuration mode. Commands: `V`, `N`, `F`, diagnostic `X`/`D`,
`C` (closed), `S0..S6/S8` (bitrate), `l` (internal loopback), `L` (listen-only),
`O` (physical normal mode), standard/extended data/RTR. Transmission is rejected
while closed/listening. SD chip select 4 is held high.

MCP_CAN is pinned to `34807287506afc6b4aef7c577392c1c4e32d1b45`. The independent
diagnostic autowp driver is pinned to `737f0d536770dc7182bc18e0168f38a810f710a8`.
Generated library copies use conservative 1 MHz SPI for the production driver;
vendor checkouts remain unchanged. Backups are under
`outputs/raspberry-pi/arduino-backups` on the Pi. Restore only if explicitly requested.

Use **BMW CAN Loopback Test** on the Pi Desktop/application menu to repeat both
hardware tests in a terminal. It can request the local sudo password; no password
is saved. No physical CAN transmission is enabled. The equivalent commands are:

```sh
# Replaces firmware: only with user authorization.
python3 tools/raspberry_pi/flash_arduino.py --authorized
python3 tools/raspberry_pi/test_arduino.py
# Full USB/MCP2515/SocketCAN test in internal loopback; software echo is disabled.
sudo python3 tools/raspberry_pi/socketcan_arduino.py
```

The supervised adapter also supports `--mode listen --bitrate 500000` for passive
reception; 500 kbit/s is an example, not a verified vehicle bitrate. There is no
auto-baud. It owns only its newly attached `nbtcan0`, restoring the closed state
on exit. The loopback adapter path is verified; external receive/transmit is not
verified because no second CAN node is connected. These tests have not transmitted
physical CAN frames. Do not enable physical normal mode or wire a bus without
confirming its bitrate, wiring and termination.

References: [MCP_CAN](https://github.com/coryjfowler/MCP_CAN_lib),
[MCP2515 datasheet](https://ww1.microchip.com/downloads/en/DeviceDoc/MCP2515-Stand-Alone-CAN-Controller-with-SPI-20001801J.pdf),
[MCP2515 errata](https://ww1.microchip.com/downloads/en/DeviceDoc/80000179H.pdf),
[MCP2515 current datasheet](https://ww1.microchip.com/downloads/aemDocuments/documents/APID/ProductDocuments/DataSheets/MCP2515-Family-Data-Sheet-DS20001801K.pdf),
[Linux SLCAN](https://github.com/torvalds/linux/blob/master/drivers/net/can/slcan/slcan-core.c).
