"""Run from the project folder:  python -m unittest discover tests

The pictures are real stash panels at 1080p; every number was checked by eye. They are not part
of the repository, so the tests that need them are skipped where they are missing.
"""
import hashlib
import io
import itertools
import json
import sys
import tempfile
import time
import unittest
from unittest import mock
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
import crystals
import history
import mapreader
import prices
import uniques
import watcher
import reader
import screen
import tracker
import update
from watcher import ConsoleSight, MapSight, StashReader

needs_pictures = unittest.skipUnless((HERE / "currency_a.png").exists(), "no pictures here")

ORDER = ["Orb of Transmutation", "Greater Orb of Transmutation", "Perfect Orb of Transmutation", "Orb of Alchemy",
         "Vaal Orb", "Orb of Annulment", "Lesser Jeweller's Orb", "Greater Jeweller's Orb", "Perfect Jeweller's Orb",
         "Orb of Augmentation", "Greater Orb of Augmentation", "Perfect Orb of Augmentation", "Orb of Chance",
         "Fracturing Orb", "Divine Orb", "Artificer's Orb", "Regal Orb", "Greater Regal Orb", "Exalted Orb",
         "Greater Exalted Orb", "Chaos Orb", "Greater Chaos Orb", "Arcanist's Etcher", "Armourer's Scrap",
         "Blacksmith's Whetstone", "Glassblower's Bauble", "Gemcutter's Prism", "Scroll of Wisdom",
         "Regal Shard", "Chance Shard"]
TRUTH = {
    "currency_a": [99, 158, 25, 90, 31, 1, 48, 11, 2, 83, 154, 8, 9, 2, 12, 31, 53, 3, 12, 0, 34, 3, 10, 29, 31, 1, 8, 406, 7, 1],
    "currency_b": [97, 153, 24, 87, 33, 0, 46, 11, 2, 82, 150, 8, 9, 1, 12, 29, 50, 3, 24, 0, 28, 3, 10, 28, 31, 1, 4, 406, 2, 0],
    "currency_c": [65, 15, 1, 19, 9, 0, 10, 0, 1, 97, 16, 0, 0, 0, 14, 9, 19, 0, 26, 1, 3, 0, 3, 12, 11, 1, 8, 0, 9, 5],
}
FREE = {"currency_a": [5, 1, 3, 2, 2], "currency_b": [5, 1, 3, 2, 2], "currency_c": [2, 1, 3, 6, 2, 1, 1]}


def look(name, height, cursor=None):
    im = Image.open(HERE / f"{name}.png").convert("RGB")
    k = height / 1080
    if k != 1:
        im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    return StashReader().look(np.asarray(im), reader.scale_for(height), cursor)


class Stash(unittest.TestCase):
    @needs_pictures
    def test_every_currency_stack(self):
        for name, truth in TRUTH.items():
            for height in (1080, 1440, 2160):
                with self.subTest(name=name, height=height):
                    st = look(name, height)
                    self.assertEqual(st["tab"], "Currency")
                    fixed = {sl["name"]: st["items"][i][1] for i, sl in enumerate(st["slots"]) if sl["name"] and i in st["items"]}
                    self.assertEqual(fixed, {n: c for n, c in zip(ORDER, truth) if c})
                    free = [st["items"][i][1] for i, sl in enumerate(st["slots"]) if not sl["name"] and i in st["items"]]
                    self.assertEqual(free, FREE[name])

    @needs_pictures
    def test_free_slots_are_named_or_left_out(self):
        st = look("currency_a", 1440)
        names = [st["items"][i][0] for i, sl in enumerate(st["slots"]) if not sl["name"] and i in st["items"]]
        self.assertEqual(names, ["Gnawed Rib", "Gnawed Collarbone", "Gnawed Jawbone", "Omen of Sinistral Necromancy", "Preserved Cranium"])

    @needs_pictures
    def test_tooltip_hides_slots_and_is_reported(self):
        st = look("essences_tooltip", 1440, (805, 440))
        self.assertEqual(st["tab"], "Essences")
        self.assertGreater(st["unseen"], 5)
        by = {sl["name"]: st["items"].get(i) for i, sl in enumerate(st["slots"])}
        self.assertIsNone(by["Perfect Essence of the Mind"])            # under the tooltip
        self.assertEqual(by["Perfect Essence of Sorcery"][1], 1)        # under the mouse
        self.assertEqual(by["Greater Essence of Electricity"][1], 6)

    @needs_pictures
    def test_remembers_covered_slots(self):
        r, s = StashReader(), reader.scale_for(1080)
        a = np.asarray(Image.open(HERE / "currency_a.png").convert("RGB"))
        before = r.look(a, s)["items"]
        covered = a.copy()
        covered[130:300, 150:660] = 5
        self.assertEqual(r.look(covered, s)["items"], before)

    @needs_pictures
    def test_a_change_counts_when_seen_twice(self):
        r, s = StashReader(), reader.scale_for(1080)
        a, b = (np.asarray(Image.open(HERE / f"{n}.png").convert("RGB")) for n in ("currency_a", "currency_b"))
        before = r.look(a, s)["items"]
        self.assertEqual(r.look(b, s)["items"], before)         # one odd look changes nothing
        self.assertEqual(r.look(a, s)["items"], before)
        self.assertEqual(r.look(b, s)["items"], before)
        self.assertEqual(r.look(b, s)["items"], look("currency_b", 1080)["items"])

    @needs_pictures
    def test_the_mouse_changes_nothing(self):
        r, s = StashReader(), reader.scale_for(1080)
        a = np.asarray(Image.open(HERE / "currency_a.png").convert("RGB"))
        first = r.look(a, s)
        for x in range(40, 640, 25):
            st = r.look(a, s, (x, 90))
            self.assertEqual((st["items"], st["clear"]), (first["items"], first["clear"]))

    def test_other_screens_are_not_a_stash(self):
        rng = np.random.default_rng(1)
        for a in (np.zeros((803, 665, 3), np.uint8), rng.integers(0, 255, (803, 665, 3), np.uint8)):
            self.assertIsNone(StashReader().look(a, reader.scale_for(1080)))

    @needs_pictures
    def test_title(self):
        s = reader.scale_for(1080)
        x, y, w, h = reader.title_box("stash", 1920, s)
        g = np.asarray(Image.open(HERE / "currency_a.png").convert("L").crop((x, y, x + w, y + h)), np.float32)
        self.assertGreater(reader.title_score(g, "Stash", s), 0.6)
        self.assertLess(reader.title_score(g, "Temple Console", s), 0.2)


class Prices(unittest.TestCase):
    PAGE = {"core": {"primary": "divine", "rates": {"exalted": 300.0, "chaos": 25.0}, "items": [{"id": "chaos", "name": "Chaos Orb"}]},
            "items": [{"id": "x", "name": "Thing"}], "lines": [{"id": "x", "primaryValue": 0.5}, {"id": "chaos", "primaryValue": 0.04}]}

    def test_units(self):
        b = prices.parse("L", [self.PAGE])
        self.assertEqual([b.price("Thing", u) for u in prices.UNITS], [0.5, 150.0, 12.5])
        self.assertAlmostEqual(b.price("Chaos Orb", "chaos"), 1.0)
        self.assertIsNone(b.price("Unheard of", "divine"))

    def test_other_primary(self):
        page = {"core": {"primary": "exalted", "rates": {"divine": 1 / 300, "chaos": 1 / 12}, "items": []},
                "items": [{"id": "x", "name": "Thing"}], "lines": [{"id": "x", "primaryValue": 150}]}
        b = prices.parse("L", [page])
        self.assertAlmostEqual(b.price("Thing", "divine"), 0.5)
        self.assertAlmostEqual(b.price("Thing", "exalted"), 150)
        self.assertAlmostEqual(b.price("Thing", "chaos"), 12.5)

    def test_show(self):
        self.assertEqual([prices.show(v) for v in (None, 0, 0.00001, 0.049, 0.05, 1.55, 12, 310.9, 1234, 45678)],
                         ["–", "0", "<0.1", "<0.1", "0.1", "1.6", "12.0", "310.9", "1.2k", "45.7k"])

    def test_one_cheap_piece_is_shown_in_exalted(self):
        rates = {"divine": 1.0, "exalted": 300.0, "chaos": 25.0}
        self.assertEqual(prices.readable(0.01, "divine", rates), (3.0, "exalted"))
        self.assertEqual(prices.readable(0.5, "divine", rates), (0.5, "divine"))
        self.assertEqual(prices.readable(0.01, "chaos", rates), (0.25, "chaos"))

    def test_the_items_have_a_description(self):
        about = json.loads((reader.DATA / "about.json").read_text(encoding="utf-8"))
        names = {sl["name"] for lay in reader.LAYOUTS for sl in lay["slots"] if sl["name"]}
        self.assertEqual(names - set(about), set())
        self.assertFalse([n for n, t in about.items() if "[" in t or "{" in t or "|" in t])


class Tracking(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.file = Path(self.dir.name) / "tracker.json"
        self.t = tracker.Tracker(self.file)
        self.book(a=1.0, b=0.5)

    def book(self, league="L", **divine):
        self.t.set_book(prices.Book(league, 0, divine, {"divine": 1.0, "exalted": 100.0, "chaos": 10.0}))

    def test_gain_is_items_not_prices(self):
        self.t.record("L", "Currency", {"a": 5, "b": 4}, 1000)
        self.assertEqual((self.t.total("L"), self.t.gain("L")), (7.0, 0))
        self.t.record("L", "Currency", {"a": 7, "b": 2}, 2000)
        self.assertEqual(self.t.gain("L"), 1.0)
        self.assertEqual(self.t.changes("L"), [("a", 2, 2.0), ("b", -2, -1.0)])
        self.book(a=3.0, b=0.5)
        self.assertEqual((self.t.total("L"), self.t.gain("L")), (22.0, 5.0))

    def test_a_new_tab_is_not_a_gain_or_a_jump(self):
        self.t.record("L", "Currency", {"a": 5}, 1000)
        self.t.record("L", "Essences", {"b": 10}, 2000)
        self.assertEqual(self.t.gain("L"), 0)
        self.assertEqual(self.t.line("L", "divine"), [(1000, 10.0), (2000, 10.0)])
        self.assertEqual(self.t.line("L", "exalted")[-1], (2000, 1000.0))

    def test_everything_in_one_list(self):
        self.t.record("L", "Currency", {"a": 5, "b": 1}, 1000)
        self.t.record("L", "Runes", {"b": 3, "unpriced": 2}, 1100)
        self.assertEqual(self.t.everything("L"), [("a", 5, 5.0, ["Currency"]), ("b", 4, 2.0, ["Currency", "Runes"]),
                                                  ("unpriced", 2, None, ["Runes"])])
        self.assertEqual(sum(r[2] or 0 for r in self.t.everything("L")), self.t.total("L"))

    def test_moving_between_tabs_is_no_change(self):
        self.t.record("L", "Currency", {"a": 5}, 1000)
        self.t.record("L", "Runes", {"b": 1}, 1100)
        self.t.record("L", "Currency", {"a": 3}, 1200)
        self.t.record("L", "Runes", {"b": 1, "a": 2}, 1300)
        self.assertEqual(self.t.changes("L"), [])

    def test_sessions(self):
        self.t.record("L", "Currency", {"a": 5}, 1000)
        self.t.record("L", "Currency", {"a": 6}, 1000 + tracker.SESSION_GAP)
        self.assertEqual(self.t.gain("L"), 1.0)
        self.t.record("L", "Currency", {"a": 9}, 2000 + 2 * tracker.SESSION_GAP)
        self.assertEqual(self.t.gain("L"), 3.0)         # since the last time it was seen
        self.t.new_session("L")
        self.assertEqual(self.t.gain("L"), 0)

    def test_kept_apart_and_kept_on_disk(self):
        self.t.record("L", "Currency", {"a": 5}, 1000)
        self.t.record("Other", "Currency", {"a": 50}, 1000)
        again = tracker.Tracker(self.file)
        self.assertEqual(again.leagues, self.t.leagues)
        self.assertEqual(again.league("L")["tabs"]["Currency"]["items"], {"a": 5})
        self.assertEqual(again.league("Other")["points"], [])   # no prices for that league were loaded

    def test_a_missing_price_page_changes_nothing(self):
        self.t.record("L", "Currency", {"a": 5}, 1000)
        self.book(b=0.5)
        self.assertEqual(self.t.total("L"), 5.0)

    def test_a_broken_file_is_put_aside(self):
        self.file.write_text("{broken")
        self.assertEqual(tracker.Tracker(self.file).leagues, {})
        self.assertEqual(len(list(self.file.parent.glob("tracker-unreadable-*"))), 1)

    def test_old_points_thin_out(self):
        for i in range(200):
            self.t.record("L", "Currency", {"a": i + 1}, 1_000_000 + i * 120)
        self.t.record("L", "Currency", {"a": 1}, 1_000_000 + 30 * 86400)
        pts = self.t.league("L")["points"]
        self.assertLess(len(pts), 12)
        self.assertEqual(pts[-2][1]["Currency"], 200)

    def test_contents(self):
        st = {"unseen": 0, "items": {0: ("a", 5), 1: ("b", None), 2: (None, 3), 3: ("a", 2)}}
        self.assertEqual(tracker.contents(st, {"b": 4}), {"a": 7, "b": 4})
        self.assertIsNone(tracker.contents({**st, "unseen": 1}))


def draw_map(symbols, height):
    """A made-up map: rough ground with symbols from the game on it."""
    rng = np.random.default_rng(4)
    ground = Image.fromarray(rng.integers(20, 90, (90, 160, 3), np.uint8)).resize((height * 16 // 9, height), Image.BICUBIC)
    z = height / 720
    for i, name in enumerate(symbols):
        n = round(136 * mapreader.SCALE * z)
        im = Image.fromarray(mapreader._icons()[name]).resize((n, n), Image.LANCZOS)
        ground.paste(im, (round((90 + i % 12 * 90) * z), round((90 + i // 12 * 90) * z)), im)
    return np.asarray(ground)


class CampaignMap(unittest.TestCase):
    CROWD = ["Boss", "BossDone", "Boss", "QuestionMark", "QuestionMarkDone", "RareMonster", "RareMonsterDone"]

    def read(self, symbols, height=1440):
        got = mapreader.find(draw_map(self.CROWD + symbols, height))
        return got["act"], sorted((m["kind"], m["open"]) for m in got["marks"])

    def test_taken_and_missing(self):
        for height in (1080, 1440, 2160):
            self.assertEqual(self.read(["BossUpgrade", "BossUpgradeDone", "Act1_UnaLute", "BossUpgrade"], height),
                             (1, [("boss", False), ("boss", True), ("boss", True), ("lute", True)]))
        self.assertEqual(self.read(["QuestionMarkUpgradeDone", "Act3_SnakePotionRed", "BossUpgradeDone"]),
                         (3, [("boss", False), ("draught", False), ("event", False)]))
        self.assertEqual(self.read(["QuestionMarkUpgrade", "Act4_GoddessOfJustice"]), (4, [("event", True), ("goddess", True)]))
        self.assertEqual(self.read([]), (None, []))

    def test_every_symbol_with_a_bonus(self):
        for kind, s in mapreader.table()["symbols"].items():
            names = s["open"] + s["done"]
            self.assertEqual(self.read(names)[1], sorted([(kind, True)] * len(s["open"]) + [(kind, False)] * len(s["done"])), kind)

    def test_other_screens_are_not_the_map(self):
        self.assertIsNone(mapreader.find(draw_map([], 1080)))
        self.assertIsNone(mapreader.find(np.zeros((1080, 1920, 3), np.uint8)))

    def test_list(self):
        def states(act, *marks):
            title, rows, note = mapreader.summary({"act": act, "marks": [{"kind": k, "open": o, "x": 0, "y": 0} for k, o in marks]})
            return {r[1]: r[0] for r in rows}, note
        got, _ = states(1, ("lute", False), *[("boss", True)] * 4)
        self.assertEqual(got, {"Una's Lute": "done", **dict.fromkeys(("The Crowbell", "King in the Mists", "Beira", "Candlemass"), "open")})
        got, note = states(1, ("boss", True), ("boss", False))
        self.assertEqual((got["Beira"], got["Una's Lute"]), ("one", "away"))
        self.assertEqual(note, "Bosses that look alike: 1 to take, 1 done, 2 not on the map yet")
        self.assertEqual(states(4)[0]["Omniphobia"], "ask")

    def test_all_points_are_listed(self):
        points = [b["reward"] for rows in mapreader.table()["acts"].values() for b in rows if "point" in b["reward"]]
        self.assertEqual((points.count("2 passive points"), points.count("1 passive point")), (12, 1))

    def test_searches_only_a_new_still_sight(self):
        a, b = np.zeros((60, 100), np.float32), np.full((60, 100), 90, np.float32)
        sight = MapSight()
        self.assertEqual([sight.look(x, t) for t, x in ((5, a), (6, a), (7, a), (8, b), (9, a), (10, a))],
                         [None, "read", None, None, None, None])
        sight.shown = True
        self.assertEqual([sight.look(x, t) for t, x in ((11, a), (12, b), (13, b))], [None, "gone", "read"])


class GameLog(unittest.TestCase):
    def follow(self, *lines):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.file = Path(self.dir.name) / "Client.txt"
        self.file.write_bytes(b"")
        self.h = history.History(self.file)
        self.add(*lines)
        return self.h

    def add(self, *lines):
        with open(self.file, "ab") as f:
            for x in lines:
                text = {tuple: lambda: f'Generating level {x[1]} area "{x[0]}" with seed 1',
                        int: lambda: f"[INFO Client 1] : You have received {'2' if x == 2 else 'a'} Passive Skill Point{'s' if x == 2 else ''}.",
                        str: lambda: x}[type(x)]()
                f.write(f"2026/12/12 10:00:00 1 a {text}\r\n".encode())
        self.h.read()

    LEVEL = "[INFO Client 1] : {} (Titan) is now level {}"

    def test_points(self):
        h = self.follow(("G1_1", 1), self.LEVEL.format("Me", 2), ("G1_11", 10), ("G1_13_1", 11), ("G1_town", 15), 2, 2,
                        self.LEVEL.format("Me", 23), ("G2_town", 32), ("HideoutX", 65), ("G2_4_1", 22), 2,
                        "[INFO Client 1] : You have received 2 Weapon Set Passive Skill Points.",
                        "[INFO Client 1] @From Friend: You have received 2 Passive Skill Points.",
                        self.LEVEL.format("Friend", 40))
        self.assertEqual((h.now.name, h.now.level, len(h.now.points)), ("Me", 23, 3))
        got = history.points(h.now)
        self.assertEqual({k for k, v in got.items() if v == "done"}, {"The Crowbell", "Una's Lute", "Kabala"})
        self.assertEqual(got["Yama the White"], "open")
        self.add(("G5_4", 30), 2)
        self.assertEqual(history.points(h.now)["Armando"], "done")

    def test_unsure_and_new_character(self):
        h = self.follow(("G1_1", 1), self.LEVEL.format("Me", 2), ("G1_11", 10), ("G1_13_1", 11), ("G1_town", 15), 2)
        self.assertEqual({history.points(h.now)[k] for k in ("The Crowbell", "Una's Lute")}, {"one"})
        self.add(("G1_1", 1), self.LEVEL.format("Alt", 2))
        self.assertEqual((h.now.name, h.now.points), ("Alt", []))
        self.add(self.LEVEL.format("Me", 14))
        self.assertEqual((h.now.name, len(h.now.points)), ("Me", 1))

    def test_missing_uses_the_map(self):
        h = self.follow(("G1_1", 1), self.LEVEL.format("Me", 2), ("G1_2", 4), ("G1_12", 9))
        sure, unsure, done = history.missing(h.now, {"Beira": "done"})
        self.assertIn("Candlemass", [r[1] for r in sure])
        self.assertEqual([r[1] for r in unsure], ["King in the Mists"])
        self.assertEqual([r[1] for r in done], ["Beira"])

    def test_map_and_log_together(self):
        got = {"act": 1, "marks": [{"kind": "boss", "open": o, "x": 0, "y": 0} for o in (False, False, True)]}
        rows = {r[1]: r[0] for r in mapreader.summary(got, {"The Crowbell": "done", "Candlemass": "away", "Beira": "open"})[1]}
        self.assertEqual(rows["King in the Mists"], "done")
        self.assertEqual((rows["The Crowbell"], rows["Beira"], rows["Candlemass"]), ("done", "open", "away"))


class Placement(unittest.TestCase):
    @staticmethod
    def moved(by, **more):
        layouts = json.loads(json.dumps(reader.LAYOUTS))
        tab = next(lay for lay in layouts if lay["tab"] == "Currency")
        tab.update(more)
        for sl in tab["slots"]:
            sl["y"] -= by
        return mock.patch.object(reader, "LAYOUTS", layouts)

    @needs_pictures
    def test_a_tab_drawn_lower_than_the_files_say(self):
        right = look("currency_a", 1440)["items"]
        with self.moved(12, lower=12):                      # known, like Fragments
            self.assertEqual(look("currency_a", 1440)["items"], right)
        with self.moved(7), mock.patch.dict(reader._nudge, clear=True):     # not known: found by itself
            st = look("currency_a", 1440)
            self.assertAlmostEqual(reader._nudge[("Currency", 0.9)][1], 7, delta=3)
            self.assertEqual(st["items"], right)

    @needs_pictures
    def test_the_others_stay_where_they_are(self):
        with mock.patch.dict(reader._nudge, clear=True):
            for name in ("currency_a", "currency_b", "essences_tooltip"):
                look(name, 1440)
            self.assertEqual(reader._nudge, {})


class UnderTheTip(unittest.TestCase):
    def setUp(self):
        import overlay
        self.tip = overlay.Tip()
        self.slots = [{"name": f"{x},{y}", "x": x * 100, "y": y * 100, "w": 78, "h": 78} for y in range(10) for x in range(3)]
        self.clear = [True] * 30

    def look(self, i, now, clear=None, hover=None, empty=()):
        st = {"tab": "T", "items": {n: ("x", 1) for n in range(30) if n not in empty}, "slots": self.slots, "origin": (0, 0), "scale": 1.0, "clear": clear or self.clear, "hover": hover}
        x, y = (self.slots[i]["x"] + 5, self.slots[i]["y"] + 5) if i is not None else (5000, 5000)
        return self.tip.look(st, x, y, now)

    def test_only_what_is_under_the_box(self):
        self.assertEqual(self.look(None, 1.0), frozenset())
        hidden = self.look(25, 2.0)                              # the 9th row: at once, only the rows above it
        self.assertEqual({i // 3 for i in hidden}, {4, 5, 6, 7})
        covered = [not 6 * 3 <= i < 8 * 3 for i in range(30)]    # the box turns out to hide two rows
        self.look(25, 2.2, covered, 25)
        self.assertEqual({i // 3 for i in self.look(25, 2.4, covered, 25)}, {6, 7})
        odd = [c and i != 28 for i, c in enumerate(covered)]     # a slot elsewhere that can't be made out
        self.assertEqual({i // 3 for i in self.look(25, 2.45, odd, 25)}, {6, 7})
        self.assertEqual(self.look(None, 2.5, covered, 25), self.look(25, 2.6, covered, 25))
        self.assertEqual(self.look(None, 3.2), frozenset())

    def test_an_empty_slot_hides_nothing(self):
        for t in range(6):                                       # the mouse rests on it: the game opens no box
            self.assertEqual(self.look(25, 5 + t / 10, None, 25, {25}), frozenset())
        self.assertEqual(self.look(22, 6.0, None, None, {25}), self.look(22, 6.05, None, None, {25}))
        self.assertTrue(self.look(22, 6.1, None, None, {25}))    # an item next to it still makes room for its box
        covered = [i != 19 for i in range(30)]                   # something does lie over a number: that one goes
        for t in range(3):
            got = self.look(25, 7 + t / 10, covered, 25, {25})
        self.assertEqual(got, frozenset({19}))


class LeagueItems(unittest.TestCase):
    """Forgemarks and Bloodvials lie in free slots, so they are known by their pictures alone."""

    def test_each_is_recognised(self):
        names, _, _, icons = reader._icons()
        for name in ("Bloodvial of Eldra", "Bloodvial of Komaki", "Bloodvial of Rithva", "Bloodvial of Sevira",
                     "Crimson Iron", "Sanguine Iron", "Sovereign Iron", "Vermilion Gold", "Auric Gold", "Eternal Gold",
                     "Scarlet Hide", "Incurable Hide", "Undying Hide", "Sanguar Resin", "Sanguar Thread", "Sanguar Oil",
                     "Raw Bloodstone"):
            slot = np.zeros((88, 88, 3), np.uint8)
            slot[:] = reader._NAVY
            slot[2:86, 2:86] = np.asarray(Image.fromarray(icons[names.index(name)].astype(np.uint8)).resize((84, 84)))
            slot[8:22, 10:16] = 255     # a stack of one
            got, score, lead = reader.name_icon(slot, (0, 0, 88, 88), 1.0)
            self.assertEqual(got, name)
            self.assertTrue(score >= .85 and lead >= .03, (name, score, lead))


class ConsoleReading(unittest.TestCase):
    def reads(self, picture, seconds, sight=None, start=10.0):
        """When the console is read, looking 4 times a second at picture(n)."""
        sight = sight or ConsoleSight()
        return [round(n / 4, 2) for n in range(seconds * 4) if sight.look(picture(n), start + n / 4)], sight

    def test_reads_once_and_after_a_change(self):
        a, b = np.zeros((90, 300), np.float32), np.zeros((90, 300), np.float32)
        b[20:40, 10:40] = 120
        got, sight = self.reads(lambda n: a, 10)
        self.assertEqual(len(got), 1)
        got, _ = self.reads(lambda n: b, 5, sight, 30.0)
        self.assertEqual(len(got), 1)
        self.assertLess(got[0], 1)

    def test_a_glow_cannot_stop_it(self):
        def glowing(n):
            a = np.zeros((90, 300), np.float32)
            a[30:33, 40:50] = n * 97 % 251
            if n >= 40:
                a[60:80, 10:40] = 120       # the cards change after 10 seconds
            return a
        got, _ = self.reads(glowing, 16)
        self.assertLess(got[0], 3)
        self.assertTrue(any(10 <= t < 13 for t in got), got)


class ScreenShare(unittest.TestCase):
    def test_one_picture_of_the_game_alone(self):
        whole = np.arange(600 * 800 * 3, dtype=np.uint32).reshape(600, 800, 3)
        asked = []

        def copy(x, y, w, h, window=None):
            asked.append(window)
            return whole
        with mock.patch.multiple(screen, shared=True, _last=(0.0, None, None), _copy=copy, game_rect=lambda: (100, 50, 800, 600)), \
                mock.patch.object(screen.user, "GetForegroundWindow", lambda: 7):
            self.assertTrue((screen.grab(110, 70, 30, 40) == whole[20:60, 10:40]).all())
            self.assertEqual(screen.grab(100, 50, 800, 600).shape, (600, 800, 3))
            self.assertIsNone(screen.grab(0, 0, 30, 30))
        self.assertEqual(asked, [7])


class Crystals(unittest.TestCase):
    def draw(self, text, h, after_one=0.0):
        """The counter in the game's own digits on a dark picture. after_one: how much closer the next one stands to a 1."""
        z, px = reader._glyphs(), crystals.SIZE * h * 8
        k, x = px / float(z["size"]), (h * .06) * 8 - len(text) * px / 5
        strip = Image.new("L", (round(h * .12) * 8, round(px * 1.6)))
        for c in text:
            if c == "/":
                ImageDraw.Draw(strip).line((x + .02 * px, 1.27 * px, x + .27 * px, .32 * px), fill=255, width=round(px / 17))
                x += px / 4
                continue
            big = Image.fromarray(z["digits"][int(c)])
            big = big.resize((round(big.width * k), round(big.height * k)), Image.LANCZOS)
            strip.paste(big, (round(x), 0), big)
            x += z["advances"][int(c)] * k - (after_one * px if c == "1" else 0)
        strip = strip.resize((strip.width // 8, strip.height // 8), Image.BOX)
        page = Image.new("L", (h * 16 // 9, h), 22)
        page.paste(200, (page.width // 2 - round(h * .04), round(crystals.TOP * h)), strip)
        return np.asarray(page, np.float32)

    def test_every_count(self):
        for h in (1080, 1440, 2160):
            for count in range(0, 61, 1 if h == 1440 else 7):
                self.assertEqual(crystals.read(self.draw(f"{count}/60", h)), (count, 60), h)
            self.assertEqual(crystals.read(self.draw("3/6", h)), (3, 6))
        self.assertIsNone(crystals.read(np.full((1440, 2560), 30, np.float32)))
        self.assertIsNone(crystals.read(self.draw("61/60", 1440)))

    def test_a_one_stands_close(self):
        """12/60 must never become 2/60 or 1/60."""
        for tight in (0.08, 0.14):
            for count in range(0, 61):
                got = crystals.read(self.draw(f"{count}/60", 1440, tight))
                self.assertIn(got, ((count, 60), None) if count % 10 == 1 else ((count, 60),), tight)

    def button(self, colour, wide, h=1440, tip=False):
        """The console's large button. wide: half the width of its golden words in units; tip: a tooltip lies over it."""
        s, rgb = h / 1600, np.full((h, h * 16 // 9, 3), 14, np.uint8)
        mid = rgb.shape[1] // 2
        rgb[round(h - 172 * s):round(h - 95 * s), round(mid - 220 * s):round(mid + 220 * s)] = colour
        for x in range(round(-wide * s), round(wide * s), 6):
            rgb[round(h - 145 * s):round(h - 126 * s), mid + x:mid + x + 3] = (235, 180, 120)
        if tip:
            rgb[round(h - 200 * s):, mid - 400:] = 10
        return rgb

    def test_whether_a_run_is_paid(self):
        grey, orange, red = (24, 20, 17), (66, 34, 10), (46, 11, 11)
        for h in (1080, 1440, 2160):
            for colour, wide, want in ((grey, 131, True), (orange, 110, True), (grey, 110, False), (red, 120, False), ((30, 8, 8), 120, False), (grey, 0, None)):
                self.assertIs(crystals.paid(self.button(colour, wide, h)), want, (h, colour, wide))
        self.assertIsNone(crystals.paid(self.button(grey, 131, tip=True)))

    def test_what_counts_is_read_twice(self):
        c = crystals.Console()
        looks = [((9, 60), True), ((9, 60), True), ((9, 60), True), (None, None), ((9, 60), False), ((9, 60), False), ((3, 60), None), ((3, 60), True), ((3, 60), True)]
        self.assertEqual([c.look(*x) for x in looks], [None, (9, 60, True), None, None, None, (9, 60, False), None, (3, 60, None), (3, 60, True)])

    def test_a_button_that_flickers_does_not_hide_the_number(self):
        """The large button glows under the mouse, so that it can be read only now and then."""
        c = crystals.Console()
        self.assertEqual([c.look((31, 60), p) for p in (True, None, True, None)], [None, (31, 60, None), (31, 60, True), None])
        self.assertEqual([c.look(n, None) for n in ((36, 60), (31, 60), (36, 60), (36, 60))], [None, None, None, (36, 60, None)])

    def test_the_number_is_read_without_the_planner(self):
        """The temple planner can be switched off; the crystals count all the same, and nothing is handed to the planner."""
        for planner in (True, False):
            w, news, given = watcher.Watcher(), [], []
            w.want_console, w.want_map = planner, False
            w.crystals.connect(lambda *n: news.append(n))
            w.console.connect(given.append)
            clock = itertools.count(100, .25)

            def rest(_):
                w.running = next(turns) < 24
            turns = itertools.count()
            still = np.zeros((1440, 2560, 3), np.uint8)
            with mock.patch.object(screen, "game_rect", lambda: (0, 0, 2560, 1440)), mock.patch.object(screen, "grab", lambda x, y, w, h: still[y:y + h, x:x + w]), \
                    mock.patch.object(watcher.Watcher, "_title", staticmethod(lambda where, *_: where == "temple")), mock.patch.object(watcher.Watcher, "_read_vault"), \
                    mock.patch.object(crystals, "read", lambda g: (32, 60)), mock.patch.object(crystals, "paid", lambda g: False), \
                    mock.patch.object(watcher.time, "sleep", rest), mock.patch.object(watcher.time, "perf_counter", lambda: next(clock)), mock.patch.object(reader, "find_tab", lambda *_: None):
                w._watch()
            self.assertEqual(news, [(32, 60, False)])
            self.assertEqual(bool(given), planner)


class QuietWatcher(unittest.TestCase):
    """Every look at the screen costs the game some time, a large one most."""

    def looks(self, panel):
        w, asked, maps, turns = watcher.Watcher(), [], [], itertools.count()
        w.campaign.connect(maps.append)

        def rest(_):
            w.running = next(turns) < 12
        still = np.zeros((1440, 2560, 3), np.uint8)
        with mock.patch.object(screen, "game_rect", lambda: (0, 0, 2560, 1440)), mock.patch.object(screen, "grab", lambda x, y, w, h: asked.append((w, h)) or still[y:y + h, x:x + w]), \
                mock.patch.object(watcher.Watcher, "_title", staticmethod(lambda *_: False)), mock.patch.object(watcher.Watcher, "_panel", staticmethod(lambda *_: panel)), \
                mock.patch.object(watcher.MapSight, "look", lambda *_: "read"), mock.patch.object(watcher.mapreader, "find", lambda *_: {"act": 1}), mock.patch.object(watcher.time, "sleep", rest):
            w._watch()
        return asked, maps

    def test_one_look_for_all_in_the_same_moment(self):
        """Both titles of the stash stand at the same place, and that of the temple where the plaque of a panel is."""
        watcher._looks.clear()
        asked = []
        picture = np.random.default_rng(2).integers(0, 255, (1440, 2560, 3), np.uint8)
        with mock.patch.object(screen, "grab", lambda x, y, w, h: asked.append((x, y, w, h)) or picture[y:y + h, x:x + w]), mock.patch.object(reader, "title_score", lambda g, *_: g.mean()), \
                mock.patch.object(crystals, "panel_open", lambda g, s: g.mean()):
            look = lambda: [watcher.Watcher._title(*t, (0, 0, 2560, 1440), .9, .1) for t in (("stash", "Stash"), ("stash", "Guild Stash"), ("temple", "Temple Console"))] + [watcher.Watcher._panel((0, 0, 2560, 1440), .9)]
            look()
            self.assertEqual(len(asked), 2)
            x, y, w, h = reader.title_box("temple", 2560, .9)
            self.assertTrue((watcher.once(x, y, w, h) == picture[y:y + h, x:x + w]).all())
            time.sleep(.12)
            look()                                              # a moment later the screen is another
            self.assertEqual(len(asked), 4)
        watcher._looks.clear()

    def test_the_whole_game_is_looked_at_only_under_a_panel(self):
        self.assertEqual(self.looks(False), ([], []))           # fighting, or sorting the bag
        asked, maps = self.looks(True)
        self.assertIn((2560, 1440), asked)
        self.assertEqual(maps[0], {"act": 1})


class VaalBeacon(unittest.TestCase):
    """The beacons on the game's own map, which tells of a crystal by turning the golden triangle grey."""

    def screen(self, h, marks, seed=1):
        """marks: [(which map, has its crystal, how far from the player to the right and down, in units)]"""
        s, w = h / 1600, h * 16 // 9
        rgb = np.clip(np.random.default_rng(seed).normal(40, 9, (h // 8, w // 8, 3)), 0, 255).astype(np.uint8)
        page = Image.fromarray(rgb).resize((w, h), Image.BICUBIC)
        for where, full, dx, dy in marks:
            x, y = (w - 211 * s, 210 * s) if where == "corner" else (w / 2, 775.6 * s)
            size = round(crystals.ICON * s)
            icon = Image.fromarray(crystals._marks()[0][0 if full else 1]).resize((size, size), Image.BOX)
            page.paste(icon, (round(x + dx * s - size / 2), round(y + dy * s - size / 2)), icon)
        return np.asarray(page)

    def play(self, frames, h=1440, pace=0.45, b=None):
        b, won = b or crystals.Beacons(), 0
        for k, marks in enumerate(frames):
            page = self.screen(h, marks, k)
            won += b.look(lambda x, y, w, t: page[y:y + t, x:x + w], page.shape[1], h, 100 + k * pace)
        return won

    def test_a_crystal_is_counted_once(self):
        for h in (1080, 1440, 2160):
            for where, k in (("corner", 1), ("whole", 1.8)):
                there = [[(where, True, d * k, 10)] for d in (75, 50, 20, 14)]
                self.assertEqual(self.play(there + [[(where, False, d * k, 12)] for d in (14, 5, -30, -60, -30, 10)], h), 1, (h, where))

    def test_what_is_no_crystal(self):
        near, far = [("corner", True, 30, 5)], [("corner", True, 190, 5)]
        self.assertEqual(self.play([near] * 4 + [[]] * 6), 0)                               # passed by
        self.assertEqual(self.play([[("corner", False, 20, 0)]] * 6), 0)                    # back at one that was used
        self.assertEqual(self.play([far] * 4 + [[("corner", False, 20, 0)]] * 4), 0)        # another one, far off
        self.assertEqual(self.play([near] * 3 + [[]] * 24 + [[("corner", False, 20, 0)]] * 4), 0)       # long ago
        self.assertEqual(self.play([[("corner", True, -60, 0)]] * 3 + [[("corner", False, 70, 0)]] * 3, pace=0.2), 0)       # jumped: not the same

    def test_two_beacons_and_both_maps(self):
        one = [[("corner", True, 20, 0)]] * 3 + [[("corner", False, 22, 0)]] * 3
        self.assertEqual(self.play(one + one), 2)
        self.assertEqual(self.play([[("corner", True, 20, 0)]] * 3 + [[("whole", False, 60, 0)]] * 3), 1)       # switched to the large map in between
        both = [("corner", False, -50, 0)]
        self.assertEqual(self.play([both + [("corner", True, 20, 0)]] * 3 + [both + [("corner", False, 20, 0)]] * 3), 1)

    def test_a_slow_pc_and_a_fast_player(self):
        """One look in one and a half seconds: the player is far away again when the grey one is seen first, or it is at
        the edge of the small map, where the game keeps drawing it."""
        for h in (1080, 1440):
            for grey in ([(-95, 40), (-168, 90), (-170, 130)], [(-170, 60), (-170, 100), (-170, 170)]):
                self.assertEqual(self.play([[("corner", True, 60, 10)], [("corner", True, 8, 5)]] + [[("corner", False, *at)] for at in grey], h, 1.5), 1, (h, grey))
        self.assertEqual(self.play([[("corner", True, 8, 5)]] + [[("corner", False, -120, 40)]] * 2, pace=2.3), 1)      # seen golden once only

    def test_the_next_one_shines_already(self):
        """Another golden one on the map does not keep the crystal of this one from being counted."""
        other = ("corner", True, 150, -60)
        self.assertEqual(self.play([[("corner", True, 10, 0), other]] * 3 + [[("corner", False, 10, 0), other]] * 3), 1)

    def test_only_what_the_player_stood_at(self):
        """One that was passed by stays at the edge of the map; a used one that comes near then is no crystal."""
        edge = ("corner", True, 170, 20)
        by = [[("corner", True, 25, 5)], [("corner", True, 60, 5)], [("corner", True, 95, 10)], [("corner", True, 130, 15)], [edge], [edge]]
        self.assertEqual(self.play(by + [[("corner", False, 169, 21)]] * 4), 0)
        self.assertEqual(self.play(by + [[edge, ("corner", False, -160, 0)], [edge, ("corner", False, -120, 0)]] + [[("corner", False, -80, 0)]] * 3), 0)

    def test_a_pale_picture(self):
        """As from a screen with HDR: less colour, less contrast, brighter."""
        def pale(page):
            a = page.astype(np.float32)
            return np.clip(255 * ((a * .55 + a.mean(axis=2, keepdims=True) * .45) / 255) ** .7 * .85, 0, 255).astype(np.uint8)
        whole = self.screen
        with mock.patch.object(VaalBeacon, "screen", lambda _, *a: pale(whole(*a))):
            self.assertEqual(self.play([[("corner", True, 20, 0)]] * 3 + [[("corner", False, 22, 0)]] * 3), 1)

    def test_when_a_crystal_may_come(self):
        b = crystals.Beacons()
        self.assertFalse(b.busy(100))
        self.play([[("corner", True, 150, 0)]] * 2, b=b)
        self.assertFalse(b.busy(101))
        self.play([[("corner", True, 30, 0)]] * 2, b=(b := crystals.Beacons()))
        self.assertTrue(b.busy(101))
        self.assertFalse(b.busy(110))

    def test_a_panel_over_the_screen(self):
        ends = crystals._marks()[1]
        for w, h in ((1280, 720), (1920, 1080), (2560, 1440), (3440, 1440), (3840, 2160)):
            s = h / 1600
            k, (x, y, wide, tall) = s / .9, crystals.panel_box(w, s)
            page = Image.fromarray(np.random.default_rng(3).normal(60, 20, (h // 6, w // 6)).clip(0, 255).astype(np.uint8)).resize((w, h))
            def seen():
                return crystals.panel_open(np.asarray(page, np.float32)[y:y + tall, x:x + wide], s)
            self.assertFalse(seen(), (w, h))
            for e, at in zip(ends, (-185, 110)):
                page.paste(Image.fromarray(e.astype(np.uint8)).resize((round(75 * k), round(56 * k)), Image.BICUBIC), (round(w / 2 + at * k), round(8 * k)))
            self.assertTrue(seen(), (w, h))


class ReliquaryVault(unittest.TestCase):
    TITLE = [("ANCIENT RELIQUARY VAULT", 520, 550, 900, 580), ("UNIQUES VAULT", 520, 610, 700, 630)]
    KNOWN = ["Mageblood", "Mjölner", "Winter's Bite", "Glowswarm", "Agnar"]

    def named(self, *texts):
        return uniques.find(self.TITLE + [(t, 600, 660 + 30 * i, 1000, 680 + 30 * i) for i, t in enumerate(texts)], self.KNOWN, 1440)

    def test_name(self):
        self.assertEqual(self.named("Contains a Reliquary Display which holds Winter's Bite"), "Winter's Bite")
        self.assertEqual(self.named("Contains a Reliquary Display which holds", "MJOLNER"), "Mjölner")
        self.assertEqual(self.named("holds a", "Glow swarm"), "Glowswarm")
        self.assertEqual(self.named("holds a", "Magebl0od"), "Mageblood")
        self.assertEqual(self.named("holds a", "Something Else"), "")

    def test_other_boxes(self):
        self.assertIsNone(uniques.find([("JIQUANI'S VAULT", 520, 550, 900, 580), ("Contains a random high level Rune", 600, 660, 900, 680),
                                        ("ANCIENT RELIQUARY", 50, 460, 270, 480)], self.KNOWN, 1440))

    def test_price_is_for_a_normal_copy(self):
        line = lambda base, value, corrupted=False: {"name": "X", "baseType": base, "primaryValue": value, "listingCount": 5, "corrupted": corrupted}
        page = {"core": {"primary": "divine", "rates": {"exalted": 300}},
                "lines": [line("Belt", 2), line("Runeforged Belt", 90), line("Belt", 50, True)]}
        self.assertEqual(prices.parse_uniques([page]), {"X": (2.0, 2.0, 5)})

    def test_pictures(self):
        names = uniques.names()
        self.assertGreater(len(names), 500)
        self.assertEqual(uniques.picture("Mageblood")[8:12], b"WEBP")


class Updates(unittest.TestCase):
    URL = "https://github.com/a/b/releases/download/v1.2.0/app.zip"

    def release(self, tag="v1.2.0", url=URL, digest="sha256:" + "0" * 64):
        return {"tag_name": tag, "assets": [{"browser_download_url": url, "digest": digest}]}

    def test_only_a_newer_one_from_the_same_place(self):
        self.assertEqual(update.newer(self.release(), "a/b", "1.1.9")["version"], "1.2.0")
        self.assertIsNone(update.newer(self.release(), "a/b", "1.2.0"))
        self.assertIsNone(update.newer(self.release(), "a/b", "1.10.0"))
        self.assertIsNone(update.newer(self.release(), "other/b", "1.0.0"))
        self.assertIsNone(update.newer(self.release(url="https://example.com/app.zip"), "a/b", "1.0.0"))
        self.assertIsNone(update.newer(self.release(digest=None), "a/b", "1.0.0"))

    def test_it_follows_a_new_name_of_the_same_owner(self):
        def answers(html, to="https://api.github.com/repositories/7/releases/latest"):
            there = {**self.release("v9.0.0", "https://github.com/a/new/releases/download/v9.0.0/app.zip"), "html_url": html}
            return [mock.Mock(status_code=301, headers={"Location": to}), mock.Mock(status_code=200, json=lambda: there)]
        with mock.patch.object(update, "repository", lambda: "a/b"), mock.patch.object(update.requests, "get") as get:
            get.side_effect = answers("https://github.com/a/new/releases/tag/v9.0.0")
            self.assertEqual(update.check()["url"], "https://github.com/a/new/releases/download/v9.0.0/app.zip")
            get.side_effect = answers("https://github.com/thief/new/releases/tag/v9.0.0")
            with self.assertRaises(RuntimeError):
                update.check()
            get.reset_mock()
            get.side_effect = answers("https://github.com/a/new/releases/tag/v9.0.0", "https://example.com/repositories/7/releases/latest")
            with self.assertRaises(RuntimeError):
                update.check()
            self.assertEqual(get.call_count, 1)                 # it never goes there

    def test_source_copy_never_asks(self):
        self.assertIsNone(update.repository())
        self.assertIsNone(update.check())

    def test_unpack(self):
        def zipped(names):
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as z:
                for n in names:
                    z.writestr(n, "x")
            return b.getvalue(), hashlib.sha256(b.getvalue()).hexdigest()

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "runtime").mkdir()
            (root / "runtime" / "requirements.txt").write_text("x")
            data, sha = zipped(["requirements.txt", "overlay.py"])
            with self.assertRaises(RuntimeError):
                update.unpack(data, "0" * 64, root)
            for bad in ("../evil.py", "C:/evil.py", "/evil.py"):
                with self.assertRaises(RuntimeError):
                    update.unpack(*zipped(["requirements.txt", bad]), root)
            self.assertFalse((root / "app.new").exists())
            self.assertTrue(update.unpack(data, sha, root))
            self.assertTrue((root / "app.new" / "overlay.py").is_file())
            (root / "runtime" / "requirements.txt").write_text("other libraries")
            self.assertFalse(update.unpack(data, sha, root))


if __name__ == "__main__":
    unittest.main()
