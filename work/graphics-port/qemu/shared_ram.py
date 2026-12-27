"""Private file-backed QEMU RAM, with access restricted to declared guest regions."""
import mmap
import os
from pathlib import Path
import re
import stat

from runtime_platform import process_identity

RAM_BYTES = 512 * 1024 * 1024
DESCRIPTOR = "NBT_LINUX_RAM_V1"


class SharedGuestRam:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.path = self.folder / "guest.ram"
        if "\n" in str(self.path) or "\r" in str(self.path):
            raise ValueError("Shared RAM path cannot contain line breaks")
        self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            os.ftruncate(self.fd, RAM_BYTES)
            self.identity = os.fstat(self.fd)
        except BaseException:
            os.close(self.fd)
            self.path.unlink()
            raise

    @staticmethod
    def _unescape_maps_path(value):
        return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match.group(1), 8)), value)

    @classmethod
    def _mapping_matches(cls, line, host_address, identity, path):
        fields = line.split(maxsplit=5)
        if len(fields) < 5:
            return False
        try:
            start, end = (int(value, 16) for value in fields[0].split("-"))
            major, minor = (int(value, 16) for value in fields[3].split(":"))
            inode = int(fields[4])
        except ValueError:
            return False
        mapped_path = cls._unescape_maps_path(fields[5].strip()) if len(fields) > 5 else ""
        # btrfs reports a different device in /proc/pid/maps than stat(2).
        same_file = (inode == identity.st_ino
                     and (os.makedev(major, minor) == identity.st_dev
                          or mapped_path == str(path)))
        return (start == host_address and end - start == RAM_BYTES
                and fields[1] == "rw-s" and int(fields[2], 16) == 0 and same_file)

    def qemu_arguments(self):
        path = str(self.path).replace(",", ",,")
        return ["-object", f"memory-backend-file,id=nbtram,size={RAM_BYTES},mem-path={path},share=on",
                "-machine", "pc,memory-backend=nbtram"]

    def publish(self, pid, qmp):
        blocks = qmp.command("query-memory-devices")
        if blocks:
            raise RuntimeError("Shared RAM does not support hotplugged memory")
        devices = qmp.command("query-memdev")
        device = next((d for d in devices if d.get("id") == "nbtram"), None)
        if not device or device.get("size") != RAM_BYTES or not device.get("share"):
            raise RuntimeError("QEMU did not attach the expected shared RAM backend")
        # pc.ram must start at guest physical 0. No high-memory split is possible
        # with this fixed 512 MiB PC configuration.
        layout = qmp.command("human-monitor-command", {"command-line": "info ramblock"})
        import re
        match = re.search(r"^\s*(?:pc\.ram|nbtram)\s+\d+\s+KiB\s+"
                          r"(0x[0-9a-f]+)\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+)\s+rw",
                          layout, re.M | re.I)
        if not match or int(match[1], 16) != 0 or int(match[2], 16) != RAM_BYTES:
            raise RuntimeError("Unsupported QEMU shared RAM layout: " + layout)
        host_address = int(match[4], 16)
        mapped = any(self._mapping_matches(line, host_address, self.identity, self.path)
                     for line in Path(f"/proc/{pid}/maps").read_text().splitlines())
        if not mapped:
            raise RuntimeError("QEMU RAM is not the expected zero-offset shared file mapping")
        start = process_identity(pid)
        descriptor = self.folder / "dma-config.txt"
        temporary = descriptor.with_suffix(".tmp")
        fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as stream:
            stream.write(f"{DESCRIPTOR} {pid} {start} {self.identity.st_dev} "
                         f"{self.identity.st_ino} {RAM_BYTES}\n{self.path}\n")
        temporary.replace(descriptor)

    def close(self):
        if self.fd is None:
            return
        os.close(self.fd)
        self.fd = None
        try:
            current = self.path.lstat()
        except FileNotFoundError:
            return
        if (current.st_dev, current.st_ino) != (self.identity.st_dev, self.identity.st_ino):
            raise OSError("Refusing to remove replaced guest RAM file")
        self.path.unlink()


class GuestRegion:
    def __init__(self, folder, physical, length):
        fields, path = (Path(folder) / "dma-config.txt").read_text().splitlines()
        magic, pid, created, device, inode, size = fields.split()
        pid, created, device, inode, size = map(int, (pid, created, device, inode, size))
        if magic != DESCRIPTOR or size != RAM_BYTES or process_identity(pid) != created:
            raise OSError("Shared guest RAM ownership mismatch")
        if physical < 0 or length <= 0 or physical + length > size:
            raise OSError("Guest region is outside RAM")
        fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077 or info.st_size != size
                    or (info.st_dev, info.st_ino) != (device, inode)):
                raise OSError("Shared RAM backing file identity or permissions mismatch")
            offset = physical // mmap.PAGESIZE * mmap.PAGESIZE
            self.delta = physical - offset
            self.mapping = mmap.mmap(fd, self.delta + length, offset=offset)
            self.length = length
            self.pid, self.created = pid, created
        finally:
            os.close(fd)

    def _bounds(self, offset, length):
        if not 0 <= offset <= offset + length <= self.length:
            raise ValueError("Access exceeds declared guest region")
        if process_identity(self.pid) != self.created:
            raise OSError("Guest process lifetime changed")
        return self.delta + offset

    def read(self, offset, length):
        at = self._bounds(offset, length)
        return self.mapping[at:at + length]

    def write(self, offset, payload):
        at = self._bounds(offset, len(payload))
        self.mapping[at:at + len(payload)] = payload

    def close(self):
        self.mapping.close()
