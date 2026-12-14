"""Verify SocketCAN frame round-trip only on an explicitly named virtual link."""
import argparse
import json
import socket
import struct
import subprocess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('interface')
    args = parser.parse_args()
    result = subprocess.run(['ip', '-j', '-details', 'link', 'show', 'dev', args.interface],
                            check=True, text=True, capture_output=True)
    info = json.loads(result.stdout)
    if len(info) != 1 or info[0].get('linkinfo', {}).get('info_kind') != 'vcan':
        raise SystemExit('Refusing to transmit: interface is not virtual CAN')
    frame = struct.pack('=IB3x8s', 0x123, 3, b'NBT')
    with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as receiver:
        receiver.setsockopt(socket.SOL_CAN_RAW, socket.CAN_RAW_FILTER,
                            struct.pack('=II', 0x123, 0xC00007FF))
        receiver.settimeout(3)
        receiver.bind((args.interface,))
        with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as sender:
            sender.bind((args.interface,))
            sender.send(frame)
        if receiver.recv(16) != frame:
            raise SystemExit('SocketCAN round-trip mismatch')
    print('VCAN_ROUNDTRIP_OK')


if __name__ == '__main__':
    main()
