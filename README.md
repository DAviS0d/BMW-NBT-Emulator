# BMW NBT Emulator

**Freeware | Source-available (PolyForm Strict 1.0.0) | Work in Progress**

An independent project bringing the original BMW NBT iDrive experience to Windows.

## Preview 

A preview of the BMW NBT Emulator interface.

![Original main menu running in the emulator](docs/screenshots/meniu-principal.png)

![M startup animation (EVA), chosen from the vehicle coding](docs/screenshots/pornire-m.png)

## About

BMW NBT Emulator is a Windows-based project developed to bring the original BMW NBT infotainment experience to personal computers.

Unlike traditional interface recreations, this project aims to run the original BMW NBT software environment, preserving the authentic look, behavior, animations, and functionality of the iDrive system.

Our goal is to create an immersive and interactive BMW infotainment experience for automotive enthusiasts, developers, and simulator builders.

Technically, the original firmware (`HU_NBT 003_009_004`, Intel side: QNX 6.5 x86 with the `HmiMain3D` interface) runs unmodified in QEMU. Its GLES graphics are forwarded to a Windows renderer (ANGLE) through our own bridge.


## What works

The optional integrated profile adds a desktop launcher, local web controls,
cached boot preparation, simulated native Sport displays, and an OEM-inspired
OpenStreetMap display opened from the original Navigation entry. Build it with
`py -3.12 tools/build_native_profile.py`, then run `RUN_NBT.cmd`.
See [integration setup and verified limits](docs/NATIVE_INTEGRATION.md).
CarPlay/Android Auto entries are experimental; CarPlay connection work is postponed.

- The original QNX kernel and the original `HmiMain3D` interface at 1280×480.
- The main menu and its pages (Settings, Vehicle information, Telephone, Radio, Multimedia…).
- iDrive control from the keyboard or the on-screen buttons: rotate, OK, Back, Menu, tilt, OPTION, RADIO / MEDIA / NAV / TEL. The native key codes come from the firmware.
- The startup animation or splash (M logo, BMW, black screen), chosen from the vehicle coding.
- Smooth menu animations, about 12 ms per active frame with Windows Hypervisor Platform acceleration.

Not working yet: navigation (map engine), telephone, original audio, original Bluetooth, real CAN/MOST, and the Jacinto processor.

## Project Goals

- **Original BMW NBT Experience** — Bring the authentic BMW NBT iDrive interface to Windows.
- **iDrive Controller Support** — Navigate through the system using keyboard controls, virtual inputs, or compatible physical controllers.
- **Vehicle Data Simulation** — Simulate vehicle information, including engine RPM, speed, ignition, gear selection, lighting, and vehicle status.
- **Visual Fidelity** — Preserve the original graphics, animations, transitions, and overall iDrive appearance.
- **Performance and Stability** — Optimize the experience for smooth and reliable operation on Windows.

## Our Vision

We want to make the original BMW NBT experience accessible outside its original automotive environment.

The project is intended for automotive enthusiasts, educational purposes, electronics experimentation, infotainment research, and custom vehicle simulators.

Our long-term vision is to provide a flexible and realistic platform that combines the original BMW infotainment experience with simulated and real-world vehicle data.

## Requirements

### Windows development / Raspberry Pi runtime

The original NBT main menu and native keyboard navigation now also run on
Raspberry Pi 4 ARM64, using QEMU TCG and the native Linux EGL/GLES renderer.
The Pi port has its own desktop launcher; the Windows instructions below still
apply to the existing Windows version. Cold boot on the tested Pi takes about
100 seconds. See [Raspberry Pi setup and verified limits](docs/RASPBERRY_PI.md).
Arduino connects by USB to the Pi. The DiyMore MCP2515 USB/SocketCAN adapter passed
internal hardware loopback tests; the RXB1 workaround and remaining physical-bus
limits are documented in the Pi guide. No external CAN device is connected yet.

- Windows 10/11 x64 with **Windows Hypervisor Platform** enabled (Windows Features → "Windows Hypervisor Platform").
- **Python 3** with Tkinter, through the `py` launcher (from python.org). Tested with Python 3.14.
- **Pillow** (listed in `requirements.txt`): the launcher installs it automatically on first start if it is missing (manually: `py -3 -m pip install -r requirements.txt`). It draws each frame about 3× faster than Tk alone; without it the viewer still works through Tk. Developer tools and tests: `requirements-dev.txt`.
- A graphics card with Direct3D 11.

QEMU 11.1.0 and ANGLE are included (see `NOTICE.md`).

## Firmware

The emulator expects the firmware-derived files **at exactly these paths**. If any required file is missing, `RUN_NBT.cmd` does not start the VM and shows a window listing the missing files.

| File / folder | What it is | Required |
|---|---|---|
| `work/bridge-v2/ifs/walthread_keyboard_dma_v2_prio.ifs` | emulation IFS image (NBT firmware + the emulator's adapters) | yes |
| `outputs/NBT_emulation_research/btld_00001275/Intel/fs/sda2/appimage.ifs` | original `appimage.ifs`, used by the loader as reference | yes |
| `work/graphics-port/host/shader-cache/` | GLSL shaders recovered from the firmware's shader cache | yes |
| `work/graphics-port/syset-native/hmi_native_coding_schema.json` | coding descriptors from `HmiMain3D` (startup screen) | no |
| `outputs/NBT_files/00001e6b/Intel/fs/sda0/repository/istep/opt/car/data/eva/images/` | EVA startup resources (`eva_splash_*.png`, `eva_ani_*.pdds`) | no |

Without the optional files, the emulator starts without the startup screen. The firmware belongs to BMW AG / Harman / NVIDIA.

## Installation on Windows

1. Install [Git for Windows](https://gitforwindows.org/) and make sure `git lfs version` works in PowerShell. If Git LFS is missing, [install it](https://git-lfs.com/).
2. Install [Python 3 for Windows](https://www.python.org/downloads/windows/) with Tkinter and the `py` launcher. Run `py -3 -m tkinter` to check the installation. A small Tk window should open.
3. Enable **Windows Hypervisor Platform** in **Turn Windows features on or off**, then restart Windows if prompted.
4. Open PowerShell in the folder where you want to install the emulator and run:

   ```powershell
   git lfs install
   git clone https://github.com/DAviS0d/BMW-NBT-Emulator.git
   cd BMW-NBT-Emulator
   git lfs pull
   ```

   Git LFS downloads about 0.7 GB, including the boot image. Do not use GitHub's **Download ZIP**: it contains small pointer files in place of these downloads, and the emulator cannot start from them.

   The files come from the project's own server. If it is offline, try GitHub's copy, which may be over its download limit:

   ```powershell
   git -c lfs.url=https://github.com/DAviS0d/BMW-NBT-Emulator.git/info/lfs lfs pull
   ```

   Caches and old build outputs are skipped (see `.lfsconfig`); the emulator recreates the ones it needs.

5. Double-click `RUN_NBT.cmd` in the `BMW-NBT-Emulator` folder and choose **Start BMW emulator**. The launcher installs Pillow on first start if it is missing. To install it manually, run `py -3 -m pip install -r requirements.txt` from the project folder.

If the viewer lists missing files, check the paths in [Firmware](#firmware). If you cloned the repository before installing Git LFS, run `git lfs install` and `git lfs pull` from the project folder.

## How to run

Double-click:

```
outputs\NBT_live_viewer\RUN_NBT.cmd
```

The first image appears after about 15 s. The keyboard becomes active after about 100 s (message "Tastatura conectata"). On the first start, the startup animation is decoded in the background (about 20 s); from the next start it plays animated.

### Keys

| Key | iDrive action |
|---|---|
| ↑ / ↓, mouse wheel | rotate |
| Enter | OK (push) |
| Esc, Backspace | BACK |
| M, F1 | MENU |
| ← / → | tilt left / right |
| Shift+↑ / Shift+↓ | tilt up / down |
| O | OPTION |
| F2 / F3 / F4 / F5 | RADIO / MEDIA / NAV / TEL |

## Reporting bugs

Open an issue on GitHub ("Issues" → "New issue") with:

1. what you did and what happened (with a screenshot, if possible);
2. your Windows version, Python version and graphics card;
3. the file `work/graphics-port/hmi-runner/viewer-runs/<latest>/verification.json`;
4. from `work/graphics-port/hmi-runner/runs/<latest run>/`: `serial_com1.log` and `relay/renderer-stderr.log`.

## Credits

- **QEMU** — virtual machine emulation (GPL-2.0).
- **ANGLE** — OpenGL ES on top of Direct3D on Windows (BSD-3-Clause).
- **qemu-mhi2** (iscle) — the idea and first prototype of GLES forwarding this project started from. The current bridge is a clean-room reimplementation and contains no qemu-mhi2 code.
- **DoomGeneric** (ozkl) — used in a separate DOOM experiment, not included here.
- **netdog** ([netdogy](https://github.com/netdogy/BMW-NBT-Emulator)) — the 64-bit TSC calibration and QNX `qtime` handoff fix, so the emulator also starts on host processors faster than 4.29 GHz, with its Unicorn regression test.

## Developers

Developed collaboratively by:

- [davisod](https://github.com/DAviS0d)
- [JEtsKi](https://github.com/JEtsKi8271)

## License

Copyright © 2026 davisod & JEtsKi.

The project's own code is licensed under **PolyForm Strict 1.0.0** (`LICENSE`): free for any noncommercial purpose; distribution, modification and derivative works are not permitted. Third-party components keep their own licenses (`NOTICE.md`). The BMW firmware and trademarks are not covered by this license.

## Disclaimer

BMW NBT Emulator is an independent, unofficial enthusiast project and is not affiliated with, sponsored by, or endorsed by BMW AG.

BMW, NBT, iDrive, and related trademarks are the property of their respective owners.

The project does not distribute proprietary BMW firmware or software without the necessary permissions.
