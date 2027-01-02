"""What a player sees who starts the app: it says that it runs, or why not. Run:  python -m unittest discover tests"""
import ctypes
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
HERE = Path(__file__).parent
sys.path[:0] = [str(HERE.parent)]
import history

PACKAGE = HERE.parent / "tools" / "package"


class TheStart(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        import hello
        import overlay
        cls.overlay, cls.hello = overlay, hello
        cls.patches = [mock.patch.object(overlay, "STORE", Path(cls.dir.name)), mock.patch.object(overlay.Watcher, "start"), mock.patch.object(overlay.Watcher, "stop"),
                       mock.patch.object(overlay.HotKeys, "claim"), mock.patch.object(overlay.App, "refresh_prices"), mock.patch.object(overlay.App, "look_for_update"),
                       mock.patch.object(overlay.App, "_read_log"), mock.patch.object(history, "log_file", lambda: None), mock.patch.object(history, "small_map", lambda: cls.map), mock.patch.object(overlay.screen, "game_open", lambda: cls.open)]
        for p in cls.patches:
            p.start()
        cls.open, cls.map = False, True
        cls.qt = overlay.QApplication.instance() or overlay.QApplication([])
        cls.app = overlay.App(cls.qt)

    @classmethod
    def tearDownClass(cls):
        cls.app.steps.stop()
        cls.qt.clipboard().dataChanged.disconnect(cls.app.on_clipboard)
        for p in cls.patches:
            p.stop()

    def tearDown(self):
        if self.app.hello:
            self.app.hello.close()
        self.app.cfg.update(greeted=False, prices=True, sheet=True)

    def shown(self):
        return bool(self.app.hello and self.app.hello.isVisible())

    def words(self):
        return [w.text() for w in self.app.hello.findChildren(self.hello.QLabel) if not w.isHidden()]

    def test_the_first_start_shows_a_window_the_next_ones_a_note(self):
        with mock.patch.object(self.app.tray, "showMessage") as note:
            self.app.started()
            self.assertTrue(self.shown())
            note.assert_not_called()
            self.app.hello.close()
            self.app.started()
            self.assertFalse(self.shown())
            self.assertIn("running", note.call_args[0][1])
        self.assertIn('"greeted": true', Path(self.dir.name, "settings.json").read_text(encoding="utf-8"))

    def test_it_says_whether_the_game_is_there(self):
        self.app.greet()
        self.assertIn("not open yet", self.app.hello.game.text())
        type(self).open = True
        self.addCleanup(lambda: setattr(type(self), "open", False))
        self.app.hello.tell()
        self.assertIn("✓", self.app.hello.game.text())

    def test_only_keys_that_work(self):
        self.app.greet()
        self.assertTrue({"Ctrl+Alt+G", "Ctrl+C", "Alt+C"} <= set(self.words()))
        self.app.cfg.update(prices=False, sheet=False)
        self.app.greet()
        self.assertFalse({"Ctrl+Alt+G", "Ctrl+C"} & set(self.words()))
        self.assertFalse(self.app.hello.grab().isNull())

    def test_the_blood_core(self):
        """It says what is missing for it, and can be turned on right there."""
        self.addCleanup(lambda: self.app.cfg.update(crystals=None, run_paid=False, show_crystals=True))
        self.app.greet()
        w = self.app.hello
        self.assertTrue(w.count.isChecked())
        self.assertIn("Open the Temple Console", w.known.text())
        self.app.cfg.update(crystals=[14, 60], run_paid=True)
        w.tell()
        self.assertIn("3 runs, 14 of 60", w.known.text())
        self.assertNotIn("Read at", w.known.text())     # an older version did not note when
        self.app.on_crystals(12, 60, False)
        self.app.on_crystal_won()
        w.tell()
        for part in ("2 runs, 13 of 60", "1 counted in maps since", "log was not found"):      # so that somebody can say what is wrong
            self.assertIn(part, w.known.text())
        self.assertFalse(any(part in w.known.text() for part in ("picked one", "switched off")))
        before = w.height()
        with mock.patch.object(type(self), "map", False), mock.patch.object(self.app.place, "login", time.time() + 60):
            w.tell()
            self.assertTrue("picked one" in w.known.text() and "switched off" in w.known.text())
            self.assertGreater(w.height(), before)
        w.count.click()
        self.assertFalse(self.app.cfg["show_crystals"] or w.count.isChecked())
        w.count.click()
        self.assertTrue(self.app.cfg["show_crystals"] and w.count.isChecked())
        self.assertFalse(w.grab().isNull())

    def test_one_tick_for_a_stream(self):
        self.app.greet()
        tick = self.app.hello.stream
        self.assertFalse(tick.isChecked() or self.overlay.screen.shared)
        with mock.patch.object(self.overlay.screen, "hide_from_capture"):
            self.app.toggle_share()                             # shown already, but in small letters: the tick still has something to do
            self.app.greet()
            self.assertFalse(tick.isChecked())
            tick.click()
            self.assertTrue(self.app.cfg["share"] and self.app.cfg["large"] and self.overlay.screen.shared and self.overlay.look.large)
            self.app.hello.close()
            self.app.greet()
            self.assertTrue(tick.isChecked())
            tick.click()
            self.assertFalse(self.app.cfg["share"] or self.app.cfg["large"] or self.overlay.screen.shared or self.overlay.look.large)

    def test_a_click_on_the_icon_opens_it(self):
        why = self.overlay.QSystemTrayIcon.ActivationReason
        self.app.tray.activated.emit(why.Context)               # the right button opens the menu
        self.assertFalse(self.shown())
        self.app.tray.activated.emit(why.Trigger)
        self.assertTrue(self.shown())

    def test_a_second_start_shows_the_first(self):
        store = Path(self.dir.name)
        self.assertFalse(self.hello.knock(store, "9.9.9"))      # nobody there, or an old version
        door = self.hello.Door(store, self.app)
        self.addCleanup(door.close)
        door.knocked.connect(self.app.knocked)
        for version, says in ((self.overlay.update.version(), False), ("9.9.9", True)):
            other = subprocess.Popen([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1])\nfrom PySide6.QtCore import QCoreApplication\nq = QCoreApplication([])\nimport hello\nsys.exit(0 if hello.knock(sys.argv[2], sys.argv[3]) else 1)",
                                      str(HERE.parent), str(store), version])
            end = time.time() + 20
            while other.poll() is None and time.time() < end:
                self.qt.processEvents()
                time.sleep(.01)
            self.assertEqual(other.poll(), 0)
            for _ in range(20):
                self.qt.processEvents()
            self.assertTrue(self.shown())
            self.assertEqual("9.9.9" in self.app.hello.note.text(), says)
            self.app.hello.close()


class WhatGoesWrong(unittest.TestCase):
    def begin(self, code, old=None):
        """start.py with an app that holds this code; what the message says, and how it ended."""
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(PACKAGE / "start.py", d)
            Path(d, "app").mkdir()
            Path(d, "app", "overlay.py").write_text(code, encoding="utf-8")
            kept, path = sys.modules.pop("overlay", None), sys.path[:]
            try:
                with mock.patch.object(ctypes.windll.user32, "MessageBoxW") as box, self.assertRaises(SystemExit) as end:
                    runpy.run_path(str(Path(d, "start.py")), run_name="__main__")
            finally:
                sys.path[:] = path
                sys.modules.pop("overlay", None)
                if kept:
                    sys.modules["overlay"] = kept
            return box.call_args and box.call_args[0][1], end.exception.code, Path(d, "error.txt").is_file()

    def test_a_start_that_fails_says_so(self):
        for code in ("import there_is_no_such_part", "def main(): raise OSError('no such picture')"):
            says, end, kept = self.begin(code)
            self.assertIn("could not start", says)
            self.assertIn("there_is_no_such_part" if "import" in code else "no such picture", says)
            self.assertEqual((end, kept), (1, True))

    def test_a_good_start_says_nothing(self):
        self.assertEqual(self.begin("def main(): return 0"), (None, 0, False))

    def test_started_from_inside_the_zip(self):
        with tempfile.TemporaryDirectory() as d:                # Windows unpacks only the file that was clicked
            shutil.copy(PACKAGE / "Start.cmd", d)
            r = subprocess.run(["cmd", "/c", str(Path(d, "Start.cmd"))], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 1)
        self.assertIn("unpack the whole zip", r.stdout)

    def test_started_from_the_source_without_python(self):
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(HERE.parent / "Start.cmd", d)
            bare = {**os.environ, "PATH": os.path.join(os.environ["SystemRoot"], "System32")}
            r = subprocess.run(["cmd", "/c", str(Path(d, "Start.cmd"))], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20, env=bare)
        self.assertEqual(r.returncode, 1)
        self.assertIn("source code", r.stdout)
        self.assertIn("releases/latest", r.stdout)


if __name__ == "__main__":
    unittest.main()
