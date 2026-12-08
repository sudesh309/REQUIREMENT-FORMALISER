"""The desktop GUI starts and its main commands work (tests/gui_smoke.py).

Tkinter is optional at runtime, so this looks for a Python that has it (this one first,
then system Pythons) and runs the smoke script under a virtual X display (xvfb-run) when
there is no display. It is skipped only when no such Python or display exists; set
GUI_GATE=1 to make that a failure instead.
"""
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATE = bool(os.environ.get("GUI_GATE"))


def _python_with_tk():
    candidates = [sys.executable, "/usr/bin/python3", *[f"/usr/bin/python3.{n}" for n in range(14, 9, -1)]]
    for py in dict.fromkeys(candidates):
        if py and Path(py).exists() and subprocess.run(
                [py, "-c", "import tkinter"], capture_output=True).returncode == 0:
            return py
    return None


PYTHON = _python_with_tk()
DISPLAY = bool(os.environ.get("DISPLAY")) or shutil.which("xvfb-run") is not None


@unittest.skipUnless((PYTHON and DISPLAY) or GATE, "no Python with Tkinter, or no display / xvfb-run")
class DesktopGuiSmokeTest(unittest.TestCase):

    def test_gui_starts_and_runs_its_commands(self):
        self.assertTrue(PYTHON and DISPLAY, "GUI_GATE is set: install python3-tk and xvfb")
        cmd = [PYTHON, str(HERE / "gui_smoke.py")]
        if not os.environ.get("DISPLAY"):
            cmd = ["xvfb-run", "-a", "-s", "-screen 0 1400x900x24", *cmd]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300, cwd=HERE.parent)
        self.assertEqual(proc.returncode, 0, (proc.stdout + proc.stderr)[-4000:])
        self.assertIn("OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
