"""Writes what the Python overlay draws and does around the temple planner, for the tests in Blood.

    python cases.py                         view.json and keeper.json, from the answers in cases/answers.json
    python cases.py --pictures PICTURE...   answers.json first: what the page says in the Python version about these
                                            pictures of the console, without showing anything

No window is shown, and nothing of the player's is read or written.
"""
import copy
import json
import os
import random
import sys
import tempfile
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("OVERLAY", HERE.parent.parent))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
OWN = tempfile.TemporaryDirectory(prefix="temple_cases_", ignore_cleanup_errors=True)
os.environ["LOCALAPPDATA"] = OWN.name       # the overlay's own folder is never touched
sys.path.insert(0, str(ROOT))

import temple
temple.register_scheme()
import overlay
import reader
from PySide6.QtCore import QEventLoop, QPointF, QRectF, QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

qt = QApplication([])
TONES = {overlay.BRIGHT.name(): "Bright", overlay.TEXT.name(): "Text", overlay.SOFT.name(): "Soft", overlay.DIM.name(): "Dim",
         overlay.LIVE.name(): "Live", overlay.WARN.name(): "Warn", overlay.TempleView.TEAL.name(): "Teal", overlay.TempleView.BLUE.name(): "Blue"}


def short(x):
    """Four digits are enough to compare a place on the screen, and the files stay small."""
    if isinstance(x, float):
        return round(x, 4)
    return [short(y) for y in x] if isinstance(x, (list, tuple)) else {k: short(y) for k, y in x.items()} if isinstance(x, dict) else x


def write(name, data):
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (HERE / "cases").mkdir(exist_ok=True)
    (HERE / "cases" / name).write_text(text, encoding="utf-8", newline="\n")
    print(name, len(data), "cases", len(text.encode()) // 1024, "KB")


# ---------- what the page says ----------
def answers(pictures):
    """The answers to each picture, up to the final one."""
    page = temple.Temple(Path(os.environ["LOCALAPPDATA"]))
    out = []
    for p in pictures:
        said, loop = [], QEventLoop()

        def hear(m):
            said.append(m)
            if not (m["state"] == "plan" and m.get("more")):
                loop.quit()
        page.answer.connect(hear)
        shot = os.path.join(OWN.name, "console.bmp")
        QImage(str(p)).convertToFormat(QImage.Format.Format_RGB888).save(shot, "BMP")
        QTimer.singleShot(20000, loop.quit)
        while not said or said[-1]["state"] == "changed" and len(said) < 3:     # a change counts when a second look agrees
            page.look(Path(shot).read_bytes())
            loop.exec()
        page.answer.disconnect(hear)
        out += [m for m in said if m not in out]
    return out


# ---------- what is drawn ----------
class Paper:
    """Takes the place of QPainter and of QPainterPath and writes down what is drawn."""
    log = []
    RenderHint = overlay.QPainter.RenderHint

    def __init__(self, *_):
        self.pen = self.brush = self.font = None

    def setPen(self, p): self.pen = p
    def setBrush(self, b): self.brush = b
    def setFont(self, f): self.font = f
    def setRenderHint(self, *_): pass

    def tone(self):
        p = self.pen
        c = p.color() if hasattr(p, "color") else p
        return TONES.get(c.name(), c.name()), p.widthF() if hasattr(p, "widthF") else 0

    def drawEllipse(self, at, r, _):
        tone, width = self.tone()
        self.log.append(["circle", at.x(), at.y(), r, width, tone])

    def drawLine(self, a, b):
        self.log.append(["line", a.x(), a.y(), b.x(), b.y(), self.pen.widthF(), self.tone()[0]])

    def drawPixmap(self, box, *_):
        self.log.append(["picture", box.x(), box.y(), box.width()])

    def drawRoundedRect(self, box, r, _):
        self.log.append(["box", box.x(), box.y(), box.width(), box.height(), r])

    def drawText(self, box, _, text):
        self.log.append(["text", box.x(), box.y(), box.width(), box.height(), self.font.pixelSize(), self.font.weight() > 500, self.tone()[0], text])

    def addText(self, at, f, text):
        self.log.append(["number", at.x(), at.y(), f.pixelSize(), text])

    def drawPath(self, _): pass
    def fillPath(self, *_): pass


def drawn(what):
    Paper.log = []
    what()
    return Paper.log


def view_case(msg, wide, high):
    v = overlay.TempleView()
    v.resize(wide, high)
    v.set(msg, reader.scale_for(high))
    log = drawn(lambda: v.draw(Paper()))
    last = max(i for i, x in enumerate(log) if x[0] == "box")
    board, listed = log[:last], log[last:]
    marks = []
    for x in board:             # what is drawn into a circle follows it
        if x[0] == "circle":
            marks.append({"at": x[1:5], "tone": x[5], "in": [], "n": None})
        elif x[0] == "number":
            marks[-1]["n"] = x[1:]
        else:
            marks[-1]["in"].append(x)
    texts = [x for x in listed if x[0] == "text"]
    box = listed[0]
    return {"msg": msg, "wide": wide, "high": high, "marks": short(marks), "title": texts[0][8], "head": texts[0][1:7],
            "lines": [[x[8], x[7]] for x in texts[1:]], "px": texts[1][5] if len(texts) > 1 else 0,
            "panel": [box[1], box[2], box[3], box[4] - sum(x[4] for x in texts[1:])]}


def variants(real, rnd):
    """The real answers in other states: placed tiles, other notes, nothing left, more on the way."""
    plans = [m for m in real if m["state"] == "plan"]
    out = []
    for n in range(30):
        m = copy.deepcopy(rnd.choice(plans))
        steps, later = m["steps"], m["later"]
        if rnd.random() < .5:
            m["placed"] = [st["i"] for st in steps if rnd.random() < .5]
        if rnd.random() < .3:
            m["steps"] = steps[:rnd.randrange(len(steps) + 1)]
        m["later"] = rnd.sample(later, rnd.randrange(min(12, len(later) + 1)))
        if rnd.random() < .3:
            m["later"] = []
        m["route"] = rnd.choice([[], rnd.sample(range(81), 6) + [st["i"] for st in steps]])
        m["notes"] = rnd.choice([[], ["Keep the Dynamo."], ["Reroll once.", "Destabilise after this."]])
        m["strategy"] = rnd.choice(["", m["strategy"], "Currency"])
        m["more"] = rnd.random() < .3
        m["upgrades"] = rnd.sample(range(81), rnd.randrange(4))
        for st in m["steps"] + m["later"]:
            if rnd.random() < .3:
                st["name"] = rnd.choice(list(overlay.CARD) + ["Unknown Room"])
        out.append(m)
    out += [{"state": "looking"}, {"state": "cards"}, {"state": "none"}, {"state": "error", "note": "x is not defined"}, {"state": "busy", "note": "Pick a room to upgrade."},
            {"state": "busy"}, {"state": "unclear", "unclear": ["C4 (Path or Garrison)"]}, {"state": "unclear", "unclear": [f"{c}{n} (?)" for c in "ABC" for n in (1, 2, 3)]}]
    return out


def bar_case(wide, high, shown):
    s = reader.scale_for(high)
    b = overlay.TempleBar()
    b.s, b.shown = s, shown
    b.resize(round(470 * s), round(42 * s))
    log = drawn(lambda: b.paintEvent(None))
    told = []
    b.pressed.connect(told.append)
    xs = [x / 4 for x in range(0, b.width() * 4, 53)]
    for x in xs:
        b.mousePressEvent(types.SimpleNamespace(position=lambda x=x: QPointF(x, 5)))
    return {"high": high, "size": [b.width(), b.height()], "shown": shown, "boxes": [x[1:5] for x in log if x[0] == "box"],
            "words": [x[8] for x in log if x[0] == "text"], "px": log[1][5], "clicks": [[x, t] for x, t in zip(xs, told)]}


# ---------- what is done, and when ----------
class Clock:
    now = 0


class Timer:
    def __init__(self, interval, hit): self.interval, self.hit, self.at = interval, hit, None
    def start(self): self.at = Clock.now + self.interval
    def stop(self): self.at = None


class Page:
    """Takes the place of temple.Temple."""
    def __init__(self, app): self.app, self.page = app, None; app.did.append("Open")
    def look(self, _): self.app.did.append("Look")
    def forget(self): self.app.did.append("Forget")
    def fresh(self): self.app.did.append("Refresh")
    def close(self): self.app.did.append("Close")


class Window:
    def __init__(self): self.visible = False
    def place(self, *a): self.at = [float(x) for x in a]
    def setVisible(self, on): self.visible = on
    def show(self): self.visible = True
    def hide(self): self.visible = False
    def update(self): pass


class View(Window):
    def __init__(self): super().__init__(); self.msg = self.plan = None
    def set(self, m, _s): self.msg, self.plan = m, m if m["state"] == "plan" else None


class Planner(Window):
    def __init__(self): super().__init__(); self.closed = types.SimpleNamespace(connect=lambda f: None)
    def raise_(self): pass
    def activateWindow(self): Fake.last.did.append("ShowPlanner")
    def setGeometry(self, *a): self.rect = list(a)
    def deleteLater(self): pass
    def setWindowTitle(self, _): pass
    def setWindowIcon(self, _): pass
    def setCentralWidget(self, w): self.web = w
    def centralWidget(self): return self.web


class Watch:
    def __init__(self, app): self.__dict__["app"] = app
    def __setattr__(self, name, value):
        if name in ("again", "fresh") and value:
            self.app.did.append({"again": "LookAgain", "fresh": "ReadAnew"}[name])


class Fake:
    """The parts of App that the methods on the temple use. The methods are the real ones."""
    last = None

    def __init__(self, rect=(0, 0, 1920, 1080)):
        Fake.last = self
        self.did, self.cfg, self.rect = [], {"temple": True}, rect
        self.console_open, self.shown, self.vaults = False, True, []
        self.temple = self.planner = None
        self.view, self.view_bar = View(), Window()
        self.view_bar.s = self.view_bar.shown = None
        self.watch = Watch(self)
        self.slow, self.idle = Timer(900, self.on_slow), Timer(180_000, self.drop_temple)

    def __getattr__(self, name):
        if name in ("draw_vaults", "draw_crystals", "refresh_uniques", "sheet_here", "save", "build_menu", "icon"):
            return lambda *a: None
        if name.startswith("__") or name not in overlay.App.__dict__:
            raise AttributeError(name)
        return types.MethodType(overlay.App.__dict__[name], self)

    def start_temple(self):
        if not self.temple:
            self.temple = Page(self)


def story(real, rnd):
    """A random course of events: what the real methods did after each, and what is on the screen then."""
    Clock.now = 0
    app, out = Fake(), []
    plans = [m for m in real if m["state"] == "plan"]
    for _ in range(50):
        app.did = []
        what = rnd.choice(["open", "open", "shut", "look", "look", "look", "plan", "plan", "answer", "answer", "wait", "wait", "refresh", "planner", "toggle", "closed", "want"])
        arg = None
        if what == "open": app.on_console_open(True)
        elif what == "shut": app.on_console_open(False)
        elif what == "look": app.on_console((overlay.np.zeros((2, 2, 3), "uint8"), app.rect))
        elif what in ("plan", "answer"):
            if not app.temple:
                continue                    # nobody is there to say anything
            arg = {"state": "plan", "steps": len(rnd.choice(plans)["steps"])} if what == "plan" else \
                rnd.choice([{"state": s} for s in ("unclear", "cards", "busy", "none", "changed", "error")] + [{"state": "none", "old": True}, {"state": "cards", "old": True}])
            app.on_answer(dict(arg))
            what = "answer"
        elif what == "wait":
            arg = rnd.choice([100, 899, 900, 1500, 60_000, 179_999, 180_000])
            end = Clock.now + arg
            while True:
                due = sorted((t.at, n) for n, t in enumerate((app.slow, app.idle)) if t.at is not None and t.at <= end)
                if not due:
                    break
                t = (app.slow, app.idle)[due[0][1]]
                Clock.now, t.at = t.at, None
                t.hit()
            Clock.now = end
        elif what in ("refresh", "planner", "toggle"): app.temple_button(what)
        elif what == "closed":
            if not app.planner:
                continue
            app.planner_closed()
        elif what == "want": app.toggle_temple()
        # Python shows and hides at once; "Draw" is the caller's to do, so what is seen is compared instead
        out.append([what, arg, app.did, app.view.visible, app.view_bar.visible, app.view.msg["state"] if app.view.msg else None, app.temple is not None, app.planner is not None])
    return out


def places():
    """Where the bar and the planner's window go for a game of some size."""
    out = []
    for rect in ((0, 0, 1920, 1080), (0, 0, 2560, 1440), (0, 0, 3840, 2160), (-1920, 31, 1280, 720), (-1613, -7, 1601, 901), (100, 50, 1437, 1093), (5, 5, 800, 600)):
        app = Fake(rect)
        app.on_console_open(True)
        app.open_planner()
        out.append({"rect": rect, "bar": app.view_bar.at, "planner": app.planner.rect})
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["--pictures"]:
        write("answers.json", answers(sys.argv[2:]))
    real = json.loads((HERE / "cases" / "answers.json").read_text(encoding="utf-8"))
    rnd = random.Random(7)
    sizes = [(1920, 1080), (2560, 1440), (3840, 2160), (1280, 720), (2001, 1125), (1366, 768)]
    overlay.QPainter = overlay.QPainterPath = Paper
    views = [view_case(m, *sizes[n % len(sizes)]) for n, m in enumerate(real + variants(real, rnd))]
    bars = [bar_case(w, h, shown) for w, h in sizes for shown in (True, False)]
    overlay.Planner = Planner
    fake = types.ModuleType("PySide6.QtWebEngineWidgets")
    fake.QWebEngineView = lambda *_: types.SimpleNamespace(setPage=lambda _: None)
    sys.modules["PySide6.QtWebEngineWidgets"] = fake
    write("view.json", {"views": views, "bars": bars, "places": places()})
    write("keeper.json", [story(real, rnd) for _ in range(40)])
