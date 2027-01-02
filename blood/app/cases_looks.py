"""What overlay.py answers about the crystals, the bag and the windows that step aside, for looks_tests.blood.

Run it from the folder above `blood`: python blood/app/cases_looks.py. It uses the methods of the real App on a stand-in,
so there is no window and no tray icon."""
import json
import random
import sys
import types
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import overlay  # noqa: E402
from PySide6.QtCore import QRect  # noqa: E402

App, dice = overlay.App, random.Random(5)


class Window:
    """One of ours: where it is, whether it is open, and whether it has the keyboard."""
    jobs = ()

    def __init__(self, box=(0, 0, 10, 10)):
        self.box, self.seen, self.active = box, False, False

    def isVisible(self): return self.seen
    def isActiveWindow(self): return self.active
    def geometry(self): return QRect(*self.box)
    def show(self): self.seen = True
    def hide(self): self.seen = False


def stand_in(**more):
    a = mock.MagicMock()
    a.cfg = {"crystals": None, "crystals_at": 0, "crystals_won": 0, "run_paid": False, "temple_seed": 0, "show_crystals": True}
    a.place = types.SimpleNamespace(code=None, seed=0, login=0)
    a.rect, a.covered, a.stash_open, a.bag, a.console_open = (0, 0, 1920, 1080), False, False, False, False
    a.price_window = a.sheet_window = a.craft_window = None
    for name in ("on_crystals", "on_crystal_won", "crystals_by_log", "mind_beacons", "toggle_crystals", "draw_crystals", "runs_sure", "bag_hidden", "mind_bag", "leave_sheet"):
        setattr(a, name, getattr(App, name).__get__(a))
    for key, value in more.items():
        setattr(a, key, value)
    return a


def crystals():
    """A long play: read at the console, won in maps, another character, other areas. After each step what is kept, what
    the core shows, and whether the watcher was given something new to look for beacons with."""
    out = []
    a = stand_in()
    friendly = {"HideoutDivine", "G1_town"}
    a.may_craft = lambda: a.place.code is None or a.place.code in friendly
    a.watch.beacons = None
    now = [1000]
    with mock.patch.object(overlay.time, "time", lambda: now[0]), mock.patch.object(overlay, "print", lambda *_, **__: None, create=True):
        a.mind_beacons()
        for _ in range(400):
            now[0] += dice.choice((0, 1, 30))
            what = dice.choice(("read", "won", "won", "won", "go", "go", "go", "login", "show"))
            if not a.cfg["show_crystals"] and dice.random() < .7:
                what = "show"
            step, before = {"what": what, "now": now[0], "args": [], "code": None}, a.watch.beacons
            a.crystal_view.reset_mock()
            if what == "read":
                step["args"] = [dice.choice((0, 5, 12, 58, 60)), 60, dice.choice((-1, 0, 1))]
                a.on_crystals(step["args"][0], 60, None if step["args"][2] < 0 else bool(step["args"][2]))
            elif what == "won":
                a.on_crystal_won()
            elif what == "go":
                step["code"] = a.place.code = dice.choice((None, "HideoutDivine", "G1_town", "MapMausoleum", "MapSwamp", "IncursionTemple", "IncursionTemple", "IncursionHubEndgame"))
                a.place.seed = dice.choice((1, 2, 3))
                step["args"] = [a.place.seed]
                a.crystals_by_log()
            elif what == "login":               # the area after it follows with "go"
                a.place.login = now[0]
                a.draw_crystals()
            else:
                a.toggle_crystals()
            c = a.cfg
            step["kept"] = [*(c["crystals"] or (-1, -1)), c["crystals_at"], c["crystals_won"], int(c["run_paid"]), c["temple_seed"]]
            shown = a.crystal_view.set.call_args
            step["sure"] = int(shown.args[3]) if shown else -1 if a.crystal_view.hide.called else -2       # shown, hidden, left as it was
            on = a.watch.beacons
            step["beacons"] = [int(on is not None), int(on is not None and on is not before)]
            out.append(step)
    return out


def hidden():
    """Whether a bag that can't be seen is still open: the game, the mouse, our three windows."""
    out = []
    for _ in range(300):
        w, h = dice.choice(((1280, 720), (1920, 1080), (2560, 1440), (3440, 1440)))
        x, y = dice.choice(((0, 0), (0, 0), (1920, -200)))
        a = stand_in(rect=(x, y, w, h))
        mouse = x + round(w * dice.uniform(.5, 1)), y + round(h * dice.uniform(.4, 1))
        if dice.random() < .7:
            mouse = x + w // 4, y + h // 4
        boxes = []
        for name in ("price_window", "sheet_window", "craft_window"):
            box = x + round(w * dice.uniform(.2, .9)), y + round(h * dice.uniform(.2, .9)), round(w * .2), round(h * .2)
            win = Window(box)
            win.seen = dice.random() < .4
            if dice.random() < .9:
                setattr(a, name, win)
                boxes += [[*box, int(win.seen)]]
            else:
                boxes += [[0, 0, 0, 0, 0]]
        with mock.patch.object(overlay.screen, "cursor", lambda: mouse):
            out.append({"rect": [x, y, w, h], "mouse": list(mouse), "boxes": boxes, "hidden": bool(a.bag_hidden())})
    assert .2 < sum(c["hidden"] for c in out) / len(out) < .8
    return out


def aside():
    """Plays with our windows while other programs come to the front: [game in front, the game can be seen, which are
    opened or closed, which has the keyboard] and which can be seen then."""
    out = []
    for _ in range(40):
        play, seen = [], [True]
        sheet, price, bench = Window(), Window(), Window()
        a = stand_in(rect=None, sheet_window=sheet, price_window=price, craft_window=bench, sheet_back=False, price_back=False, craft_back=False, over_game=False, craft_over=False, want_picture=0.0, state=None)
        all_three = (("sheet", sheet), ("cost", price), ("bench", bench))
        back = {"sheet": "sheet_back", "cost": "price_back", "bench": "craft_back"}
        front = False
        with mock.patch.object(overlay.screen, "game_seen", lambda: seen[0]), mock.patch.object(overlay.screen, "ours_in_front", lambda: False), mock.patch.object(overlay.QTimer, "singleShot", lambda _, f: f()):
            App.on_game(a, (0, 0, 1920, 1080))          # it was seen once
            front = True
            for _ in range(25):
                went = dice.random() < .35
                if went:
                    front = not front
                seen[0] = front or dice.random() < .4
                keys = "" if front else dice.choice(("", "", "", "sheet", "cost", "bench"))
                for name, w in all_three:
                    w.active = name == keys and w.seen
                change = ""
                if dice.random() < .5:
                    change, w = dice.choice(all_three)
                    if change == "cost" and not front:  # from outside the game it may stay here, see Looks.step
                        change = ""
                    elif w.seen or getattr(a, back[change]):
                        if not w.seen:                  # it is aside: nobody can close it
                            change = ""
                        else:
                            w.seen = False
                    else:
                        w.seen = True
                        if change == "sheet":
                            a.over_game = front
                        if change == "bench":
                            a.craft_over = front
                    if change:
                        keys = ""
                        for _, other in all_three:
                            other.active = False
                if went:
                    App.on_game(a, (0, 0, 1920, 1080) if front else None)
                else:
                    a.rect = (0, 0, 1920, 1080) if front else None
                    a.leave_sheet()
                play.append({"front": front, "seen": seen[0], "change": change, "keys": keys, "shown": [int(w.seen) for _, w in all_three]})
        out.append(play)
    return out


if __name__ == "__main__":
    got = {"crystals": crystals(), "hidden": hidden(), "aside": aside()}
    (Path(__file__).parent / "cases" / "looks.json").write_text(json.dumps(got, separators=(",", ":")), encoding="utf-8", newline="\n")
    print({k: len(v) for k, v in got.items()})
