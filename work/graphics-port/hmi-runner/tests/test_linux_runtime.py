import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

RUNNER = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RUNNER), str(RUNNER.parent / "native-controls")]
import run_hmi
from session import NativeInputSession


@unittest.skipIf(sys.platform == "win32", "Linux runtime lifecycle")
class LinuxRuntimeTests(unittest.TestCase):
    def test_failed_qemu_launch_removes_owned_shared_ram(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            source = folder / "source.ifs"
            source.write_bytes(b"fixture")
            with patch.object(run_hmi, "HERE", folder), patch.object(
                    run_hmi, "load_boot_experiment", return_value=Mock()), patch.object(
                    run_hmi, "prepare_boot_image", return_value={}), patch.object(
                    run_hmi.host, "qemu_path", return_value=Path(sys.executable)), patch.object(
                    run_hmi.subprocess, "Popen", side_effect=OSError("intentional launch failure")):
                result = run_hmi.run(
                    source, seconds=1, instruction_counting=False, capture_protocol=False,
                    direct_renderer=True, block_publication=True, dma_transport=True,
                    renderer_path=sys.executable)
            self.assertTrue(result["infrastructure_fault"])
            self.assertIn("intentional launch failure", result["collector_error"])
            self.assertNotIn("relay_cleanup_error", result)
            self.assertFalse((Path(result["run_directory"]) / "guest.ram").exists())

    def test_external_stop_reaches_both_attempt_and_viewer(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "controller-actions.jsonl").write_text(json.dumps({"action": "stop"}) + "\n")
            attempt, viewer = threading.Event(), threading.Event()
            session = NativeInputSession(
                {"run_directory": directory, "input_port": 1}, attempt, shutdown_event=viewer)
            with patch("session.socket.create_connection", return_value=Mock()), patch(
                    "session.select.select", return_value=([], [], [])):
                session.start()
                session.join(timeout=3)
            stopped = attempt.is_set()
            attempt.set()
            session.join(timeout=1)
            self.assertFalse(session.thread.is_alive())
            self.assertTrue(stopped)
            self.assertTrue(viewer.is_set())
            self.assertIn("stop_requested_by_controller_client",
                          (folder / "controller-events.jsonl").read_text())


if __name__ == "__main__":
    unittest.main()
