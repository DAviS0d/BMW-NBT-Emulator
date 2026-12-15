from pathlib import Path
import os
import sys
import unittest
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "qemu"))
import runtime_platform as host


class PlatformTests(unittest.TestCase):
    def test_auto_fallback_explains_hardware_failure(self):
        with patch.object(host, "probe_accelerator", side_effect=[(False, "permission denied"), (True, "ready")]):
            selected, reason = host.select_accelerator()
        self.assertEqual(selected, "tcg")
        self.assertIn("permission denied", reason)

    def test_explicit_acceleration_never_falls_back(self):
        with patch.object(host, "probe_accelerator", return_value=(False, "not available")) as probe:
            with self.assertRaisesRegex(RuntimeError, "not available"):
                host.select_accelerator("kvm")
        probe.assert_called_once_with("kvm")

    def test_owned_process_identity_rejects_reuse(self):
        identity = host.process_identity(os.getpid())
        self.assertTrue(host.process_alive(os.getpid(), identity))
        self.assertFalse(host.process_alive(os.getpid(), identity + 1))
        self.assertFalse(host.process_alive(-1))

    def test_linux_executable_paths_do_not_select_windows(self):
        with tempfile.TemporaryDirectory() as directory:
            python = Path(directory) / "python3"
            python.with_name("pythonw.exe").touch()
            with patch.object(host, "WINDOWS", False), patch.object(
                    host.sys, "executable", str(python)), patch.dict(os.environ, {}, clear=True):
                self.assertEqual(host.gui_python(), python)
                self.assertEqual(host.renderer_path().name, "nbt-glhost-v2")

    def test_boot_fallback_only_for_automatic_failed_startup(self):
        failed = {"infrastructure_fault": True}
        self.assertTrue(host.retry_with_tcg("auto", "kvm", failed))
        self.assertFalse(host.retry_with_tcg("kvm", "kvm", failed))
        self.assertFalse(host.retry_with_tcg("auto", "tcg", failed))
        self.assertFalse(host.retry_with_tcg("auto", "kvm", failed, stopping=True))
        self.assertFalse(host.retry_with_tcg("auto", "kvm", {**failed, "startup_ready": True}))

    def test_preflight_accepts_extensionless_renderer_and_rejects_lfs_pointer(self):
        with tempfile.TemporaryDirectory() as directory:
            renderer = Path(directory) / "nbt-glhost-v2"
            renderer.write_bytes(b"\x7fELF")
            self.assertEqual(host.dependency_errors([renderer]), [])
            firmware = Path(directory) / "source.ifs"
            firmware.write_text("version https://git-lfs.github.com/spec/v1\noid sha256:fixture\n")
            self.assertIn("Git LFS pointer", host.dependency_errors([firmware])[0])


if __name__ == "__main__":
    unittest.main()
