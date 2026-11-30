"""Exercise shared navigation permissions and queue semantics without a DOM mock."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class NavigationTest(unittest.TestCase):
    def test_role_menus_and_action_waiting_states(self):
        result = subprocess.run(["node", "tests/workspace-navigation.mjs"], cwd=ROOT,
                                capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("4 role menus", result.stdout)

    def test_browser_scripts_parse(self):
        scripts = ["workspace-shell.js", "team.js", "batch.js"]
        for script in scripts:
            with self.subTest(script=script):
                result = subprocess.run(["node", "--check", str(ROOT / "samplecraft/static" / script)],
                                        capture_output=True, encoding="utf-8", timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
