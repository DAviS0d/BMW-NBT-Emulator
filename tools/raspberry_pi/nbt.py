"""Original QNX NBT firmware with the native Linux GLES bridge on Raspberry Pi."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import queue
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'work/graphics-port/native-controls'))
from session import NativeInputSession


def free_port():
    with socket.socket() as reserve:
        reserve.bind(('127.0.0.1', 0))
        return reserve.getsockname()[1]


def process_ticks(pid):
    return int(Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[19])


class Runtime:
    def __init__(self):
        self.folder = ROOT / 'outputs/raspberry-pi/runs' / str(time.time_ns())
        self.folder.mkdir(parents=True)
        self.stop = threading.Event()
        self.events = queue.Queue()
        self.qemu = self.renderer = self.controller = None
        self.memory = tempfile.TemporaryDirectory(prefix='nbt-', dir='/dev/shm')
        self.frame = Path(self.memory.name) / 'frame.ppm'
        self.handles = []
        self.lock = None

    def log(self, name):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = path.open('wb')
        self.handles.append(handle)
        return handle

    def start(self):
        assets = ROOT / 'outputs/raspberry-pi'
        self.lock = (assets / 'nbt.lock').open('a+')
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.lock.close()
            self.lock = None
            raise RuntimeError('BMW NBT is already running on this Pi')
        firmware = assets / 'nbt-tcg.elf'
        renderer = assets / 'bin/nbt-glhost'
        if not firmware.is_file() or not renderer.is_file():
            raise FileNotFoundError('Deploy the NBT firmware envelope and build the Linux renderer first')
        ram = Path(self.memory.name) / 'ram'
        fd = os.open(ram, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
        os.ftruncate(fd, 512 * 1024 * 1024)
        os.close(fd)
        graphics, inputs = free_port(), free_port()
        command = [
            'qemu-system-x86_64', '-machine', 'pc,memory-backend=nbtram',
            '-object', f'memory-backend-file,id=nbtram,size=512M,mem-path={ram},share=on',
            '-accel', 'tcg,thread=single', '-cpu', 'qemu32', '-m', '512M', '-smp', '1',
            '-kernel', str(firmware), '-display', 'none',
            '-serial', 'file:' + str(self.folder / 'serial_com1.log'),
            '-monitor', 'none', '-nic', 'none', '-no-reboot', '-no-shutdown',
            '-device', 'virtio-serial-pci,id=vfast,disable-modern=on,disable-legacy=off,max_ports=3',
            '-chardev', f'socket,id=glbridge,host=127.0.0.1,port={graphics},server=on,wait=on,nodelay=on',
            '-device', 'virtserialport,chardev=glbridge,bus=vfast.0,nr=1,name=nbtgl',
            '-chardev', f'socket,id=nbtinput,host=127.0.0.1,port={inputs},server=on,wait=off,nodelay=on',
            '-device', 'virtserialport,chardev=nbtinput,bus=vfast.0,nr=2,name=nbtinput',
        ]
        self.qemu = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                     stdout=self.log('qemu-stdout.log'), stderr=self.log('qemu-stderr.log'))
        config = self.folder / 'dma-linux.txt'
        backing = ram.stat()
        # Same descriptor as work/graphics-port/qemu/shared_ram.py; replaced atomically for the renderer.
        temporary = config.with_suffix('.tmp')
        temporary.write_text(f'NBT_LINUX_RAM_V1 {self.qemu.pid} {process_ticks(self.qemu.pid)} '
                             f'{backing.st_dev} {backing.st_ino} {backing.st_size}\n{ram}\n')
        temporary.replace(config)
        env = dict(os.environ, GLHOST_QEMU_PORT=str(graphics), GLHOST_DMA_CONFIG=str(config),
                   MHI2_GL_FRAME=str(self.frame), MHI2_SHADER_CACHE=str(assets / 'shader-cache'),
                   EGL_PLATFORM='surfaceless')
        self.renderer = subprocess.Popen([str(renderer)], stdin=subprocess.PIPE,
                                         stdout=self.log('relay/renderer-stdout.log'),
                                         stderr=self.log('relay/renderer-stderr.log'), cwd=self.folder, env=env)
        info = dict(run_directory=str(self.folder), input_port=inputs, input_kind='virtio', keyboard_hal=True)
        self.controller = NativeInputSession(info, self.stop, on_event=self.events.put,
                                             button_hold_seconds=.020, button_release_gap_seconds=0)
        self.controller.start()
        (self.folder / 'run-info.json').write_text(json.dumps(dict(
            qemu_pid=self.qemu.pid, renderer_pid=self.renderer.pid, qemu_command=command,
            architecture=os.uname().machine, firmware=str(firmware), input=info), indent=2))
        print('NBT_RUN_DIRECTORY=' + str(self.folder), flush=True)

    def healthy(self):
        return all(p is not None and p.poll() is None for p in (self.qemu, self.renderer))

    def close(self):
        self.stop.set()
        if self.controller:
            self.controller.join(timeout=5)
        if self.frame.exists():
            shutil.copyfile(self.frame, self.folder / 'last-frame.ppm')
        if self.renderer and self.renderer.stdin:
            try:
                self.renderer.stdin.close()
            except OSError:
                pass
        for process in (self.renderer, self.qemu):
            if process and process.poll() is None:
                try:
                    process.wait(timeout=3 if process is self.renderer else .1)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
        for handle in self.handles:
            handle.close()
        self.memory.cleanup()
        if self.lock:
            self.lock.close()
            self.lock = None


def desktop(runtime, seconds):
    import tkinter as tk
    from tkinter import ttk
    root = tk.Tk()
    root.title('BMW NBT — Raspberry Pi')
    root.configure(bg='black')
    root.geometry('1280x570')
    status = tk.StringVar(value='Booting original BMW NBT firmware…')
    label = tk.Label(root, bg='black', fg='white', font=('DejaVu Sans', 22),
                     text='BMW NBT\nStarting the original firmware…\nCold boot on Pi 4 can take 2–3 minutes.')
    label.pack(fill='both', expand=True)
    bar = ttk.Frame(root)
    bar.pack(fill='x')
    ttk.Label(bar, textvariable=status).pack(side='left', padx=10)
    buttons = []
    def action_if_ready(action):
        if runtime.controller.ready:
            runtime.controller.action(action)
    for action in ('up', 'down', 'select', 'back', 'menu', 'option'):
        button = ttk.Button(bar, text=action.upper(), state='disabled', command=lambda a=action: action_if_ready(a))
        button.pack(side='left')
        buttons.append(button)
    keys = {'<Up>':'up','<Down>':'down','<Return>':'select','<Escape>':'back',
            '<BackSpace>':'back','m':'menu','o':'option','<Left>':'tilt_left','<Right>':'tilt_right',
            '<F2>':'radio','<F3>':'media','<F4>':'nav','<F5>':'tel'}
    for key, action in keys.items():
        root.bind(key, lambda event, a=action: action_if_ready(a))
    started = time.monotonic()
    stamp = [None]

    def poll():
        if runtime.stop.is_set() or time.monotonic() - started > seconds:
            root.destroy()
            return
        if not runtime.healthy():
            status.set('NBT stopped. See logs: ' + str(runtime.folder))
            return
        try:
            changed = runtime.frame.stat().st_mtime_ns
            if changed != stamp[0]:
                photo = tk.PhotoImage(file=str(runtime.frame))
                label.configure(image=photo, text='')
                label.image = photo
                stamp[0] = changed
        except (OSError, tk.TclError):
            pass
        while True:
            try:
                runtime.events.get_nowait()
            except queue.Empty:
                break
        status.set('Keyboard connected · arrows / Enter / Esc / M' if runtime.controller.ready
                   else f'Booting original BMW NBT · {int(time.monotonic()-started)} s')
        for button in buttons:
            button.configure(state='normal' if runtime.controller.ready else 'disabled')
        root.after(40, poll)

    root.after(100, poll)
    root.mainloop()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--headless', action='store_true')
    parser.add_argument('--seconds', type=int, default=3600)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 43200:
        parser.error('seconds must be between 1 and 43200')
    runtime = Runtime()
    try:
        runtime.start()
        if args.headless:
            deadline = time.monotonic() + args.seconds
            while time.monotonic() < deadline and runtime.healthy() and not runtime.stop.is_set():
                time.sleep(.25)
        else:
            desktop(runtime, args.seconds)
        if not runtime.healthy():
            raise RuntimeError('QEMU or renderer exited; inspect ' + str(runtime.folder))
    finally:
        runtime.close()


if __name__ == '__main__':
    main()
