"""USB/controller test in MCP2515 internal loopback; no physical CAN frames."""
import json
import time
import serial
from flash_arduino import select_uno


def main():
    port = select_uno()
    with serial.Serial(port, 115200, timeout=.1, exclusive=True) as connection:
        time.sleep(2.5)
        connection.reset_input_buffer()

        def request(command, expected=None):
            connection.write(command.encode('ascii') + b'\r')
            deadline = time.monotonic() + 3
            response = b''
            while time.monotonic() < deadline:
                response += connection.read(max(1, connection.in_waiting))
                if b'\a' in response:
                    raise RuntimeError(f'{command}: adapter rejected command: {response!r}')
                if expected is not None and expected in response and response.endswith(b'\r'):
                    return response
                if expected is None and b'\r' in response:
                    return response
            raise TimeoutError(f'{command}: {response!r}')

        initial = request('X', b'MCP=OK')
        request('C')
        request('S6')
        request('l')
        try:
            standard = request('t12334E4254', b't12334E4254\r')
            extended = request('T001ABCDE2CAFE', b'T001ABCDE2CAFE\r')
            cases = ['t0000', 't7FF8' + '0123456789ABCDEF',
                     'T000000000', 'T1FFFFFFF8' + 'FEDCBA9876543210',
                     'r1230', 'r7FF8', 'R000000000', 'R1FFFFFFF8']
            for frame in cases:
                request(frame, frame.encode() + b'\r')
            for sequence in range(1000):
                identifier = sequence % 0x800
                payload = bytes((sequence + index * 37) & 255 for index in range(sequence % 9))
                if sequence % 2:
                    frame = f'T{(0x1FFFFC00 + sequence) & 0x1FFFFFFF:08X}{len(payload):X}'
                else:
                    frame = f't{identifier:03X}{len(payload):X}'
                frame += payload.hex().upper()
                request(frame, frame.encode() + b'\r')
        finally:
            request('C')
        final = request('X', b'MODE=C')
    print(json.dumps(dict(port=port, initial=initial.decode(), standard=standard.decode(),
                          extended=extended.decode(), final=final.decode()), indent=2))
    print('ARDUINO_MCP2515_LOOPBACK_1010_FRAMES_OK')


if __name__ == '__main__':
    main()
