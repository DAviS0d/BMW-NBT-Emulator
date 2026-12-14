"""Native Pi desktop diagnostic panel; the NBT renderer is not yet ported."""
import argparse
import json
import queue
import threading
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from diagnostics import snapshot


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--smoke-test', action='store_true',
                        help='Create and render the window, then close automatically')
    args = parser.parse_args()
    root = tk.Tk()
    root.title('BMW NBT — Raspberry Pi diagnostics')
    root.geometry('900x650')
    root.minsize(640, 420)
    frame = ttk.Frame(root, padding=16)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text='BMW NBT · Raspberry Pi', font=('DejaVu Sans', 20)).pack(anchor='w')
    ttk.Label(frame, text='Diagnostics only. The Windows NBT renderer still needs an ARM64 port.',
              wraplength=820).pack(anchor='w', pady=8)
    state = tk.StringVar(value='Checking local Raspberry Pi…')
    ttk.Label(frame, textvariable=state).pack(anchor='w')
    output = ScrolledText(frame, font=('DejaVu Sans Mono', 10), state='disabled')
    output.pack(fill='both', expand=True, pady=12)
    results = queue.Queue()
    smoke_status = [1]

    def refresh():
        button.configure(state='disabled')
        def worker():
            try:
                results.put((snapshot(), None))
            except Exception as error:
                results.put((None, str(error)))
        threading.Thread(target=worker, daemon=True).start()

    def poll():
        try:
            data, error = results.get_nowait()
        except queue.Empty:
            root.after(100, poll)
            return
        button.configure(state='normal')
        if error:
            state.set('Diagnostic error: ' + error)
        else:
            state.set(f"{data['hostname']} · {data['architecture']} · {len(data['serial_devices'])} serial device(s)")
            output.configure(state='normal')
            output.delete('1.0', 'end')
            output.insert('end', json.dumps(data, indent=2, ensure_ascii=False))
            output.configure(state='disabled')
        if args.smoke_test:
            root.update_idletasks()
            smoke_status[0] = 0 if not error else 1
            print('GUI_SMOKE_OK' if not error else 'GUI_SMOKE_FAILED', flush=True)
            root.after(250, root.destroy)
        else:
            root.after(100, poll)

    button = ttk.Button(frame, text='Refresh diagnostics', command=refresh)
    button.pack(anchor='e')
    refresh()
    root.after(100, poll)
    # Fail rather than hanging forever when used in SSH smoke tests.
    if args.smoke_test:
        root.after(20000, lambda: (print('GUI_SMOKE_TIMEOUT', flush=True), root.destroy()))
    root.mainloop()
    if args.smoke_test:
        raise SystemExit(smoke_status[0])


if __name__ == '__main__':
    main()
