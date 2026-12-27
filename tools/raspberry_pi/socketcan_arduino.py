"""Supervise an Uno SLCAN interface; default test stays in internal loopback.

Run with sudo on the Pi. Owns only the newly attached serial CAN interface.
Listen mode never enables CAN ACK or physical transmission.
"""
import argparse
import fcntl
import os
import signal
import socket
import struct
import subprocess
import termios
import time
import serial
from flash_arduino import select_uno

RATES = {10000: '0', 20000: '1', 50000: '2', 100000: '3', 125000: '4',
         250000: '5', 500000: '6', 1000000: '8'}


def roundtrip(interface):
    with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as receiver:
        receiver.bind((interface,))
        receiver.settimeout(3)
        with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as sender:
            sender.bind((interface,))
            # Exclude Linux's software echo; require a frame from Arduino RX.
            sender.setsockopt(socket.SOL_CAN_RAW, socket.CAN_RAW_LOOPBACK, 0)
            cases = [(0, b'', 0), (0x7ff, bytes(range(8)), 8),
                     (0x80000000, b'', 0), (0x9fffffff, bytes(range(8)), 8),
                     (0x40000000, b'', 0), (0x400007ff, b'', 8),
                     (0xc0000000, b'', 0), (0xdfffffff, b'', 8)]
            cases += [(0x321, b'NBT' + sequence.to_bytes(2, 'big'), 5) for sequence in range(100)]
            for identifier, payload, length in cases:
                frame = struct.pack('=IB3x8s', identifier, length, payload)
                sender.send(frame)
                received = receiver.recv(16)
                actual_id, actual_length, actual_data = struct.unpack('=IB3x8s', received)
                if (actual_id != identifier or actual_length != length or
                        (not identifier & 0x40000000 and actual_data[:length] != payload)):
                    raise RuntimeError(f'Hardware loopback mismatch: {received.hex()} != {frame.hex()}')
    print('ARDUINO_SOCKETCAN_LOOPBACK_108_FRAMES_OK', flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=('loopback', 'listen'), default='loopback')
    parser.add_argument('--bitrate', type=int, choices=RATES, default=500000)
    parser.add_argument('--interface', default='nbtcan0')
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error('Run with sudo on the Raspberry Pi; SLCAN needs CAP_NET_ADMIN')
    if not args.interface.isalnum() or len(args.interface) > 15:
        parser.error('Invalid interface name')
    if args.interface in dict((name, index) for index, name in socket.if_nameindex()):
        parser.error('Interface already exists; refusing to replace it')
    subprocess.run(['modprobe', 'slcan'], check=True)
    port = select_uno()
    interface = None
    attached = False
    def interrupted(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    with serial.Serial(port, 115200, timeout=.1, exclusive=True) as connection:
        time.sleep(2.5)
        connection.reset_input_buffer()
        def request(command):
            connection.write(command.encode() + b'\r')
            response = b''
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                response += connection.read(max(1, connection.in_waiting))
                if b'\a' in response:
                    raise RuntimeError(f'Adapter rejected {command}: {response!r}')
                if response.endswith(b'\r'):
                    return response
            raise TimeoutError(f'No complete Arduino reply for {command}: {response!r}')
        try:
            if b'MCP=OK' not in request('X'):
                raise RuntimeError('MCP2515 initialization failed')
            request('C')
            request('S' + RATES[args.bitrate])
            request('l' if args.mode == 'loopback' else 'L')
            # N_SLCAN=17, from Linux uapi/linux/tty.h. Keeping the serial fd
            # open avoids an Uno DTR reset during line discipline attachment.
            fcntl.ioctl(connection.fileno(), termios.TIOCSETD, struct.pack('i', 17))
            attached = True
            interface = fcntl.ioctl(connection.fileno(), 0x8910, b'\0' * 16).split(b'\0', 1)[0].decode()
            subprocess.run(['ip', 'link', 'set', 'dev', interface, 'name', args.interface], check=True)
            interface = args.interface
            # Leave kernel bitrate unset: Arduino is already explicitly set
            # to loopback/listen-only. Kernel must not send a normal-open 'O'.
            subprocess.run(['ip', 'link', 'set', 'dev', interface, 'up'], check=True)
            print(f'ARDUINO_CAN_READY interface={interface} mode={args.mode} bitrate={args.bitrate}', flush=True)
            if args.mode == 'loopback':
                roundtrip(interface)
            else:
                while True:
                    time.sleep(1)
        finally:
            if interface:
                subprocess.run(['ip', 'link', 'set', 'dev', interface, 'down'], check=False)
            if attached:
                # N_TTY=0 detaches and removes exactly this serial CAN link.
                fcntl.ioctl(connection.fileno(), termios.TIOCSETD, struct.pack('i', 0))
            request('C')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
