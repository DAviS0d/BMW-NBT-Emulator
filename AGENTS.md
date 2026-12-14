# Working environment

- Develop in this Windows checkout. The Raspberry Pi is a separate SSH target,
  never localhost. The user verified `davisod@192.168.5.73` on 2026-11-23;
  recheck its identity and architecture before deployment.
- Use SSH/SCP (or SFTP over SSH) for remote execution and file transfer.
- Runtime target: Raspberry Pi 4, 8 GB, Raspberry Pi OS Desktop ARM64.
  Arduino Uno + CAN-BUS Shield connects by USB to the Pi, not Windows.
- Detect serial devices on the Pi; prefer stable `/dev/serial/by-id` paths.
  A serial device alone does not establish SLCAN firmware compatibility.
- Ask before changing SSH/network settings, firmware, physical CAN configuration,
  hardware, or performing destructive operations. Dependency installation and
  isolated virtual CAN tests are authorized.
- Never commit credentials. Keep the existing Windows emulator usable and report
  unported Windows-specific components explicitly.
- On 2026-11-23 the user confirmed MCP2515 oscillator 16 MHz, CS pin 10 and
  authorized opening/resetting/flashing Arduino ("fa ce vrei"). Do not request
  that approval again. Back up firmware before flashing. Physical CAN bitrate
  and connected devices remain unknown; validate with internal loopback first.
- The user supplied a photo of the DiyMore MCP2515 V1.2-style shield. A live
  SPI challenge confirmed CS D10 and 768 TX RAM checks passed. CAN-H/L have no
  connected device. RXB0 produced stale alternating payloads with two drivers
  at four bitrates, including after power cycling. The verified firmware keeps
  CANINTF.RX0IF set and BUKT enabled to route all receive traffic to RXB1 only.
  Do not clear RX0IF/read RXB0 or use reserved RXM=01/10 modes as a workaround.
  Effective queue depth is one. Serial 1,010-frame and SocketCAN 108-frame tests
  passed (Linux software echo disabled); external bus operation is unverified.
