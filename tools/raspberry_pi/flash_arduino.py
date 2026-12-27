"""Back up, then flash the user-authorized Uno over USB on the Pi."""
import argparse
from datetime import datetime
from pathlib import Path
import subprocess
from diagnostics import serial_devices

ROOT = Path(__file__).resolve().parents[2]


def select_uno():
    candidates = [d for d in serial_devices() if d['vendor_id'] in ('2341', '2a03')
                  and d['product_id'] in ('0043', '0001', '0243')]
    if len(candidates) != 1:
        raise RuntimeError(f'Expected exactly one verified Arduino Uno, found {len(candidates)}')
    return next(iter(candidates[0]['stable_paths']), candidates[0]['port'])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--authorized', action='store_true', help='User authorized replacing firmware')
    args = parser.parse_args()
    if not args.authorized:
        parser.error('Obtain user authorization before resetting/reprogramming Arduino')
    firmware = ROOT / 'outputs/raspberry-pi/arduino-build/arduino_can.ino.hex'
    if not firmware.is_file():
        raise FileNotFoundError(firmware)
    port = select_uno()
    backup = ROOT / 'outputs/raspberry-pi/arduino-backups' / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    backup.mkdir(parents=True)
    base = ['avrdude', '-p', 'm328p', '-c', 'arduino', '-P', port, '-b', '115200']
    subprocess.run(base + ['-U', f'flash:r:{backup / "flash.hex"}:i',
                           '-U', f'eeprom:r:{backup / "eeprom.hex"}:i'], check=True)
    print('ARDUINO_BACKUP=' + str(backup), flush=True)
    subprocess.run(base + ['-D', '-U', f'flash:w:{firmware}:i'], check=True)
    print('ARDUINO_FLASH_VERIFIED', flush=True)


if __name__ == '__main__':
    main()
