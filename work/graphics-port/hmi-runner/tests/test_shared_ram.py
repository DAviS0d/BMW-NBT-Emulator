import os
from pathlib import Path
import sys
import tempfile
import unittest
import struct

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "qemu"))
from runtime_platform import process_identity
from shared_ram import DESCRIPTOR, GuestRegion, RAM_BYTES, SharedGuestRam


@unittest.skipIf(sys.platform == "win32", "Linux shared-memory backend")
class SharedRamTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.folder = Path(self.directory.name)
        self.ram = SharedGuestRam(self.folder)
        self.addCleanup(self.ram.close)
        self.write_descriptor()

    def write_descriptor(self, created=None):
        info = self.ram.identity
        created = process_identity(os.getpid()) if created is None else created
        (self.folder / "dma-config.txt").write_text(
            f"{DESCRIPTOR} {os.getpid()} {created} {info.st_dev} {info.st_ino} {RAM_BYTES}\n{self.ram.path}\n")

    def test_unaligned_region_and_bounds(self):
        region = GuestRegion(self.folder, 4097, 36)
        self.addCleanup(region.close)
        region.write(0, b"mailbox")
        self.assertEqual(os.pread(self.ram.fd, 7, 4097), b"mailbox")
        with self.assertRaises(ValueError):
            region.write(35, b"xx")
        with self.assertRaises(ValueError):
            region.read(-1, 4)

    def test_qemu_path_escapes_commas_and_rejects_line_breaks(self):
        with tempfile.TemporaryDirectory(prefix="nbt,") as directory:
            ram = SharedGuestRam(directory)
            try:
                self.assertIn(f"mem-path={str(ram.path).replace(',', ',,')},share=on",
                              ram.qemu_arguments()[1])
            finally:
                ram.close()
        with self.assertRaisesRegex(ValueError, "line breaks"):
            SharedGuestRam(self.folder / "invalid\npath")

    def test_stale_identity_permissions_and_out_of_bounds_are_rejected(self):
        self.write_descriptor(created=1)
        with self.assertRaises(OSError):
            GuestRegion(self.folder, 0, 36)
        self.write_descriptor()
        os.chmod(self.ram.path, 0o644)
        with self.assertRaises(OSError):
            GuestRegion(self.folder, 0, 36)
        os.chmod(self.ram.path, 0o600)
        with self.assertRaises(OSError):
            GuestRegion(self.folder, RAM_BYTES - 1, 36)

    def test_backing_file_cannot_be_replaced_by_symlink(self):
        self.ram.path.unlink()
        self.ram.path.symlink_to(self.folder / "other")
        with self.assertRaises(OSError):
            GuestRegion(self.folder, 0, 36)
        with self.assertRaisesRegex(OSError, "replaced"):
            self.ram.close()
        self.ram.path.unlink()

    def test_ram_mapping_accepts_btrfs_device_with_matching_path(self):
        info = self.ram.identity
        path = str(self.ram.path)
        base = 0x7F0000000000
        region = f"{base:x}-{base + RAM_BYTES:x}"
        line = f"{region} rw-s 00000000 00:1e {info.st_ino} {path}"
        self.assertTrue(SharedGuestRam._mapping_matches(line, base, info, self.ram.path))
        wrong = f"{region} rw-s 00000000 00:1e {info.st_ino + 1} {path}"
        self.assertFalse(SharedGuestRam._mapping_matches(wrong, base, info, self.ram.path))
        other_path = f"{region} rw-s 00000000 00:1e {info.st_ino} /other/guest.ram"
        self.assertFalse(SharedGuestRam._mapping_matches(other_path, base, info, self.ram.path))
        escaped = f"{region} rw-s 00000000 00:1e {info.st_ino} {path.replace(' ', chr(92) + '040')}"
        if ' ' in path:
            self.assertTrue(SharedGuestRam._mapping_matches(escaped, base, info, self.ram.path))

    def test_linux_mailbox_changes_only_telemetry_fields(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "native-controls"))
        from native_mailbox import NativeMailbox
        physical = 0x10000
        header = [0x5854424e, 1, 0, 0, 0, 1, 14, 2, 1]
        payload = struct.pack("<9I", *header)
        os.pwrite(self.ram.fd, payload, physical)
        (self.folder / "serial_com1.log").write_text(
            "NBT_NATIVE_MAILBOX physical=0x10000 bytes=4096 version=1\n")
        mailbox = NativeMailbox(self.folder)
        self.addCleanup(mailbox.close)
        self.assertEqual(mailbox.exchange(50, 75), (14, 2))
        actual = struct.unpack("<9I", os.pread(self.ram.fd, 36, physical))
        self.assertEqual(actual, (header[0], 1, 1, 50, 75, *header[5:]))
        self.assertEqual(mailbox.exchange(20, 30), (None, None))
        with self.assertRaises(ValueError):
            mailbox._write(20, b"1234")


if __name__ == "__main__":
    unittest.main()
