# © 2026 davisod & JEtsKi
"""Show actual original-NBT renderer frames in a Windows Tk window.

The menu is rendered by the original HMI. Keyboard navigation posts original
controller events to its native queue and waits for the adapter readiness reply.
"""
import argparse
import hashlib
import json
import math
import queue
import re
import sys
import threading
import time
import traceback
import socket
import io
import os
import ctypes
import signal
from datetime import datetime, timezone
from pathlib import Path
import tkinter as tk
from tkinter import ttk
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qemu"))
import runtime_platform as host
try:
    from PIL import Image, ImageTk
except ImportError:
    Image = ImageTk = None

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[2]
# Default profile: the clean-room GLES bridge (work/bridge-v2, docs/RAPORT_CLEANROOM.md),
# i.e. the legacy DMA image with only libnbtgl.so replaced, plus its renderer.
# The _prio image also starts the MTP bridge at priority 13, so the keyboard is
# ready at ~14 s instead of ~98 s (work/bridge-v2/build_ifs_prio.py).
DEFAULT_IFS = WORKSPACE / "work/bridge-v2/ifs/walthread_keyboard_dma_v2_prio.ifs"
NATIVE_IFS = WORKSPACE / "work/bridge-v2/ifs/walthread_keyboard_dma_v2_native.ifs"
DEFAULT_RENDERER = host.renderer_path()
# --legacy / --fast: the previous default DMA image (qemu-mhi2-derived bridge).
LEGACY_IFS = WORKSPACE / "work/graphics-port/guest/walthread_keyboard_dma_navigation_hmi_probe_app12_trace_quiet.ifs"
PREVIOUS_IFS = WORKSPACE / "work/graphics-port/guest/walthread_keyboard_batched_spin_navigation_hmi_probe_app12_trace_quiet.ifs"
SOFTWARE_IFS = WORKSPACE / "work/graphics-port/guest/walthread_keyboard_ready_navigation_hmi_probe.ifs"
NATIVE_CONTROLS = WORKSPACE / "work/graphics-port/native-controls"
# --fast: the legacy DMA image with the bulk-ring/off-path-publication renderer
# (host/perf-batch, docs/RAPORT_PERF_2026-10-30.md).
FAST_RENDERER = WORKSPACE / "work/graphics-port/host/nbt-glhost-dma-fast.exe"
# Everything the default profile needs at run time. Firmware-derived items are
# not in the public repository; the viewer refuses to start without them.
DEFAULT_PROFILE_FILES = (
    DEFAULT_IFS,                                                            # firmware image (v2)
    WORKSPACE / "outputs/NBT_emulation_research/btld_00001275/Intel/fs/sda2/appimage.ifs",  # firmware
    WORKSPACE / "work/graphics-port/host/shader-cache",                     # firmware-derived shaders
    DEFAULT_RENDERER,
    *([host.ANGLE / "libEGL.dll", host.ANGLE / "libGLESv2.dll"] if host.WINDOWS else []),
)
STARTUP_SCREEN = WORKSPACE / "work/startup-analysis"
# tools/apply_coding.py: delivers the user's CAFD (coding/*.ncd) to the firmware.
TOOLS = WORKSPACE / "tools"
sys.path.insert(0, str(TOOLS))
from lfs_pointer import is_downloaded
STARTUP_FRAME_MS = 40
# The v2 renderer draws frames itself into a child window of the display area
# (MHI2_GL_WINDOW, work/bridge-v2/host/present.c); frame.ppm then only feeds
# status and proofs. NBT_TK_DISPLAY=1 keeps the previous file -> Tk display.
NATIVE_DISPLAY_CLASS = "NbtNativeDisplay"
SWP_NOZORDER, SWP_NOACTIVATE, SWP_SHOWWINDOW, SWP_HIDEWINDOW, SWP_ASYNCWINDOWPOS = 0x4, 0x10, 0x40, 0x80, 0x4000
VIEWER_ACTIONS = ("up", "down", "select", "back", "menu", "option", "tilt_left", "tilt_right",
                  "tilt_up", "tilt_down", "radio", "media", "nav", "tel")


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class LiveViewer:
    def __init__(self, root, smoke_seconds=None, software=False, previous=False, fast=False, legacy=False, native=False,
                 accelerator="auto"):
        self.root = root
        self.smoke_seconds = smoke_seconds
        self.software = software
        self.native_extensions = native
        self.active_extension = None
        self.extension_surface = None
        self.extension_photo = None
        self.extension_frame = None
        self.extension_loading = False
        self.extension_last_poll = 0
        import run_hmi
        self.accelerator, self.accelerator_reason = host.select_accelerator("tcg" if software else accelerator)
        print(self.accelerator_reason, flush=True)
        self.accelerator_requested = accelerator
        self.dma_transport = not software and not previous
        self.poll_ms = 16 if self.dma_transport else 33
        if native:
            self.source_ifs, self.renderer_path = NATIVE_IFS, DEFAULT_RENDERER
        elif software or previous:
            self.source_ifs, self.renderer_path = (SOFTWARE_IFS if software else PREVIOUS_IFS), None
        elif fast:
            self.source_ifs, self.renderer_path = LEGACY_IFS, FAST_RENDERER
        elif legacy:
            self.source_ifs, self.renderer_path = LEGACY_IFS, None
        else:
            self.source_ifs, self.renderer_path = DEFAULT_IFS, DEFAULT_RENDERER
        self.messages = queue.Queue()
        self.stop_event = threading.Event()
        self.worker = None
        self.worker_finished = False
        self.worker_result = None
        self.worker_error = None
        self.controller = None
        self.controller_configured = False
        self.controller_cleanup_completed = False
        self.control_buttons = []
        self.run_directory = None
        self.close_requested = False
        self.close_reason = None
        self.first_frame_time = None
        self.last_frame_stamp = None
        self.presentations_seen = False
        self.full_photo = None
        self.display_photo = None
        self.fast_photo = None
        self.last_payload = None
        self.fps_window_start = time.monotonic()
        self.fps_frames = 0
        self.fps_draw_seconds = 0.0
        self.fps = self.draw_ms = self.fps_peak = 0.0
        self.draw_path = "-"
        self.frame_size = None
        self.frame_loads = 0
        self.native_parent = None
        self.native_hwnd = None
        self.native_state = None
        self.native_shown = False
        self.user32 = None
        self.started = time.monotonic()
        self.proof_directory = HERE / "viewer-runs" / f"viewer-{time.time_ns()}"
        self.proof_directory.mkdir(parents=True)
        self.proof = {
            "test": "ACTUAL_ORIGINAL_NBT_LIVE_VIEWER",
            "started_utc": utc_now(), "source_ifs": str(self.source_ifs),
            "accelerator": self.accelerator,
            "accelerator_reason": self.accelerator_reason,
            "frame_publication": "legacy_pixel_writes" if software else "cached_rgb_block",
            "renderer_transport": "bounded_guest_dma" if self.dma_transport else "legacy",
            "renderer": str(self.renderer_path) if self.renderer_path else "default",
            "frame_poll_ms": self.poll_ms,
            "button_hold_seconds": .020 if self.dma_transport else .075,
            "smoke_seconds_after_first_display": smoke_seconds,
            "native_input_enabled": True,
            "controller_configured_event_seen": False,
            "controller_event_counts": {},
            "actual_frame_displayed": False,
            "cleanup_completed": False,
            "events": [],
        }

        root.title("BMW NBT — Live viewer")
        root.configure(background="#101010")
        root.protocol("WM_DELETE_WINDOW", lambda: self.request_close("window_close"))
        screen_width, screen_height = root.winfo_screenwidth(), root.winfo_screenheight()
        self.max_frame_width = max(320, min(1280, screen_width - 96))
        self.max_frame_height = max(180, min(480, screen_height - 220))
        self.proof["screen_dimensions"] = [screen_width, screen_height]
        root.geometry(f"{self.max_frame_width + 28}x{self.max_frame_height + 172}")
        root.minsize(min(640, screen_width - 40), min(320, screen_height - 60))

        top = tk.Frame(root, background="#101010")
        top.pack(fill="x", padx=14, pady=(10, 6))
        tk.Label(top, text="BMW NBT · Live original firmware display",
                 background="#101010", foreground="#f0f0f0", font=("Segoe UI", 12)).pack(side="left")
        self.stop_button = ttk.Button(top, text="Stop", command=self.request_stop)
        self.stop_button.pack(side="right")
        # CAFD notices, in the title bar so the 1280x480 display keeps its size.
        self.coding_note = tk.Label(top, text="", background="#101010", foreground="#ffb020",
                                    font=("Segoe UI", 10, "bold"))
        self.coding_note.pack(side="left", padx=(16, 0))
        frame = tk.Frame(root, background="black", width=self.max_frame_width,
                         height=self.max_frame_height)
        frame.pack(fill="both", expand=True, padx=14)
        frame.pack_propagate(False)
        self.display_frame = frame
        self.image_label = tk.Label(frame, text="Starting QNX and the original interface…",
                                    background="black", foreground="#b8b8b8", font=("Segoe UI", 11))
        self.image_label.place(relx=.5, rely=.5, anchor="center")
        self._start_startup_screen()
        controls = tk.Frame(root, background="#101010")
        controls.pack(fill="x", padx=14, pady=(8, 0))
        for label, action in (("↑", "up"), ("↓", "down"), ("OK", "select"),
                              ("Back", "back"), ("Menu", "menu")):
            button = ttk.Button(controls, text=label, width=9, state="disabled", takefocus=False,
                                command=lambda name=action: self._send_action(name, "button"))
            button.pack(side="left", padx=(0, 6))
            button.bind("<Return>", lambda event: self._send_action("select", "keyboard"))
            self.control_buttons.append(button)
        self.controller_note = tk.StringVar(value="Waiting for the keyboard adapter…")
        tk.Label(controls, textvariable=self.controller_note, background="#101010",
                 foreground="#b8b8b8", anchor="w", font=("Segoe UI", 9)).pack(side="left", padx=(5, 0))
        # Remaining iDrive controls: tilt and console keys (native key codes in session.py).
        extra = tk.Frame(root, background="#101010")
        extra.pack(fill="x", padx=14, pady=(6, 0))
        for label, action in (("◀", "tilt_left"), ("▶", "tilt_right"), ("▲", "tilt_up"),
                              ("▼", "tilt_down"), ("OPTION", "option"), ("RADIO", "radio"),
                              ("MEDIA", "media"), ("NAV", "nav"), ("TEL", "tel")):
            button = ttk.Button(extra, text=label, width=7, state="disabled", takefocus=False,
                                command=lambda name=action: self._send_action(name, "button"))
            button.pack(side="left", padx=(0, 6))
            self.control_buttons.append(button)
        self.status = tk.StringVar(value="Starting… Waiting for the first rendered frame.")
        tk.Label(root, textvariable=self.status, background="#101010", foreground="#d0d0d0",
                 anchor="w", font=("Segoe UI", 9)).pack(fill="x", padx=14, pady=(7, 0))
        tk.Label(root, text="↑ / ↓ or mouse wheel · Enter = OK · Esc/Backspace = Back · M = Menu · "
                            "← / → = tilt (Shift+↑/↓ up/down) · O = Option · "
                            "F1 Menu · F2 Radio · F3 Media · F4 Nav · F5 Tel",
                 background="#101010", foreground="#999999", anchor="w", font=("Segoe UI", 9)).pack(
                     fill="x", padx=14, pady=(3, 10))
        for sequence, action in (("<Up>", "up"), ("<Down>", "down"), ("<Return>", "select"),
                                 ("<Escape>", "back"), ("<m>", "menu"), ("<M>", "menu"),
                                 ("<BackSpace>", "back"), ("<o>", "option"), ("<O>", "option"),
                                 ("<Left>", "tilt_left"), ("<Right>", "tilt_right"),
                                 ("<Shift-Up>", "tilt_up"), ("<Shift-Down>", "tilt_down"),
                                 ("<F1>", "menu"), ("<F2>", "radio"), ("<F3>", "media"),
                                 ("<F4>", "nav"), ("<F5>", "tel")):
            root.bind(sequence, lambda event, name=action: self._send_action(name, "keyboard"))
        root.bind("<MouseWheel>", self._wheel)
        self.image_label.bind("<Button-1>", self._click)
        self._event("window_created")
        if (sys.platform == "win32" and self.renderer_path == DEFAULT_RENDERER and
                os.environ.get("NBT_TK_DISPLAY") != "1"):
            try:
                user32 = ctypes.WinDLL("user32", use_last_error=True)
                user32.FindWindowExW.restype = ctypes.c_void_p
                user32.FindWindowExW.argtypes = (ctypes.c_void_p, ctypes.c_void_p,
                                                 ctypes.c_wchar_p, ctypes.c_wchar_p)
                user32.SetWindowPos.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint)
                user32.IsWindow.argtypes = (ctypes.c_void_p,)
                root.update_idletasks()
                self.native_parent = frame.winfo_id()
                self.user32 = user32
            except (OSError, AttributeError, tk.TclError):
                self.native_parent = None
        self.proof["native_display_requested"] = self.native_parent is not None
        self.worker = threading.Thread(target=self._run_vm, name="original-nbt-vm", daemon=False)
        self.worker.start()
        root.after(self.poll_ms, self._poll)

    def _event(self, name, **details):
        self.proof["events"].append({"event": name, "elapsed_seconds": time.monotonic() - self.started,
                                    **details})

    def _run_vm(self):
        result = None
        error_message = None
        attempt_stop = None
        try:
            if self.stop_event.is_set():
                result = {"stop_reason": "cancelled_before_launch"}
                return
            import run_hmi
            sys.path.insert(0, str(NATIVE_CONTROLS))
            from session import NativeInputSession
            from kombi import KombiPeripheral
            def ready(info):
                self.messages.put(("ready", info))
                if not self.stop_event.is_set():
                    self.controller = NativeInputSession(
                        info, attempt_stop,
                        shutdown_event=self.stop_event,
                        on_event=lambda event: self.messages.put(("controller", event)),
                        rotary_version=1,
                        native_extension=self.native_extensions,
                        # Emulated F-series MOST cluster: units, language (and clock).
                        extra_peripherals=(KombiPeripheral(info['run_directory']),),
                        button_hold_seconds=.020 if self.dma_transport else .075,
                        button_release_gap_seconds=0 if self.dma_transport else .075)
                    self.controller.start()
            source_ifs = self._coded_ifs()
            if self.stop_event.is_set():
                result = {"stop_reason": "cancelled_before_launch"}
                return
            for attempt in range(2):
                attempt_stop = threading.Event()
                try:
                    result = run_hmi.run(
                        source_ifs, seconds=3600, transport="virtio", input_port=0,
                        virtio_port=1, input_virtio=True, keyboard_hal=True,
                        synchronize_clock=False, instruction_counting=False,
                        stop_event=self.stop_event,
                        on_ready=ready, idle_sleep=True,
                        capture_protocol=False, retain_boot_image=False,
                        accelerator=self.accelerator,
                        direct_renderer=not self.software,
                        block_publication=not self.software,
                        dma_transport=self.dma_transport,
                        renderer_path=self.renderer_path,
                        renderer_env={"MHI2_GL_WINDOW": str(self.native_parent)} if self.native_parent else None,
                        startup_timeout=120 if self.accelerator != "tcg" else None)
                finally:
                    attempt_stop.set()
                    if self.controller is not None:
                        self.controller.join(timeout=5)
                if attempt == 0 and host.retry_with_tcg(
                        self.accelerator_requested, self.accelerator, result, self.stop_event.is_set()):
                    if self.controller is not None and self.controller.thread.is_alive():
                        raise RuntimeError("Cannot retry while the previous input session is still running")
                    reason = (result.get('collector_error') or result['stop_reason'])
                    self.messages.put(("accelerator_fallback", f"{self.accelerator} startup failed: {reason}; retrying with TCG"))
                    self.accelerator = "tcg"
                    self.controller = None
                    continue
                break
        except BaseException as error:
            detail = traceback.format_exc()
            (self.proof_directory / "worker-error.txt").write_text(detail, encoding="utf-8")
            error_message = {"error": repr(error), "traceback": detail}
        finally:
            self.stop_event.set()
            if attempt_stop is not None:
                attempt_stop.set()
            try:
                if self.controller is not None:
                    self.controller.join(timeout=5)
                    self.controller_cleanup_completed = not self.controller.thread.is_alive()
                else:
                    self.controller_cleanup_completed = True
            except Exception as cleanup_error:
                self.controller_cleanup_completed = False
                if error_message is None:
                    error_message = {"error": "Controller cleanup: " + repr(cleanup_error)}
            if error_message:
                self.messages.put(("error", error_message))
            elif result is not None:
                self.messages.put(("done", result))

    def _coded_ifs(self):
        """The selected IFS carrying the user's CAFD coding. A changed CAFD makes
        tools/apply_coding.py rebuild the image once; on failure the built-in
        coding is used and the reason is shown."""
        try:
            sys.path.insert(0, str(TOOLS))
            from apply_coding import coded_ifs
            image, status = coded_ifs(self.source_ifs,
                                      on_rebuild=lambda: self.messages.put(("coding", "rebuilding")))
        except Exception as error:
            (self.proof_directory / "coding-error.txt").write_text(traceback.format_exc(), encoding="utf-8")
            self.messages.put(("coding_error", f"{type(error).__name__}: {error}"))
            return self.source_ifs
        self.proof["coded_ifs"] = str(image)
        self.messages.put(("coding", status))
        return image

    def _show_coding(self, status):
        self.proof["coding_status"] = status
        self._event("coding_" + status)
        if status == "rebuilding":
            self.coding_note.configure(foreground="#ffb020",
                                       text="⚠ CAFD changed – rebuilding the firmware image with the new coding. "
                                            "This start takes longer.")
            self.status.set("CAFD changed: applying the new coding to the firmware image…")
        elif status == "rebuilt":
            self.coding_note.configure(foreground="#7fd07f", text="CAFD changed – new coding applied.")
            self.root.after(15000, lambda: self.coding_note.configure(text=""))
        elif status == "cached":
            self.coding_note.configure(foreground="#7fd07f", text="Modified CAFD coding active.")
            self.root.after(8000, lambda: self.coding_note.configure(text=""))

    # Startup screen: the emulator does not run EVA (NBTCarHUOne), which shows the
    # coded startup animation/splash on the car. Reproduce its choice from the
    # user's NCD with the original EVA resources until the HMI draws real content.
    def _start_startup_screen(self):
        self.startup_active = False
        self.startup_frames = []
        self.startup_splash = None
        try:
            sys.path.insert(0, str(STARTUP_SCREEN))
            from startup_screen import startup_screen, prepare_frames
            choice = startup_screen(1280, 480)
        except Exception as error:
            choice = {"error": repr(error)}
        self.proof["startup_screen"] = {k: v for k, v in choice.items() if k != "frames"}
        self.proof["startup_screen"]["animation_frames"] = len(choice.get("frames", []))
        if choice.get("error") and not choice.get("type"):
            return
        self.startup_active = True
        if choice["type"] == "black":
            self.image_label.configure(text="", image="")
            return
        if choice["type"] == "animation":
            self.startup_frames = choice.get("frames", [])
            if not self.startup_frames and choice.get("animation_source"):
                # First start: decode the original animation in the background
                # (about 20 s); this start shows the splash, later starts animate.
                threading.Thread(target=prepare_frames, args=(choice,), name="eva-frames",
                                 daemon=True).start()
                self._event("startup_animation_decoding_started", source=choice["animation_source"])
        try:
            self.startup_splash = self._startup_photo(choice["splash"]) if choice.get("splash") else None
        except tk.TclError as error:
            self.proof["startup_screen"]["load_error"] = str(error)
            return
        self._event("startup_screen_shown", type=choice["type"], emblem=choice.get("emblem"),
                    animation_frames=len(self.startup_frames))
        self._play_startup_frame(0)

    def _startup_photo(self, path):
        photo = tk.PhotoImage(master=self.root, file=path)
        # Smaller EVA resources (800x300 splash) are stretched to 1280x480 by
        # the exact ratio, e.g. zoom 8 / subsample 5; animation frames already are.
        group = math.gcd(photo.width(), 1280)
        if photo.width() < 1280 and photo.height() * 1280 == 480 * photo.width():
            photo = photo.zoom(1280 // group).subsample(photo.width() // group)
        divisor = max(1, math.ceil(photo.width() / self.max_frame_width),
                      math.ceil(photo.height() / self.max_frame_height))
        return photo if divisor == 1 else photo.subsample(divisor, divisor)

    def _play_startup_frame(self, index):
        if not self.startup_active:
            return
        if index < len(self.startup_frames):
            # Frames are loaded one at a time so the window never blocks.
            started = time.monotonic()
            try:
                self.startup_photo = self._startup_photo(self.startup_frames[index])
            except tk.TclError:
                self.startup_frames = []
                return self._play_startup_frame(0)
            self.image_label.configure(image=self.startup_photo, text="")
            spent = int((time.monotonic() - started) * 1000)
            self.root.after(max(1, STARTUP_FRAME_MS - spent), self._play_startup_frame, index + 1)
        elif self.startup_splash is not None:
            self.image_label.configure(image=self.startup_splash, text="")
            self._event("startup_animation_finished", frames=len(self.startup_frames))

    @staticmethod
    def _frame_has_content(payload, offset):
        """False for the renderer's initial clear and blank HMI frames."""
        sample = payload[offset::4099]
        return bool(sample) and max(sample) - min(sample) > 24

    def _set_controls_enabled(self, enabled):
        enabled = bool(enabled and not self.stop_event.is_set() and not self.worker_finished)
        for button in self.control_buttons:
            button.configure(state="normal" if enabled else "disabled")

    def _send_action(self, name, source="keyboard"):
        if self.active_extension:
            if name in ('back', 'menu'):
                self._close_extension()
                if name == 'back':
                    return 'break'
            elif name == 'option' and self.active_extension == 'navigation':
                self._navigation_destination()
                return 'break'
            elif self.extension_surface:
                surface = self.extension_surface
                kind = self.active_extension
                def dispatch():
                    try:
                        if kind == 'carplay':
                            surface.action('carplay', name)
                        else:
                            surface.action(name)
                    except Exception as error:
                        self.messages.put(('extension_error', str(error)))
                threading.Thread(target=dispatch, daemon=True).start()
                return 'break'
        if (name not in VIEWER_ACTIONS or
                not self.controller_configured or self.stop_event.is_set() or self.worker_finished or
                self.controller is None or not self.controller.ready):
            return "break"
        self.controller.action(name)
        self._event("native_action_requested", action=name, source=source)
        return "break"

    def _wheel(self, event):
        if event.delta:
            return self._send_action("up" if event.delta > 0 else "down", "mouse_wheel")
        return "break"

    def _click(self, event):
        """Mouse click on Android Auto or CarPlay = touch at that point of its 1280x480 frame."""
        surface, photo = self.extension_surface, self.extension_photo
        if self.active_extension not in ('android_auto', 'carplay') or not surface or photo is None:
            return "break"
        x = event.x - (self.image_label.winfo_width() - photo.width()) // 2
        y = event.y - (self.image_label.winfo_height() - photo.height()) // 2
        if not (0 <= x < photo.width() and 0 <= y < photo.height()):
            return "break"
        scale = getattr(self, 'extension_scale', 1)
        def dispatch():
            try:
                surface.tap(x * scale, y * scale)
            except Exception as error:
                self.messages.put(('extension_error', str(error)))
        threading.Thread(target=dispatch, daemon=True).start()
        return "break"

    def _handle_controller_event(self, event):
        kind = event.get("kind", "unknown")
        counts = self.proof["controller_event_counts"]
        counts[kind] = counts.get(kind, 0) + 1
        if kind == 'native_device_selected':
            self._activate_extension(event['source'])
            return
        if kind == 'extension_action':
            self._send_action(event['action'],'native_controller')
            return
        if kind == "controller_configured":
            self.controller_configured = True
            self.proof["controller_configured_event_seen"] = True
            self.proof["native_controller_handle"] = event.get("handle")
            self.proof["native_input_backend"] = event.get("backend")
            self._set_controls_enabled(True)
            self.controller_note.set("Keyboard connected · arrows, Enter, Esc, M")
            self._event("native_controller_configured", handle=event.get("handle"),
                        backend=event.get("backend"))
            self._write_verification()
        elif kind == "action_sent":
            self.proof["last_native_action"] = event.get("action")
            self.controller_note.set("Keyboard connected · command sent: " + str(event.get("action")))
            self._event("native_action_sent", action=event.get("action"), handle=event.get("handle"))
        elif kind == "action_rejected":
            self.controller_note.set("Command rejected by the native session.")
            self._event("native_action_rejected", action=event.get("action"), error=event.get("error"))
        elif kind in ("input_session_ended", "transport_closed", "input_session_closed"):
            self.controller_configured = False
            self._set_controls_enabled(False)
            self.controller_note.set("Keyboard stopped" if self.stop_event.is_set() else "Keyboard connection closed.")
            self._event(kind, error=event.get("error"))

    def _poll_messages(self):
        while True:
            try:
                kind, data = self.messages.get_nowait()
            except queue.Empty:
                return
            if kind == "ready":
                self.run_directory = Path(data["run_directory"])
                self.proof["run_directory"] = str(self.run_directory)
                self.proof["input_port"] = data.get("input_port")
                self._event("run_ready", run_directory=str(self.run_directory))
                if not self.stop_event.is_set():
                    self.status.set("QNX is starting… Waiting for the first frame.")
            elif kind == "controller":
                self._handle_controller_event(data)
            elif kind == "coding":
                self._show_coding(data)
            elif kind == "accelerator_fallback":
                self.status.set(data)
                self.controller_note.set(data)
                self.controller_configured = False
                self._set_controls_enabled(False)
                self.first_frame_time = None
                self.last_frame_stamp = None
                self.proof['accelerator'] = 'tcg'
                self.proof['accelerator_reason'] = data
                self._event('accelerator_fallback', reason=data)
                print(data, flush=True)
            elif kind == "coding_error":
                self.proof["coding_error"] = data
                self._event("coding_error", error=data)
                self.coding_note.configure(foreground="#ff6060",
                                           text="⚠ CAFD coding not applied (built-in coding used): " + data)
            elif kind == "done":
                self.worker_result = data
                self.worker_finished = True
                self.proof["cleanup_completed"] = True
                self._event("vm_finished", stop_reason=data.get("stop_reason"))
                self.stop_button.configure(state="disabled")
                self._set_controls_enabled(False)
                hmi = data.get("hmi", {})
                if hmi.get("crash_signal"):
                    self.status.set(f"HMI stopped: {hmi['crash_signal']} at {hmi.get('crash_ip')}. Logs have been saved.")
                elif data.get("infrastructure_fault"):
                    self.status.set("Emulator failed: " + str(data.get("collector_error") or data.get("stop_reason")))
                elif not self.close_requested:
                    self.status.set("Emulator stopped. The last frame remains displayed.")
                self._write_verification()
            elif kind == "error":
                self.worker_error = data["error"]
                self.worker_finished = True
                self.proof["cleanup_completed"] = True
                self.stop_button.configure(state="disabled")
                self._set_controls_enabled(False)
                self.status.set("Startup failed. Details: " + str(self.proof_directory / "worker-error.txt"))
                self._event("worker_error", error=data["error"])
                self._write_verification()
            elif kind == 'extension_ready':
                if self.active_extension == data[0]:
                    self.extension_surface = data[1]
                    self.status.set(data[0].replace('_', ' ').title() + ' · Back returns to iDrive')
                else:
                    threading.Thread(target=data[1].close, daemon=True).start()
            elif kind == 'extension_error':
                self.status.set(str(data))
                self._event('extension_error', detail=str(data))
            elif kind == 'extension_exit':
                if self.active_extension == data[0] and self.extension_surface is data[1]:
                    self._close_extension()
                    self._event('native_extension_exited_from_phone', source=data[0])
            elif kind == 'extension_status':
                # Start-up steps the user has to act on (PIN, administrator prompt).
                if self.active_extension == data[0] and not self.extension_surface:
                    self.image_label.configure(image='', text=data[1])
                    self.status.set(data[1])

    def _activate_extension(self, kind):
        if kind not in ('android_auto', 'carplay', 'navigation', 'bluetooth'):
            return
        if not host.WINDOWS and kind != 'navigation':
            self.status.set(kind.replace('_', ' ').title() + ' is not supported on Linux.')
            self._event('unsupported_extension', source=kind)
            return
        self._close_extension()
        self.active_extension = kind
        self._publish_extension_state(False)
        self.image_label.configure(image='', text='Starting ' + kind.replace('_', ' ').title() + '…')
        self._event('native_extension_selected', source=kind)
        def start():
            try:
                if kind == 'carplay':
                    # Bundled PlayPort receiver (work/carplay), wired iPhone.
                    from carplay_receiver import CarPlayReceiver
                    surface = CarPlayReceiver(report=lambda text: self.messages.put(('extension_status', (kind, text))))
                    try:
                        surface.start()
                    except BaseException:
                        surface.close()
                        raise
                elif kind == 'navigation':
                    from navigation_surface import NavigationSurface
                    surface = NavigationSurface()
                elif kind == 'bluetooth':
                    from bluetooth_surface import BluetoothSurface
                    surface = BluetoothSurface()
                else:
                    from android_surface import AndroidSurface
                    surface = AndroidSurface()
                    surface.start()
                self.messages.put(('extension_ready', (kind, surface)))
            except Exception as error:
                self.messages.put(('extension_error', str(error)))
        threading.Thread(target=start, daemon=True).start()

    def _close_extension(self):
        surface = self.extension_surface
        self.active_extension = None
        self._publish_extension_state(False)
        self.extension_surface = None
        self.extension_frame = None
        self.extension_photo = None
        self.display_photo = None      # forces the iDrive frame back onto the screen
        self.last_frame_stamp = None
        self._extension_digest = None
        if surface:
            threading.Thread(target=surface.close, daemon=True).start()

    def _publish_extension_state(self, ready):
        if self.run_directory:
            try:
                path=self.run_directory/'extension-state.json'
                temporary=path.with_suffix('.tmp')
                temporary.write_text(json.dumps({'active':self.active_extension,'ready':ready}),encoding='utf-8')
                temporary.replace(path)
            except OSError:
                pass

    def _navigation_destination(self):
        from tkinter import simpledialog
        value = simpledialog.askstring('Navigation destination', 'Destination latitude, longitude (example: 44.4377, 26.0974)', parent=self.root)
        if value and self.extension_surface:
            try:
                latitude, longitude = map(float, value.split(','))
                self.extension_surface.configure(destination=(latitude, longitude))
            except ValueError as error:
                self.status.set('Invalid destination: ' + str(error))

    def _load_extension_frame(self):
        if not self.active_extension or not self.extension_surface:
            return
        frame = self.extension_frame
        if frame and frame[0] == self.active_extension:
            digest = hashlib.sha256(frame[1]).hexdigest()
            if digest != getattr(self, '_extension_digest', None):
                self._extension_digest = digest
                photo = tk.PhotoImage(master=self.root, data=frame[1], format='PPM')
                divisor = max(1, math.ceil(photo.width()/self.max_frame_width), math.ceil(photo.height()/self.max_frame_height))
                self.extension_photo = photo if divisor == 1 else photo.subsample(divisor, divisor)
                self.extension_scale = divisor
                self.image_label.configure(image=self.extension_photo, text='')
                if self.run_directory:
                    try:
                        frame_path=self.run_directory/'extension-frame.ppm'
                        temporary=frame_path.with_suffix('.tmp')
                        temporary.write_bytes(frame[1])
                        temporary.replace(frame_path)
                        self._publish_extension_state(True)
                    except OSError:
                        pass
                self.proof['native_extension_displayed'] = self.active_extension
                if self.proof.get('native_extension_first_frame') != self.active_extension:
                    (self.proof_directory / (self.active_extension + '-first-frame.ppm')).write_bytes(frame[1])
                    self.proof['native_extension_first_frame'] = self.active_extension
                    self._event('native_extension_frame_displayed', source=self.active_extension)
                    self._write_verification()
        if self.extension_loading or time.monotonic()-self.extension_last_poll < .07:
            return
        self.extension_loading = True
        self.extension_last_poll = time.monotonic()
        kind, surface = self.active_extension, self.extension_surface
        def fetch():
            try:
                if kind == 'carplay':
                    from PIL import Image
                    encoded = surface.frame('carplay')
                    output = io.BytesIO()
                    with Image.open(io.BytesIO(encoded)) as image:
                        image.convert('RGB').save(output, format='PPM')
                    payload = output.getvalue()
                else:
                    if kind == 'navigation':
                        now = time.monotonic()
                        elapsed = min(1, now-getattr(self, '_navigation_tick', now))
                        self._navigation_tick = now
                        try:
                            telemetry_path = HERE / 'vehicle-state.json'
                            telemetry = json.loads(telemetry_path.read_text(encoding='utf-8'))
                            speed = telemetry.get('speed_kph', 0) if time.time()-telemetry_path.stat().st_mtime < 3 else 0
                            surface.advance(elapsed, float(speed))
                        except (OSError, ValueError, TypeError):
                            pass
                    payload = surface.frame()
                if payload and self.active_extension == kind and self.extension_surface is surface:
                    self.extension_frame = kind, payload
                # "Exit" in Android Auto / the BMW button in CarPlay: back to the NBT menu.
                if getattr(surface, 'exited', lambda: False)():
                    self.messages.put(('extension_exit', (kind, surface)))
            except Exception as error:
                self.messages.put(('extension_error', str(error)))
            finally:
                self.extension_loading = False
        threading.Thread(target=fetch, daemon=True).start()

    def _load_actual_frame(self):
        if self.active_extension:
            return
        if self.run_directory is None:
            return
        if not self.presentations_seen:
            log = self.run_directory / "relay/renderer-stderr.log"
            try:
                text = log.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return
            if not re.search(r"glhost:\s+[1-9]\d*\s+frames swapped", text):
                return
            self.presentations_seen = True
            self.proof["renderer_presentation_seen_before_first_display"] = True
            self._event("renderer_presentation_observed")
        path = self.run_directory / "frame.ppm"
        try:
            info = path.stat()
            stamp = (info.st_mtime_ns, info.st_size)
            if stamp == self.last_frame_stamp:
                return
            payload = path.read_bytes()
            if self.native_shown:
                # The renderer draws every frame itself; the file is only a slow status copy.
                self.last_frame_stamp, self.last_payload = stamp, payload
                return
            header = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255[ \t]*\r?\n", payload[:128])
            if not header:
                return
            width, height = map(int, header.groups())
            if len(payload) != header.end() + width * height * 3:
                return
            if self.startup_active:
                if not self._frame_has_content(payload, header.end()):
                    self.last_frame_stamp = stamp
                    return
                self.startup_active = False
                self._event("startup_screen_replaced_by_hmi")
            draw_started = time.perf_counter()
            divisor = max(1, math.ceil(width / self.max_frame_width),
                          math.ceil(height / self.max_frame_height))
            displayed = self._fast_frame(payload, header.end(), width, height) if divisor == 1 else None
            self.draw_path = "Pillow" if displayed is not None else "Tk"
            if displayed is not None:
                photo = displayed
            else:
                if self.full_photo is not None and self.full_photo.width()==width and self.full_photo.height()==height:
                    photo = self.full_photo
                    photo.configure(data=payload, format="PPM")
                else:
                    photo = tk.PhotoImage(master=self.root, data=payload, format="PPM")
                displayed = photo if divisor == 1 else photo.subsample(divisor, divisor)
                self.full_photo = photo
            if displayed is not self.display_photo:
                self.image_label.configure(image=displayed, text="")
            self.display_photo = displayed
            self.root.update_idletasks()
            self.fps_frames += 1
            self.fps_draw_seconds += time.perf_counter() - draw_started
            self.frame_size = (width, height)
            self.last_frame_stamp = stamp
            self.frame_loads += 1
            self.last_payload = payload
            self.proof["last_frame_dimensions"] = [width, height]
            self.proof["last_display_dimensions"] = [displayed.width(), displayed.height()]
            self.proof["last_subsample_divisor"] = divisor
            self.proof["last_display_widget_mapped"] = bool(self.image_label.winfo_ismapped())
            if self.first_frame_time is None:
                self.first_frame_time = time.monotonic()
                first_path = self.proof_directory / "first-displayed-frame.ppm"
                first_path.write_bytes(payload)
                self.proof.update(actual_frame_displayed=True,
                                  first_frame_path=str(first_path),
                                  first_frame_source_sha256=hashlib.sha256(payload).hexdigest(),
                                  first_frame_dimensions=[width, height])
                self._event("actual_frame_displayed", dimensions=[width, height],
                            display_dimensions=[displayed.width(), displayed.height()])
                self._write_verification()
            self._show_live_status()
        except (OSError, ValueError, tk.TclError):
            # A renderer replaces its current frame atomically. Keep the last
            # valid image if file replacement or decoding overlaps this poll.
            return

    def _sync_native_display(self):
        """Show the renderer's own window over the display area when the HMI is on screen."""
        if not self.native_parent or self.run_directory is None:
            return
        user32 = self.user32
        if self.native_hwnd and not user32.IsWindow(self.native_hwnd):
            self.native_hwnd, self.native_state, self.native_shown = None, None, False
        if not self.native_hwnd:
            self.native_hwnd = user32.FindWindowExW(self.native_parent, None, NATIVE_DISPLAY_CLASS, None)
            if not self.native_hwnd:
                return
            self._event("native_display_window_found")
        want = bool(self.first_frame_time is not None and not self.startup_active and
                    not self.active_extension and not self.stop_event.is_set())
        try:
            area_w, area_h = self.display_frame.winfo_width(), self.display_frame.winfo_height()
        except tk.TclError:
            return
        width, height = self.frame_size or (1280, 480)
        scale = min(1.0, area_w / width, area_h / height) if area_w > 1 and area_h > 1 else 1.0
        w, h = max(1, round(width * scale)), max(1, round(height * scale))
        state = (want, (area_w - w) // 2, (area_h - h) // 2, w, h)
        if state == self.native_state:
            return
        # Above the Tk label (HWND_TOP); the label is also unmapped so it cannot paint over it.
        flags = SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS | (SWP_SHOWWINDOW if want else SWP_HIDEWINDOW)
        user32.SetWindowPos(self.native_hwnd, None, state[1], state[2], w, h, flags)
        self.native_state = state
        if want != self.native_shown:
            self.native_shown = want
            if want:
                self.image_label.place_forget()
            else:
                self.image_label.place(relx=.5, rely=.5, anchor="center")
            self.draw_path = "native" if want else self.draw_path
            self.proof["native_display_shown"] = want
            self._event("native_display_shown" if want else "native_display_hidden")

    def _native_stats(self):
        """Renderer-side frame rate (frame.ppm.stats, written once a second by present mode)."""
        try:
            text = (self.run_directory / "frame.ppm.stats").read_text(encoding="ascii")
            values = dict(item.split("=", 1) for item in text.split())
            return float(values["fps"]), float(values["present_ms"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _update_fps(self):
        """Once a second: displayed frames per second and mean draw time per frame."""
        now = time.monotonic()
        elapsed = now - self.fps_window_start
        if elapsed < 1.0:
            return
        stats = self._native_stats() if self.native_shown else None
        if stats is not None:
            self.fps, self.draw_ms = stats
            self.draw_path = "native"
            if self.fps:
                self.fps_peak = max(self.fps_peak, self.fps)
                self.proof.update(fps_peak=round(self.fps_peak, 1), last_fps=round(self.fps, 1),
                                  last_draw_ms=round(self.draw_ms, 2), draw_path=self.draw_path)
            self.fps_window_start, self.fps_frames, self.fps_draw_seconds = now, 0, 0.0
            self._show_live_status()
            return
        self.fps = self.fps_frames / elapsed
        self.draw_ms = self.fps_draw_seconds * 1000 / self.fps_frames if self.fps_frames else 0.0
        if self.fps_frames:
            self.fps_peak = max(self.fps_peak, self.fps)
            self.proof.update(fps_peak=round(self.fps_peak, 1), last_fps=round(self.fps, 1),
                              last_draw_ms=round(self.draw_ms, 2), draw_path=self.draw_path)
        self.fps_window_start, self.fps_frames, self.fps_draw_seconds = now, 0, 0.0
        self._show_live_status()

    def _show_live_status(self):
        if self.frame_size is None or self.active_extension or self.stop_event.is_set() or self.worker_finished:
            return
        width, height = self.frame_size
        rate = f"{self.fps:.0f} fps" if self.fps >= 0.5 else "static screen"
        self.status.set(f"Live · {width} × {height} · {rate} · draw {self.draw_ms:.1f} ms ({self.draw_path})"
                        f" · peak {self.fps_peak:.0f} fps · Stop or close the window to stop.")

    def _fast_frame(self, payload, offset, width, height):
        """Pillow blits raw RGB about 3x faster than Tk's PPM decoder; None means use Tk."""
        if ImageTk is None:
            return None
        try:
            image = Image.frombuffer("RGB", (width, height), memoryview(payload)[offset:],
                                     "raw", "RGB", 0, 1)
            photo = self.fast_photo
            if photo is not None and photo.width() == width and photo.height() == height:
                photo.paste(image)
            else:
                photo = self.fast_photo = ImageTk.PhotoImage(image, master=self.root)
            return photo
        except (ValueError, tk.TclError, OSError):
            return None

    def request_stop(self):
        if self.stop_event.is_set():
            return
        self.stop_event.set()
        self._close_extension()
        self.stop_button.configure(state="disabled")
        self._set_controls_enabled(False)
        self.controller_note.set("Closing the keyboard connection…")
        self.status.set("Stopping the emulator and its processes…")
        self._event("stop_requested")

    def request_close(self, reason):
        if self.close_requested:
            return
        self.close_requested = True
        self.close_reason = reason
        self._event("close_requested", reason=reason)
        self.request_stop()

    def _write_verification(self):
        if self.last_payload is not None:
            # Hashed only when the report is written, not on every displayed frame.
            self.proof["last_display_source_sha256"] = hashlib.sha256(self.last_payload).hexdigest()
        self.proof.update(updated_utc=utc_now(), frame_loads=self.frame_loads,
                          worker_finished=self.worker_finished,
                          worker_error=self.worker_error,
                          controller_cleanup_completed=self.controller_cleanup_completed,
                          stop_requested=self.stop_event.is_set(),
                          close_requested=self.close_requested,
                          close_reason=self.close_reason)
        if self.worker_result is not None:
            self.proof["hmi"] = self.worker_result.get("hmi")
            self.proof["runner_stop_reason"] = self.worker_result.get("stop_reason")
            self.proof["renderer_presentations"] = self.worker_result.get("graphics", {}).get("host_reported_presentations")
            self.proof["source_ifs_sha256"] = self.worker_result.get("image", {}).get("source_sha256")
            self.proof["runner_result"] = str(self.run_directory / "result.json") if self.run_directory else None
        hmi_crash = bool((self.worker_result or {}).get("hmi", {}).get("crash_signal"))
        if self.smoke_seconds is not None and self.worker_finished:
            self.proof["smoke_passed"] = bool(
                self.proof["actual_frame_displayed"] and
                self.proof.get("renderer_presentation_seen_before_first_display") and
                self.proof.get("last_display_widget_mapped") and
                self.proof["cleanup_completed"] and not self.worker_error and
                self.controller_cleanup_completed and
                not hmi_crash and self.close_reason == "smoke_after_frame")
        (self.proof_directory / "verification.json").write_text(
            json.dumps(self.proof, ensure_ascii=False, indent=2), encoding="utf-8")

    def _poll(self):
        self._poll_messages()
        self._load_extension_frame()
        self._load_actual_frame()
        self._sync_native_display()
        self._update_fps()
        if self.worker_finished and not self.worker.is_alive():
            instance = getattr(self, '_instance_socket', None)
            if instance is not None:
                instance.close()
                self._instance_socket = None
        if self.smoke_seconds is not None:
            if (self.first_frame_time is not None and not self.close_requested and
                    time.monotonic() - self.first_frame_time >= self.smoke_seconds):
                self.request_close("smoke_after_frame")
            elif self.first_frame_time is None and time.monotonic() - self.started >= 180:
                self.request_close("smoke_no_frame_timeout")
            elif self.worker_finished and not self.close_requested:
                self.request_close("smoke_worker_finished_before_close")
        if self.close_requested and self.worker_finished and not self.worker.is_alive():
            self._write_verification()
            self.root.destroy()
            return
        self.root.after(self.poll_ms, self._poll)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke-test", type=float, metavar="SECONDS",
                        help="Close cleanly this many seconds after displaying an actual renderer frame")
    parser.add_argument('--software', action='store_true', help='Use the previous TCG compatibility profile')
    parser.add_argument('--previous', action='store_true', help='Use the previous WHPX socket profile')
    parser.add_argument('--fast', action='store_true',
                        help='Previous default DMA image with the faster legacy renderer (nbt-glhost-dma-fast.exe)')
    parser.add_argument('--legacy', action='store_true',
                        help='Previous default DMA profile (qemu-mhi2-derived bridge, nbt-glhost-dma.exe)')
    parser.add_argument('--native', action='store_true', help='Use the experimental native menu and sport-gauge profile')
    parser.add_argument('--original', action='store_true', help='Use the original profile without integrated features')
    parser.add_argument('--accelerator', choices=('auto', 'tcg', 'kvm', 'whpx'), default='auto',
                        help='CPU acceleration, independent of the selected firmware profile')
    args = parser.parse_args()
    if not any((args.original,args.software,args.previous,args.fast,args.legacy,args.native)):
        args.native = is_downloaded(NATIVE_IFS)
    # Hold the launch guard only while this viewer owns an active VM.
    # Diagnostic smoke runs remain independently runnable.
    instance = None
    if args.smoke_test is None:
        from webui import current
        if current()[0]:
            return
        instance = socket.socket()
        try:
            instance.bind(('127.0.0.1', 8878))
        except OSError:
            instance.close()
            return
    if args.smoke_test is not None and not 0 < args.smoke_test <= 300:
        parser.error("--smoke-test requires a duration above 0 and at most 300 seconds")
    if sum(map(bool, (args.original,args.software, args.previous, args.fast, args.legacy, args.native))) > 1:
        parser.error("choose at most one of --software, --previous, --fast, --legacy")
    if not host.WINDOWS and any((args.software, args.previous, args.fast, args.legacy)):
        parser.error('Legacy profiles are Windows-only. Use --accelerator tcg with the current profile.')
    host.qemu_path()
    if not any((args.software, args.previous, args.fast, args.legacy)):
        dependencies = [NATIVE_IFS if args.native and p == DEFAULT_IFS else p for p in DEFAULT_PROFILE_FILES]
        missing = host.dependency_errors([*dependencies, host.qemu_path()])
        if missing:
            # RUN_NBT.cmd starts the viewer without a console: report in a window too.
            text = ("Required default profile files are missing (firmware or tools):\n\n" +
                    "\n".join(missing) +
                    "\n\nSee the Firmware section in README.md.")
            if any("Git LFS pointer" in item for item in missing):
                text += ("\n\nSome of these are Git LFS pointers: the real files were not downloaded. "
                         "GitHub's \"Download ZIP\" does not include them. Clone the project with git, "
                         "then run in its folder:\n\ngit lfs install\ngit lfs pull")
            print(text, file=sys.stderr)
            try:
                if args.smoke_test is None:
                    from tkinter import messagebox
                    hidden = tk.Tk()
                    hidden.withdraw()
                    messagebox.showerror("NBT emulator", text)
                    hidden.destroy()
            except tk.TclError:
                pass
            raise SystemExit(2)
    try:
        root = tk.Tk()
    except tk.TclError as error:
        raise SystemExit(f"Cannot open the desktop display: {error}. "
                         "Start a desktop session or enable WSLg/XWayland.") from error
    app = LiveViewer(root, args.smoke_test, args.software, args.previous, args.fast, args.legacy, args.native,
                     args.accelerator)
    app._instance_socket = instance
    if not host.WINDOWS:
        signal.signal(signal.SIGTERM, lambda *_: app.request_close("signal_sigterm"))
    try:
        root.mainloop()
    except KeyboardInterrupt:
        app.request_close("keyboard_interrupt")
        root.mainloop()
    finally:
        if instance is not None:
            instance.close()
        app.stop_event.set()
        if app.worker and app.worker.is_alive():
            app.worker.join(20)
        app.proof["cleanup_completed"] = bool(app.worker_finished and not app.worker.is_alive())
        app._write_verification()
    if args.smoke_test is not None:
        print("Viewer smoke passed: " + str(app.proof.get("smoke_passed", False)), flush=True)
        print("Verification: " + str(app.proof_directory / "verification.json"), flush=True)
        if not app.proof.get("smoke_passed"):
            raise SystemExit(2)


if __name__ == "__main__":
    import struct
    if struct.calcsize('P') == 4:
        from webui import viewer_python
        native_python = viewer_python()
        if native_python != Path(sys.executable):
            import subprocess
            raise SystemExit(subprocess.call(
                [str(native_python), str(Path(__file__).resolve()), *sys.argv[1:]],
                creationflags=subprocess.CREATE_NO_WINDOW))
    main()
