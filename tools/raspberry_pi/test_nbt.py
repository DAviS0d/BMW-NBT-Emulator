"""Boot the real HMI and require an acknowledged native keyboard event."""
import hashlib
import json
import queue
import shutil
import time
from nbt import Runtime


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def main():
    runtime = Runtime()
    observed = []
    try:
        runtime.start()
        deadline = time.monotonic() + 300
        while not runtime.controller.ready:
            if not runtime.healthy() or time.monotonic() > deadline:
                raise RuntimeError('Native NBT keyboard was not ready within 300 s')
            time.sleep(.25)
        print('NBT_NATIVE_KEYBOARD_READY', flush=True)
        time.sleep(2)
        shutil.copyfile(runtime.frame, runtime.folder / 'before-input.ppm')
        before = digest(runtime.frame)
        while not runtime.events.empty():
            observed.append(runtime.events.get_nowait())
        runtime.controller.action('down')
        posted = False
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                event = runtime.events.get(timeout=.2)
                observed.append(event)
                if event.get('kind') == 'native_queue_event_posted' and event.get('key') == 13:
                    posted = True
            except queue.Empty:
                pass
            if posted and digest(runtime.frame) != before:
                break
        if not posted or digest(runtime.frame) == before:
            raise RuntimeError('NBT did not acknowledge and render the down-key event')
        time.sleep(3)
        shutil.copyfile(runtime.frame, runtime.folder / 'after-input.ppm')
        (runtime.folder / 'input-verification.json').write_text(json.dumps(observed, indent=2))
        print('NBT_NATIVE_INPUT_AND_RENDER_OK', flush=True)
    finally:
        runtime.close()


if __name__ == '__main__':
    main()
