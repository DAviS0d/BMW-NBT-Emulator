import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
import launcher


class LauncherTests(unittest.TestCase):
    def test_linux_reports_dependencies_without_modifying_system_python(self):
        result = Mock(stdout=json.dumps({"missing": ["pillow>=10"], "venv": False}), returncode=0)
        messages = []
        with patch.object(launcher.host, "WINDOWS", False), patch.object(
                launcher.subprocess, "run", return_value=result) as run:
            self.assertFalse(launcher.install_missing_requirements(sys.executable, messages.append))
        self.assertEqual(run.call_count, 1)
        self.assertIn("virtual environment", messages[0])


if __name__ == "__main__":
    unittest.main()
