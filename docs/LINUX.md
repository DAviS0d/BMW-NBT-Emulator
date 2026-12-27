# Linux and WSL2

The same Python application supports Windows and x86_64 Linux. Linux runs native
QEMU and the native EGL/GLES renderer: no Wine, Windows Python or Windows QEMU.
Use a desktop session, or WSL2 with WSLg. Tk uses X11/XWayland, including under
a Wayland desktop. This is not a headless product interface.

## Dependencies

For Ubuntu/Debian, install the following using your normal package-management
workflow (the launcher never invokes sudo):

```sh
sudo apt install python3 python3-venv python3-tk build-essential pkg-config \
    qemu-system-x86 libegl1-mesa-dev libgles2-mesa-dev xdg-utils
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

Use Python 3.12+ where available. Other distributions need equivalent Tk,
QEMU x86, C development, EGL/GLES development and pkg-config packages.

The development runtime used x86_64 WSL2/WSLg, QEMU 10.2.2, Python 3.12.16,
Zig 0.15.2 and Mesa 26.2.7's D3D12 backend. Ubuntu/Debian package instructions
target native desktop sessions, but a separate desktop installation was not
available during this port. Windows backends are retained; Windows desktop
execution likewise requires a separate host.

Build the native renderer:

```sh
python work/bridge-v2/build.py host
python tools/check_runtime.py
python launcher.py
```

`./run_nbt.sh` is a convenience wrapper that uses `.venv/bin/python` when present.
The renderer is built as `work/bridge-v2/host/nbt-glhost-v2`. Windows builds retain
the `.exe` output, bundled toolchain and ANGLE link inputs.

The compiler defaults to `cc` and EGL/GLES flags come from `pkg-config`.
`CC`, `NBT_EGL_CFLAGS` and `NBT_EGL_LIBS` can select an existing custom native
toolchain/library installation. Set both EGL variables when bypassing pkg-config.
`NBT_QEMU` and `NBT_RENDERER` override the native executables.

## Firmware and integrated profile

Supply the authorized firmware image, original reference `appimage.ifs`, and
firmware-derived GLSL cache at the paths in the README's Firmware table.
Source files and Git LFS pointer files are not replacements for these assets.
`git lfs pull` downloads the ones this repository provides.

The original menu does not require rebuilding guest code. To build the optional
integrated image, or apply changed CAFD coding, install native Zig **0.15.2** on
PATH, set `NBT_ZIG` to that executable, or install it in the active environment:

```sh
python -m pip install ziglang==0.15.2
python tools/build_native_profile.py
python work/graphics-port/hmi-runner/viewer.py --native --accelerator auto
```

The profile builder retains the original GLES bridge and writes a separate IFS.
CAFD changes also produce separate cached images, never modify the source image.
Unsupported firmware revisions are rejected by the existing instruction/hash
checks. Without an optional local CAFD, the built-in coding remains in effect
and the viewer reports that the external coding could not be applied.

The integrated Linux profile includes simulator-driven original sport gauges and
the host-rendered OSM map. Phone/Bluetooth transport actions report that they are
unsupported on Linux. This does not implement BMW's original navigation engine.

```sh
python work/graphics-port/hmi-runner/vehicle_sim_cli.py --demo --seconds 60 \
    --output work/graphics-port/hmi-runner/vehicle-state.json
python work/graphics-port/hmi-runner/webui.py
```

The local web interface is at `http://127.0.0.1:8877`; it still controls the desktop
viewer. OSM tiles and OSRM routes need internet. Back returns from the map to HMI.

## Acceleration and display

`auto` probes actual KVM initialization, then uses KVM if available. If unavailable
it reports the reason and uses TCG. An automatic hardware boot that fails to reach
both rendered output and keyboard readiness within its startup bound is stopped
before a single explicit TCG retry. There is no retry loop.

An explicit request never silently changes accelerator:

```sh
python launcher.py --accelerator kvm
python work/graphics-port/hmi-runner/viewer.py --accelerator tcg
python tools/check_runtime.py --accelerator kvm --output runtime-report.json
```

TCG uses the current image and DMA backend; `--software` remains a Windows-only
legacy profile, not the Linux TCG switch. KVM uses the in-kernel IRQ/LAPIC model;
the clock adapter preserves the 64-bit QNX timebase.

KVM needs accessible `/dev/kvm` and host/nested virtualization support. Device
existence alone does not establish that it is usable. Follow your distribution's
normal group/permission setup; do not run the emulator as root or apply blanket
permission changes. WSL installations without usable nested KVM can use TCG.

On WSLg, retain the supplied `DISPLAY`, `WAYLAND_DISPLAY` and Mesa environment.
Do not replace them with a guessed Windows host address. EGL startup errors are
in the renderer log. Mesa `LIBGL_ALWAYS_SOFTWARE=1` is an explicit graphics
fallback, separate from QEMU TCG, and may substantially reduce performance.
The renderer logs the actual GLES implementation.

## Memory and logs

Each Linux VM owns an exclusive mode-0600 `guest.ram` in its private run folder.
QEMU maps this 512 MiB backing file with sharing enabled; allow backing-store
capacity for the guest's working set. The launcher does not assume `/dev/shm` is
large enough. QMP and the process mapping establish the layout before startup.

Only the declared graphics DMA region and telemetry mailbox are exposed through
bounded accessors. Attachments check file identity, process lifetime, protocol
identity and guest bounds. No ptrace settings or cross-process memory permissions
are changed. Ordinary close, Ctrl+C/SIGTERM and startup failures stop owned
children and remove the backing file. An uncatchable kill or host crash can leave
an orphaned run file: establish that its recorded process is no longer running
before manually removing that specific file.

Run logs stay under `work/graphics-port/hmi-runner/runs/` and viewer logs under
`viewer-runs/`. `outputs/NBT_launcher/` contains launcher subprocess output.
The diagnostic JSON contains local paths; review it before sharing.

## Development checks

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s work/graphics-port/hmi-runner/tests -q
python work/bridge-v2/build.py tests
work/bridge-v2/tests/ring_harness
python work/bridge-v2/tests/test_host_e2e.py
python tools/test_clock_adapter.py -q
```

Renderer E2E checks require an available EGL display. Guest/firmware and desktop
integration checks have their separate asset requirements. Docker and ARM64
desktop packaging are deferred; for the Raspberry Pi see [its guide](RASPBERRY_PI.md).
