"""Starts the app. A downloaded update (app.new) is put in place first; if it cannot start, the old one returns.
There is no console window, so what goes wrong here is said in a message."""
import ctypes
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP, NEW, OLD = ROOT / "app", ROOT / "app.new", ROOT / "app.old"


def move(a, b):
    for _ in range(60):     # the version that is closing may still hold a file
        try:
            a.rename(b)
            return True
        except OSError:
            time.sleep(0.25)
    return False


def sorry():
    """What went wrong, for the player and for whoever helps."""
    why = traceback.format_exc()
    try:
        (ROOT / "error.txt").write_text(why, encoding="utf-8")
        where = f"\n\nThe whole message is in\n{ROOT / 'error.txt'}"
    except OSError:
        where = ""
    ctypes.windll.user32.MessageBoxW(None, "Blood Exile 2 could not start.\n\n" + why.strip().splitlines()[-1][:300] + where
                                     + "\n\nWas the whole zip unpacked? If so, unpack it once more into a new folder.", "Blood Exile 2", 0x10 | 0x10000)
    sys.exit(1)


if (NEW / "overlay.py").is_file():
    shutil.rmtree(OLD, ignore_errors=True)
    if not OLD.exists() and move(APP, OLD) and not move(NEW, APP):
        move(OLD, APP)
if not APP.exists() and OLD.exists():
    move(OLD, APP)

sys.path.insert(0, str(APP))
try:
    import overlay
except Exception:
    if not OLD.exists():
        sorry()
    shutil.rmtree(NEW, ignore_errors=True)
    if move(APP, NEW) and move(OLD, APP):
        shutil.rmtree(NEW, ignore_errors=True)
        subprocess.Popen([sys.executable, str(ROOT / "start.py")], cwd=ROOT)
    sys.exit(1)
try:
    code = overlay.main()
except Exception:
    sorry()
sys.exit(code)
