"""The rules of the temple planner (JavaScript). They need Node.js; without it these tests are skipped."""
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).parent
NODE = shutil.which("node")


class TempleRules(unittest.TestCase):
    @unittest.skipUnless(NODE, "Node.js is not installed")
    def test_only_steps_that_link(self):
        hidden = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        run = subprocess.run([NODE, "--test", "--test-reporter=tap", str(HERE / "temple_rules.test.mjs")], stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, encoding="utf-8", timeout=300, **hidden)
        self.assertEqual(run.returncode, 0, run.stdout[-6000:] + run.stderr[-2000:])
        self.assertGreaterEqual(int(re.search(r"^# pass (\d+)", run.stdout, re.M)[1]), 6)


if __name__ == "__main__":
    unittest.main()
