# © 2026 davisod & JEtsKi
"""Emulated KOMBI (instrument cluster) on the original MOST/MTP path.

F-series clusters on MOST (e.g. F10/F11 6WB) own the units and the clock. The HMI
(HmiMain3D) talks to them through two FBlocks, both with instance 0:
  0x05 Vehicle         (CPxyVehicle constructor)  - units NewCurrentUnitsConfigExt/StatusExt
  0xE0 KombiInterface  (CPxyKombiInterface ctor)  - time/date and cluster functions
The HMI subscribes with Notification (function 0x001) and requests changes with
Set. A real cluster applies the request and answers with the Status property;
without that answer the HMI never shows the new value ("-").
All traffic is logged to kombi-traffic.jsonl in the run directory.
"""
import datetime
import json
import time
from pathlib import Path

from native_controls import MtpPacket, data_frame

VEHICLE, KOMBI_INTERFACE = 0x05, 0xE0
NOTIFICATION = 0x001
# MOST OpTypes
OP_SET, OP_GET, OP_SETGET = 0x0, 0x1, 0x2
OP_STATUS, OP_ERROR = 0xC, 0xF
# Vehicle: units request -> confirmation property. Status bytes observed so far:
# 0 language (coding LANGUAGE_* code), 3 temperature, 4 consumption, 7 pressure,
# 9 power, 10 torque; 0 = not set / not changed.
UNITS_CONFIG, UNITS_STATUS = 0xC1E, 0xC1F
UNITS_LENGTH = 12
# First start without saved state: English UK, degC, l/100 km, kW, Nm.
DEFAULT_UNITS = bytes((2, 0, 0, 1, 1, 0, 0, 0, 0, 1, 1, 0))
# KombiInterface TimeDate (HmiMain3D CTimeDate::set 0x08bcfffc serialization):
# u16 control, hour, minute, second, day, month (4 bit), u16 year, mode.
# In a Set, 0xFE (0xE for month, 0xFFFE for year) means "leave unchanged".
TIME_DATE = 0x508
CLOCK_MODE = 2
STATE = Path(__file__).resolve().parents[1] / 'hmi-runner' / 'kombi-state.json'


class KombiPeripheral:
    early_registration = True          # the cluster is on the network before the HU boots

    def __init__(self, folder, instance=0, fblocks=(VEHICLE, KOMBI_INTERFACE), state_path=STATE):
        self.instance = instance
        self.fblocks = tuple(fblocks)
        self.state_path = Path(state_path)
        self.properties = {}           # (fblock, function) -> current status payload
        units = DEFAULT_UNITS
        try:
            saved = bytes.fromhex(json.loads(self.state_path.read_text(encoding='utf-8'))['units'])
            if len(saved) == UNITS_LENGTH:
                units = saved
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.properties[(VEHICLE, UNITS_STATUS)] = units
        self.clock_offset, self.clock_mode = 0.0, CLOCK_MODE
        try:
            saved = json.loads(self.state_path.read_text(encoding='utf-8'))
            self.clock_offset = float(saved.get('clock_offset', 0.0))
            self.clock_mode = int(saved.get('clock_mode', CLOCK_MODE))
        except (OSError, ValueError, TypeError):
            pass
        self.hmi = None                # (target, subtype, tx_type) once the HMI has spoken
        self.last_second = None
        self.subscribers = {}          # (fblock, function) -> set of device addresses
        self.log = Path(folder, 'kombi-traffic.jsonl').open('a', encoding='utf-8')
        self.started = time.monotonic()

    def _write(self, **item):
        item['t'] = round(time.monotonic() - self.started, 3)
        self.log.write(json.dumps(item) + '\n')
        self.log.flush()

    def _save(self):
        """The cluster keeps its settings across ignition cycles."""
        try:
            temporary = self.state_path.with_suffix('.tmp')
            temporary.write_text(json.dumps({'units': self.properties[(VEHICLE, UNITS_STATUS)].hex(),
                                             'clock_offset': self.clock_offset,
                                             'clock_mode': self.clock_mode}), encoding='utf-8')
            temporary.replace(self.state_path)
        except OSError:
            pass

    # ------------------------------------------------------------- cluster clock
    def now(self):
        return datetime.datetime.now() + datetime.timedelta(seconds=self.clock_offset)

    def time_payload(self):
        t = self.now()
        return bytes((0, 0, t.hour, t.minute, t.second, t.day, t.month)) +             t.year.to_bytes(2, 'big') + bytes((self.clock_mode,))

    def set_time(self, payload):
        """Apply an HMI TimeDate Set; unchanged fields keep the cluster's value."""
        if len(payload) < 10:
            return
        hour, minute, second, day, month = payload[2:7]
        year = int.from_bytes(payload[7:9], 'big')
        t = self.now()
        try:
            t = t.replace(year=t.year if year == 0xFFFE else year,
                          month=t.month if month in (0xE, 0xFE) else month,
                          day=t.day if day == 0xFE else day,
                          hour=t.hour if hour == 0xFE else hour,
                          minute=t.minute if minute == 0xFE else minute,
                          second=t.second if second == 0xFE else second)
        except ValueError:
            return
        if payload[9] not in (0xF, 0xFF):
            self.clock_mode = payload[9]
        self.clock_offset = (t - datetime.datetime.now()).total_seconds()
        self._save()

    def periodic(self, target):
        """Called by the input session loop: publish the clock once per second."""
        if self.hmi is None:
            return []
        second = int(time.time())
        if second == self.last_second:
            return []
        self.last_second = second
        hmi_target, subtype, tx_type = self.hmi
        return [data_frame(hmi_target, KOMBI_INTERFACE, self.instance, TIME_DATE, self.time_payload(),
                           operation=OP_STATUS, subtype=subtype, tx_type=tx_type)]

    def register_frames(self):
        return [bytes((0, 7, 1, 0, 2, fb, self.instance)) for fb in self.fblocks]

    def _status(self, msg, function, payload):
        self._write(dir='tx', fb=f'{msg.fblock:02x}', fkt=f'{function:03x}', payload=payload.hex(' '))
        return data_frame(msg.target, msg.fblock, msg.instance, function, payload,
                          operation=OP_STATUS, subtype=msg.subtype, tx_type=msg.tx_type)

    def on_native_packet(self, packet, target):
        msg = MtpPacket.parse(packet)
        if msg.type != 2 or msg.fblock not in self.fblocks:
            return []
        self._write(dir='rx', fb=f'{msg.fblock:02x}', inst=msg.instance, fkt=f'{msg.function:03x}',
                    op=msg.operation, target=f'{msg.target:04x}', payload=msg.payload.hex(' '))
        self.hmi = (msg.target, msg.subtype, msg.tx_type)
        if msg.fblock == KOMBI_INTERFACE and msg.function == TIME_DATE:
            if msg.operation in (OP_SET, OP_SETGET):
                self.set_time(msg.payload)
            if msg.operation in (OP_SET, OP_SETGET, OP_GET):
                return [self._status(msg, TIME_DATE, self.time_payload())]
        if msg.function == NOTIFICATION:
            # payload: control, device address (2), function IDs (2 each)
            p = msg.payload
            replies = []
            if len(p) >= 3 and p[0] == 1:
                device = int.from_bytes(p[1:3], 'big')
                for at in range(3, len(p) - 1, 2):
                    function = int.from_bytes(p[at:at + 2], 'big')
                    self.subscribers.setdefault((msg.fblock, function), set()).add(device)
                    if (msg.fblock, function) in self.properties:
                        replies.append(self._status(msg, function, self.properties[(msg.fblock, function)]))
            return replies
        key = (msg.fblock, msg.function)
        if msg.fblock == VEHICLE and msg.function == UNITS_CONFIG and msg.operation in (OP_SET, OP_SETGET):
            current = bytearray(self.properties.get((VEHICLE, UNITS_STATUS), bytes(len(msg.payload))))
            current.extend(bytes(max(0, len(msg.payload) - len(current))))
            for index, value in enumerate(msg.payload):
                if value:                       # 0 = this unit is not being changed
                    current[index] = value
            self.properties[(VEHICLE, UNITS_STATUS)] = bytes(current)
            self._save()
            return [self._status(msg, UNITS_STATUS, bytes(current))]
        if msg.operation in (OP_SET, OP_SETGET):
            self.properties[key] = msg.payload
            return [self._status(msg, msg.function, msg.payload)]
        if msg.operation == OP_GET and key in self.properties:
            return [self._status(msg, msg.function, self.properties[key])]
        return []
