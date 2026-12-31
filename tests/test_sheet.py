"""The cheat sheet and the app around it. Run:  python -m unittest discover tests

No window is shown and nothing outside is asked: Qt draws into memory, with a clipboard of its own.
"""
import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
import history
import prices
import reader
import sheet
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

FACTS = sheet.Sheet()


def book():
    b = prices.Book("Test", 0.0, {"Divine Orb": 1.0, "Chaos Orb": .01, "Morior Invictus": 4.0, "Ab Aeterno": .1, "Omen of Light": 13.0, "Omen of Whittling": 3.7},
                    {"divine": 1.0, "exalted": 60.0, "chaos": 100.0})
    b.trend = {"Divine Orb": 0.2, "Chaos Orb": -12.4}
    return b


class Facts(unittest.TestCase):
    def test_every_part_is_there(self):
        f = FACTS.facts
        self.assertRegex(f["patch"], r"^\d+\.\d+\.\d+")
        for part, least in (("words", 800), ("items", 550), ("waystone", 20), ("tablets", 80), ("chaos", 35), ("sekhemas", 80), ("content", 100), ("atlas", 350),
                            ("instil", 900), ("keystones", 30), ("shapes", 300), ("troops", 60), ("areas", 400), ("gems", 900)):
            self.assertGreater(len(f[part]), least, part)
        for text in json.dumps([f["words"], f["items"], f["atlas"], f["instil"], f["waystone"]], ensure_ascii=False).split('"'):
            self.assertNotRegex(text, r"DNT|\{\d|<<|\[\w+\|", text[:80])     # nothing unfinished, no markup

    def test_known_numbers(self):
        f = FACTS.facts
        self.assertEqual([s[1] for s in f["penalty"]], [0, -10, -20, -30, -40, -50, -60])
        self.assertEqual(dict(f["tiers"])["Perfect Chaos Orb"], 50)
        self.assertIn("lowest level modifier", f["items"]["Omen of Whittling"][1])
        best = next(lad[0] for lad in sheet.ladders(f, f["affixes"]["bases"]["Sapphire Ring"][0]) if lad[0][4][0][0] == "+#% to Fire Resistance")
        self.assertEqual((best[2], best[4][0][1]), (82, [[41, 45]]))

    def test_every_waystone_modifier_can_be_searched(self):
        for mod, _, _, _, _, texts in FACTS.facts["waystone"]:
            marks = {m: "fine" for m, *_ in FACTS.facts["waystone"]} | {mod: "deadly"}
            asked = sheet.stash_search(sheet.Sheet(marks))[2:-1]
            hits = [m for m, *_, t in FACTS.facts["waystone"] if any(asked in x.lower() for x in t)]
            self.assertEqual(hits, [mod], asked)


class Guide(unittest.TestCase):
    def test_links_and_items_exist(self):
        known = set(FACTS.facts["items"]) | set(FACTS.facts["gems"])
        for p in FACTS.pages.values():
            self.assertTrue(p.rows or p.id == "worth", p.id)
            self.assertIn(p.group, (*sheet.TABS, "-"), p.id)
            for r in p.rows:
                if r.go:
                    page, _, part = r.go.partition("/")
                    self.assertTrue(page.startswith("pool:") or page in FACTS.pages, r.title)
                    self.assertTrue(not part or part in [x.title for x in FACTS.pages[page].parts], r.go)
                for name in sheet.ITEM.findall(r.title + r.text):
                    self.assertEqual(name, name.strip())
        for name in ("Origin Core", "Breachlord Sac", "Call of the Shadows", "Sevira's First Signet", "Omen of Abyssal Echoes", "Preserved Vertebrae"):
            self.assertIn(name, known)

    def test_few_topics_on_each_tab(self):
        self.assertEqual({t: [p.id for p in FACTS.topics(t)] for t in sheet.TABS[1:]}, {
            "Endgame": ["atlas", "waystones", "tablets", "bosses"], "Trials": ["sekhemas", "chaos"], "Character": ["defence", "gems", "campaign"],
            "Mechanics": ["breach", "delirium", "ritual", "expedition", "abyss", "temple", "league", "others"], "Craft": ["pools", "essences", "omens", "instil", "runes", "reforge"]})

    def test_bosses_with_their_keys(self):
        codes, items = FACTS.facts["areas"], FACTS.facts["items"]
        self.assertEqual(len(FACTS.bosses), 14)
        for b in FACTS.bosses:
            self.assertTrue(b.drops, b.title)
            for _, item in (x for way in b.need for x in way):
                self.assertIn(item, items, b.title)
            for areas in [b.areas] + [r.areas for r in b.rows]:
                self.assertTrue(not areas or any(re.search(areas, c) for c in codes), (b.title, areas))
        boss = {b.title: b for b in FACTS.bosses}
        for name, held, want in (("The Bodach", {"Call of the Shadows": 11}, (2, 5, 5)), ("The Bodach", {"Call of the Shadows": 3}, (0, 3, 5)), ("The Bodach", {}, (0, 0, 1)),
                                 ("The Arbiter of Divinity", {"Origin Spark": 1, "Origin Cradle": 2}, (1, 2, 2)), ("The Arbiter of Divinity", {"Origin Core": 1, "Origin Spark": 1}, (1, 1, 1))):
            self.assertEqual(sheet.tries(boss[name].need, held), want, (name, held))

    def test_the_closed_row_is_short(self):
        items = FACTS.facts["items"]
        for name, says in (("Omen of Greater Exaltation", "Next Exalted Orb: adds two random modifiers"), ("Omen of Chance", "Next Orb of Chance: does not destroy the Item"),
                           ("Omen of Amelioration", "Prevent 75% of Experience loss when you die"), ("Flesh Catalyst", "Life modifiers on a ring or amulet")):
            self.assertEqual(sheet.brief(items[name][1]), says)
        for name, (_, text) in items.items():
            self.assertNotRegex(sheet.brief(text), r"While this item is active|[{}\n]", name)
            self.assertTrue(sheet.brief(text) or not text, name)

    def test_supplies_name_real_areas(self):
        areas = {a[0].lower().removeprefix("the ") for a in FACTS.facts["areas"].values()}
        self.assertEqual([r.title for r in FACTS.pages["supplies"].rows if not r.head and r.title.lower().removeprefix("the ") not in areas], [])

    def test_the_right_page_opens(self):
        for code, page in (("Sanctum_2_Foyer_1", "sekhemas"), ("MapUberBoss_Ritual", "ritual"), ("Conquerors_Castle_Ezomyte", "league"), ("Map_HildaCampsite", "atlas/Masters"),
                           ("IncursionHubEndgame", "temple"), ("Abyss_Depths1", "abyss"), ("ExpeditionLogBook_Reef", "expedition"), ("G3_10", "chaos"), ("MapRazedFields", ""),
                           ("HideoutDivine", ""), ("HideoutChaos", ""), ("G1_11", ""), ("Unheard_Of", ""), (None, "")):
            self.assertEqual(FACTS.page_for(code), page, code)
        self.assertEqual(FACTS.page_for("HideoutDivine", "Ritual"), "ritual")
        self.assertEqual(FACTS.page_for("HideoutDivine", "temple"), "temple")

    def now(self, code, level=79, **more):
        """(the page, all its words, [what it is made of])"""
        here = FACTS.now(code, level, **more)
        blocks, rows = here.blocks + here.below, []
        for b in blocks:
            rows += b.rows if hasattr(b, "rows") and not isinstance(b, sheet.Boss) else [b.boss] if isinstance(b, sheet.Card) else [b]
        return here, " ".join(f"{r.title} {r.text} {r.tag} {r.value}" for r in rows), [type(b).__name__ for b in blocks]

    def test_now_in_a_map(self):
        here, told, made = self.now("MapRazedFields")
        self.assertEqual((here.title, here.about), ("Razed Fields", "level 79 · Tier 15 · resistances -60%"))
        for part in ("Elvara", "Waystone dangers", "Worth picking up", "maximum Player Resistances", "Breach", "Expedition"):
            self.assertIn(part, told)
        marked = [r for b in here.blocks if isinstance(b, sheet.Chips) for r in b.rows]
        self.assertEqual({r.mark for r in marked}, {m for m, *_ in FACTS.facts["waystone"] if FACTS.mark(m) == "deadly"})

    def test_now_in_the_campaign(self):
        here, told, _ = self.now("G1_11", 10, me=mock.Mock(level=12), bonuses=[("open", "The Crowbell", "2 passive points")])
        self.assertEqual((here.title, here.about), ("Hunting Grounds", "level 10 · you are 12"))
        for part in ("The Crowbell 2 passive points take it", "Exalted Orb"):
            self.assertIn(part, told)

    def test_now_before_a_boss(self):
        for code, name in (("MapUberBoss_Monolith", "The Arbiter of Ash"), ("BreachDomain_01", "Xesht, We That Are One"), ("MapUberBoss_Delirium", "The Raven Trickster"), ("MapUberBoss_Ritual", "The Bodach"),
                           ("MapUberBoss_FallenStar", "The Aberration"), ("Abyss_Pinnacle", "Vessel of Kulemak"), ("MapUberBoss_Divinity", "The Arbiter of Divinity"), ("Conquerors_Castle_Vampire_Arena", "Sevira, Sovereign of Silas")):
            here, _, made = self.now(code)
            self.assertEqual(made, ["Card"], code)              # only that boss
            self.assertEqual(here.blocks[0].boss.title, name)
        _, told, _ = self.now("MapUberBoss_IronCitadel")        # its boss has the key for another
        self.assertIn("A key drops here", told)
        self.assertIn("The Arbiter of Ash", told)

    def test_now_in_a_trial_and_a_league_area(self):
        for code, page in (("Sanctum_2", "sekhemas"), ("G3_10", "chaos"), ("ExpeditionLogBook_Reef", "expedition"), ("IncursionTemple", "temple"), ("Conquerors_Caravan_Endgame", "league")):
            here, *_ = self.now(code)
            self.assertEqual(here.page.id, page)
        self.assertEqual([p.title for p in FACTS.pages["sekhemas"].parts], ["Honour", "Afflictions", "Boons", "Pledges", "Rooms"])
        worst = [r.tag for r in FACTS.pages["chaos"].parts[0].blocks[1].rows]
        self.assertEqual(worst, sorted(worst, key=lambda t: -sheet.MARKS.index(t)))

    def test_now_at_home(self):
        missing = [sheet.Row(f"Bonus {k}", "Act 1", value="2 passive points") for k in range(9)]
        here, told, made = self.now("HideoutDivine", 65, held={"Breachlord Sac": 2, "Call of the Shadows": 1}, missing=missing)
        self.assertNotIn("level", here.about)
        self.assertEqual([b.title for b in here.blocks if isinstance(b, sheet.Boss)], ["Xesht, We That Are One", "The Bodach"])
        for part in ("Your boss keys", "Waystones without deadly modifiers", "Still missing in the campaign", "Bonus 8"):
            self.assertIn(part, told)
        for code in ("HideoutDivine", "G_Endgame_Town", "G1_town", None, "Unheard_Of"):
            self.assertIn("Find in your stash", self.now(code)[1], code)

    def test_now_beside_a_stash_tab(self):
        for lay in reader.LAYOUTS:
            items = [s["name"] for s in lay["slots"] if s.get("name")]
            here, told, made = self.now("HideoutDivine", 65, panel=lay["tab"], items=items, held={"Breachlord Sac": 1})
            self.assertIn(lay["tab"], here.title)
            self.assertIn(next(n for n in items if n in FACTS.facts["items"]), told)
            self.assertEqual("Boss" in made, lay["tab"] == "Fragments")
        self.assertIn("Copy", "Copy" if any(r.copy for r in FACTS.now("HideoutDivine", panel="Waystones").blocks if isinstance(r, sheet.Row)) else "")
        self.assertEqual(FACTS.now("HideoutDivine", panel="temple").page.id, "temple")
        self.assertEqual(FACTS.now("HideoutDivine", panel="Idols").blocks[0].title, "Runes and sockets: Soul Cores and more")

    def test_marks_are_kept(self):
        kept = {}
        s = sheet.Sheet(kept)
        self.assertEqual(s.mark("MapMonsterCritIncrease"), "deadly")
        self.assertEqual(s.next_mark("MapMonsterCritIncrease"), "good")
        self.assertEqual(kept, {"MapMonsterCritIncrease": "good"})
        self.assertNotIn("critical", sheet.stash_search(s))

    def test_marks_change_the_search_texts(self):
        s = sheet.Sheet({})
        text = lambda k: s.pages["waystones"].rows[1 + k].copy
        self.assertIn("penetrates", text(0))
        self.assertNotIn("extra fire", text(0))
        self.assertIn("extra fire", text(1))
        s.next_mark("MapMonstersElementalPenetration")
        self.assertNotIn("penetrates", text(0))
        self.assertIs(s.texts[0], s.search("waystones without deadly modifiers")[0])
        for mod, *_ in s.facts["waystone"]:
            s.marks[mod] = "fine"
        s._write_texts()
        self.assertEqual(text(0), "")                           # nothing to copy, but the row stays and says why
        self.assertIn("No modifier", s.texts[0].text)


class Search(unittest.TestCase):
    def test_finds_the_thing_itself_first(self):
        for words, first in (("divine orb", "Divine Orb"), ("whittling", "Omen of Whittling"), ("culling strike", "Culling Strike"), ("breachlord sac", "Breachlord Sac")):
            self.assertEqual(FACTS.search(words)[0].title, first)

    def test_all_words_in_any_order(self):
        found = FACTS.search("fire resistance maximum")
        self.assertTrue(found)
        for r in found:
            for w in ("fire", "resistance", "maximum"):
                self.assertIn(w, r.low[1])
        self.assertEqual(FACTS.search("qqzzxx"), [])
        self.assertEqual(FACTS.search("  "), [])

    def test_a_boss_brings_its_key_and_drops(self):
        for words in ("aberration", "triskelion makoru", "twisted empyrean", "easiest pinnacle"):
            self.assertIn("The Aberration", [r.title for r in FACTS.search(words)], words)

    def test_the_groups(self):
        got = dict(FACTS.groups("breach"))
        self.assertLessEqual(set(got), set(sheet.GROUPS))
        self.assertIn("Xesht, We That Are One", [r.title for r in got["Bosses"]])
        self.assertEqual(got["Mechanics"][0].title, "Breach")
        self.assertEqual(FACTS.groups("omen of whittling")[0][0], "Items")
        self.assertEqual([r.title for r in dict(FACTS.groups("divine orb"))["Items"]].count("Divine Orb"), 1)
        for p in FACTS.pages.values():                          # a topic is found by its name
            if p.group != "-":
                self.assertIn(p.id, [r.go for r in FACTS.search(p.title, limit=400)], p.title)

    def test_nothing_got_lost(self):
        """What was written by hand for the sheet before this one is still found, with all its words."""
        for line in (HERE / "sheet_entries.txt").read_text(encoding="utf-8").splitlines():
            self.assertTrue(FACTS.search(line), line)

    def test_every_fact_is_found(self):
        f, titles = FACTS.facts, {r.title for r in FACTS.index}
        for part, names in (("words", [w[0] for w in f["words"]]), ("items", f["items"]), ("gems", [n for n, (k, _) in f["gems"].items() if k in ("Skill", "Support")]), ("keystones", [k[0] for k in f["keystones"]]),
                            ("instil", [i[0] for i in f["instil"]]), ("atlas", [a[1] for a in f["atlas"]]), ("content", [c[0] for c in f["content"]]), ("chaos", [c[0] for c in f["chaos"]]),
                            ("sekhemas", [s[0] for s in f["sekhemas"]]), ("rooms", [r[0] for r in f["rooms"]]), ("troops", [t[0] for t in f["troops"]]), ("waystone", [w[3].replace("\n", ", ") for w in f["waystone"]]),
                            ("tablets", [t[3].replace("\n", ", ") for t in f["tablets"]]), ("runes", [r for r in f["runes"] if f"{r} Rune" in dict(f["words"])])):
            self.assertEqual([n for n in names if n not in titles], [], part)
        shapes = [r for r in FACTS.index if r.under == "Runeshapes"]
        self.assertEqual(len(shapes), len(f["shapes"]))

    def test_uniques_join_in(self):
        extra = [sheet.Row("Mageblood", "Utility Belt. Legacy of Ruby", item="Mageblood", kind="Items")]
        self.assertEqual(FACTS.search("mageblood", extra)[0].item, "Mageblood")


class WhereThePlayerIs(unittest.TestCase):
    def test_the_running_game_knows_its_log(self):
        """The game can be installed anywhere; the program that runs says where. Without it the usual places are searched."""
        with tempfile.TemporaryDirectory() as d:
            for name in ("other", "mine"):
                Path(d, name, "logs").mkdir(parents=True)
                Path(d, name, "logs", "Client.txt").write_bytes(b'1 [DEBUG Client 1] Generating level 65 area "Hideout' + name.encode() + b'" with seed 1\n')
            home = [Path(d, "mine")]
            with mock.patch.object(history.screen, "game_folder", lambda: home[0]):
                self.assertEqual(history.log_file(), Path(d, "mine/logs/Client.txt"))
                p = history.Place()
                self.assertTrue(p.read())
                self.assertEqual(p.code, "Hideoutmine")
                home[0] = Path(d, "other")              # the player's second copy of the game
                self.assertTrue(p.read())
                self.assertEqual(p.code, "Hideoutother")
                home[0] = None                          # closed: the last log stays
                self.assertFalse(p.read())
                self.assertEqual(p.path, Path(d, "other/logs/Client.txt"))
                home[0] = Path(d, "nothing here")
                self.assertNotEqual(history.log_file(), home[0] / "logs/Client.txt")

    def test_when_a_character_was_picked(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d, "LatestClient.txt")
            log.write_bytes(b'2026/12/31 01:44:34 2253 2d9 [DEBUG Client 1] Async connecting to x.login.example:1\n2026/12/31 01:44:50 2254 2d9 [DEBUG Client 1] Generating level 65 area "HideoutDivine" with seed 1\n')
            p = history.Place(log)
            p.read()
            first = p.login
            self.assertEqual(time.localtime(first)[:6], (2026, 12, 31, 1, 44, 34))
            with open(log, "ab") as f:
                f.write(b'2026/12/31 02:00:00 2253 2d9 [INFO Client 1] #somebody: Async connecting to nothing\n')     # chat
            p.read()
            self.assertEqual(p.login, first)
            with open(log, "ab") as f:
                f.write(b'2026/12/31 03:00:00 2253 2d9 [DEBUG Client 1] Async connecting to x.login.example:1\n')
            p.read()
            self.assertGreater(p.login, first)

    def test_the_small_map(self):
        with tempfile.TemporaryDirectory() as d:
            ini = Path(d, "My Games/Path of Exile 2/poe2_production_Config.ini")
            ini.parent.mkdir(parents=True)
            with mock.patch.object(history.winreg, "QueryValueEx", lambda *_: (d, 2)):
                self.assertIsNone(history.small_map())
                for text, want in (("[UI]\nshow_corner_map=true\n", True), ("[UI]\nshow_corner_map=false\nx=1\n", False), ("[UI]\n", None)):
                    ini.write_text(text)
                    self.assertIs(history.small_map(), want)

    def test_follows_the_log(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d, "LatestClient.txt")
            log.write_bytes(b'x [HTTP2] User agent: PoE poe2_production/tags/1.0.1 Windows x64\n1 [DEBUG Client 1] Generating level 10 area "G1_11" with seed 1\n')
            p = history.Place(log)
            self.assertTrue(p.read())
            self.assertEqual((p.code, p.level, p.version), ("G1_11", 10, "1.0.1"))
            self.assertFalse(p.read())
            with open(log, "ab") as f:
                f.write(b'2 [DEBUG Client 1] Generating level 79 area "MapRazedFields" with se')
            self.assertFalse(p.read())          # the line is not finished yet
            with open(log, "ab") as f:
                f.write(b"ed 2\n")
            self.assertTrue(p.read())
            self.assertEqual((p.code, p.level), ("MapRazedFields", 79))
            log.write_bytes(b'3 [DEBUG Client 1] Generating level 65 area "HideoutDivine" with seed 1\n')
            self.assertTrue(p.read())
            self.assertEqual(p.code, "HideoutDivine")


class Shortcuts(unittest.TestCase):
    def test_no_shortcut_without_the_sheet(self):
        import overlay
        with mock.patch.object(overlay.screen, "user") as user:
            k = overlay.HotKeys()
            k.claim(True)
            keys = {chr(c.args[3]) for c in user.RegisterHotKey.call_args_list}
            self.assertFalse(keys & {"G", "F"})
            self.assertTrue({"A", "P", "S"} <= keys)
            user.RegisterHotKey.reset_mock()
            k.with_sheet(True)
            self.assertTrue({"G", "F"} <= {chr(c.args[3]) for c in user.RegisterHotKey.call_args_list})


class TheApp(unittest.TestCase):
    """The whole app, without the game, the screen, the shortcuts or the internet."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        import overlay
        cls.overlay = overlay
        cls.log = Path(cls.dir.name, "LatestClient.txt")
        cls.log.write_bytes(b'PoE poe2_production/tags/1.0.1 W\n1 [DEBUG Client 1] Generating level 10 area "G1_11" with seed 1\n')
        cls.patches = [mock.patch.object(overlay, "STORE", Path(cls.dir.name)), mock.patch.object(overlay.Watcher, "start"), mock.patch.object(overlay.Watcher, "stop"),
                       mock.patch.object(overlay.screen, "peek", lambda *a: None), mock.patch.object(overlay.HotKeys, "claim"), mock.patch.object(overlay.App, "refresh_prices"), mock.patch.object(overlay.App, "look_for_update"),
                       mock.patch.object(overlay.App, "refresh_uniques"), mock.patch.object(overlay.App, "_read_log"), mock.patch.object(history, "log_file", lambda: None),
                       mock.patch.object(overlay.screen, "cursor", lambda: (100, 100))]
        for p in cls.patches:
            p.start()
        cls.qt = overlay.QApplication.instance() or overlay.QApplication([])
        cls.app = overlay.App(cls.qt)
        cls.app.cfg["league"] = "Test"
        cls.app.book = book()
        cls.app.place = history.Place(cls.log)

    @classmethod
    def tearDownClass(cls):
        cls.app.steps.stop()
        cls.qt.clipboard().dataChanged.disconnect(cls.app.on_clipboard)        # the next test class has an app of its own
        for p in cls.patches:
            p.stop()

    def setUp(self):
        self.app.on_game((0, 0, 1920, 1080))

    def tearDown(self):
        if self.app.sheet_window:
            self.app.sheet_window.close()

    def walk(self, code, level=79):
        with open(self.log, "ab") as f:
            f.write(f'9 [DEBUG Client 1] Generating level {level} area "{code}" with seed 1\n'.encode())
        self.app.follow_player()

    def told(self, w):
        """The names of what stands on the sheet."""
        return [r.title for b in w.blocks for r in (b.rows if type(b).__name__ in ("Pics", "Chips", "Topics") else [b.boss] if type(b).__name__ == "Card" else [b])]

    def click(self, w, part):
        """A click on what can be clicked, found by its action."""
        action = next((z[1] for z in w.zones if z[1].startswith(part)), None)
        self.assertIsNotNone(action, part)
        w._do(action)

    def open_row(self, w, title):
        r = next(r for b in w.blocks for r in (b.rows if type(b).__name__ in ("Pics", "Chips") else [b]) if r.title == title)
        w._do("open:" + w._key(r))
        return r

    def test_larger_letters_for_a_stream(self):
        """At once, in every open window, and always whole on the screen. The core beside the minimap stays small."""
        app = self.app
        self.addCleanup(lambda: (app.cfg.update(crystals=None, large=False), setattr(self.overlay.look, "large", False), app.price_window.close(), app.draw_crystals()))
        app.cfg["crystals"] = [14, 60]
        for w, h in ((1280, 720), (1920, 1080), (2560, 1440)):
            app.on_game((0, 0, w, h))
            app.open_sheet()
            app.open_prices().show_list()
            app.draw_crystals()
            windows, core = (app.sheet_window, app.price_window), app.crystal_view.width()
            before = [x.width() for x in windows]
            app.toggle_large()
            app.draw_crystals()
            self.assertEqual(app.crystal_view.width(), core)
            self.assertLess(core, h / 16)
            for x, wide in zip(windows, before):
                self.assertGreaterEqual(x.width(), wide * (1.2 if h > 720 else 1), (h, type(x).__name__))      # windows have no more room at 720
                self.assertTrue(x.isVisible() and x.x() >= 0 and x.y() >= 0 and x.x() + x.width() <= w and x.y() + x.height() <= h, (h, type(x).__name__, x.geometry()))
                self.assertFalse(x.grab().isNull())
            self.assertGreaterEqual(self.overlay.sheet_view.scale(h) * 15 * 720 / h, 10)       # usual letters, in a stream of 720p
            app.toggle_large()
            self.assertEqual([x.width() for x in windows], before)
            app.sheet_window.close()
            app.price_window.close()

    def pull(self, w, dx, dy, twice=False):
        """The lower right corner is dragged so far, or clicked twice."""
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        at = QPointF(w.width() - 6, w.height() - 6)
        glob = QPointF(w.pos()) + at

        def say(kind, d, call, left=Qt.MouseButton.LeftButton):
            call(QMouseEvent(kind, at + d, glob + d, Qt.MouseButton.LeftButton, left, Qt.KeyboardModifier.NoModifier))
        if twice:
            return say(QEvent.Type.MouseButtonDblClick, QPointF(), w.mouseDoubleClickEvent)
        say(QEvent.Type.MouseButtonPress, QPointF(), w.mousePressEvent)
        for k in (.3, .7, 1):
            say(QEvent.Type.MouseMove, QPointF(dx * k, dy * k), w.mouseMoveEvent)
        say(QEvent.Type.MouseButtonRelease, QPointF(dx, dy), w.mouseReleaseEvent, Qt.MouseButton.NoButton)

    def test_a_corner_changes_the_size(self):
        """Each window for itself, remembered, never beyond the screen; two clicks bring the usual size back."""
        app = self.app
        self.addCleanup(lambda: (app.cfg.update(sizes={}), app.price_window.close(), app.sheet_window.close()))
        app.on_game((0, 0, 2560, 1440))
        app.open_sheet()
        app.open_prices().show_list()
        sheet, price = app.sheet_window, app.price_window
        sheet.move(100, 100)
        place, wide, high, other = sheet.pos(), sheet.width(), sheet.height(), price.width()
        self.pull(sheet, -round(wide * .25), -round(high * .25))
        self.assertAlmostEqual(sheet.width(), wide * .75, delta=6)
        self.assertEqual((sheet.pos(), price.width()), (place, other))
        self.assertAlmostEqual(app.cfg["sizes"]["sheet"], .75, delta=.02)
        self.assertFalse(sheet.grab().isNull())
        small = sheet.width()
        sheet.close()
        app.open_sheet()
        self.assertEqual(sheet.width(), small)                  # as the player left it
        self.assertEqual(json.loads(Path(self.dir.name, "settings.json").read_text(encoding="utf-8"))["sizes"], app.cfg["sizes"])
        sheet.move(100, 100)
        self.pull(sheet, 5000, 5000)                            # as large as there is room for
        self.assertTrue(small < sheet.width() and sheet.x() + sheet.width() <= 2560 and sheet.y() + sheet.height() <= 1440)
        self.pull(sheet, -5000, -5000)
        self.assertGreater(sheet.width(), 200)
        self.pull(sheet, 0, 0, twice=True)
        self.assertEqual((sheet.width(), app.cfg["sizes"]), (wide, {}))
        app.set_sizes(.8)                                       # from the menu: all at once
        self.assertAlmostEqual(sheet.width(), wide * .8, delta=3)
        self.assertAlmostEqual(price.width(), other * .8, delta=3)

    def test_control_and_wheel_change_the_size(self):
        from PySide6.QtCore import Qt
        app = self.app
        self.addCleanup(lambda: (app.cfg.update(sizes={}), app.sheet_window.close()))
        app.open_sheet()
        w = app.sheet_window
        wide, top = w.width(), w.goal
        turn = lambda y, keys: w.wheelEvent(mock.Mock(modifiers=lambda: keys, angleDelta=lambda: mock.Mock(y=lambda: y)))
        turn(-120, Qt.KeyboardModifier.ControlModifier)
        self.assertLess(w.width(), wide)
        self.assertEqual(w.goal, top)                           # it does not scroll meanwhile
        turn(120, Qt.KeyboardModifier.ControlModifier)
        self.assertAlmostEqual(w.width(), wide, delta=2)

    def test_opens_where_the_player_is(self):
        self.app.toggle_sheet()
        w = self.app.sheet_window
        self.assertTrue(w.isVisible())
        self.assertEqual((w.tab, w.page, w.title), ("Now", None, "Hunting Grounds"))
        self.assertIn("1.0.1", w.foot)
        self.app.toggle_sheet()
        self.assertFalse(w.isVisible())
        self.walk("Sanctum_1_Foyer_1", 75)
        self.app.toggle_sheet()
        self.assertEqual(w.title, "Trial of the Sekhemas")
        self.assertIn("Honour Resistance", self.told(w))
        self.click(w, "part:1")                                 # one click on Now, no page to go to
        self.assertIn("Major afflictions", self.told(w))
        self.assertIsNone(w.page)
        self.walk("G1_11", 10)

    def test_now_follows_the_player(self):
        w = self.app.open_sheet()
        self.walk("MapUberBoss_Monolith")
        self.assertEqual((w.title, w.strip, self.told(w)), ("The Burning Monolith", "", ["The Arbiter of Ash"]))
        self.walk("G1_11", 10)
        self.assertEqual(w.title, "Hunting Grounds")

    def test_nothing_pulls_a_page_away(self):
        w = self.app.open_sheet()
        w.show_page("instil")
        w._scroll(900)
        before = w.title, w.top, self.told(w), w.geometry()
        self.walk("MapRazedFields")
        self.assertEqual((w.title, w.top, self.told(w), w.geometry()), before)
        self.assertEqual(w.strip, "Razed Fields")
        self.click(w, "now")                                    # "You are in Razed Fields now: show"
        self.assertEqual((w.title, w.strip), ("Razed Fields", ""))
        w.field.setText("breach")
        self.walk("G1_11", 10)
        self.assertEqual((w.title, w.field.text(), w.strip), ("Search", "breach", "Hunting Grounds"))
        self.app.draw_sheet()                                   # new prices
        self.assertEqual((w.title, w.strip), ("Search", "Hunting Grounds"))

    def stash(self, tab):
        """What the watcher reports, as far as the sheet looks at it."""
        self.app.state = tab and {"tab": tab}
        self.app.sheet_here()

    def test_the_stash_tab_that_is_open(self):
        self.addCleanup(lambda: setattr(self.app, "state", None))
        w = self.app.open_sheet()
        self.stash("Essences")
        self.assertEqual(w.title, "Stash: Essences")
        self.assertEqual(len([t for t in self.told(w) if "Essence" in t]), 85)      # with the way to the topic
        self.stash(None)                                        # closing the stash takes nothing away
        self.assertEqual(w.title, "Stash: Essences")
        w.show_tab("Now")                                       # asked anew it is about the place
        self.assertEqual(w.title, "Hunting Grounds")
        w.show_page("bosses")
        self.stash("Ritual")
        self.assertEqual((w.title, w.strip), ("Bosses", ""))
        w.close()
        self.assertEqual(self.app.open_sheet().title, "Stash: Ritual")
        self.assertIn("Omen of Whittling", self.told(w))

    def test_closes_only_when_asked(self):
        w = self.app.open_sheet()
        self.walk("MapRazedFields")
        self.app.on_stash_open(True)
        self.app.on_stash_open(False)
        self.app.draw_sheet()
        w._do("tab:Craft")
        self.assertTrue(w.isVisible())
        w._do("close")
        self.assertFalse(w.isVisible())
        self.app.open_sheet()
        w._escape()
        self.assertFalse(w.isVisible())
        self.walk("G1_11", 10)

    def test_size_and_place_stay(self):
        w = self.app.open_sheet()
        g = w.geometry()
        self.assertEqual((g.x(), g.y()), (round(24 * w.s), round(140 * w.s)))       # the left edge
        for do in (lambda: w.show_page("defence"), lambda: w.show_page("words"), lambda: w._do("open:" + next(iter(w.known))), lambda: w.field.setText("fire"), lambda: w.field.setText("qqzzxx"), w.go_back):
            do()
            self.assertEqual(w.geometry(), g)
        self.app.on_stash_open(True)                            # it would lie on the stash: it moves beside, and stays there
        panel = reader.panel_size(1080)[0]
        self.assertTrue(panel < w.x() and w.geometry().right() < 1920 - panel, w.geometry())
        there = w.geometry()
        self.app.on_stash_open(False)
        self.assertEqual(w.geometry(), there)
        self.addCleanup(lambda: self.app.cfg.update(sheet_at=None))
        w.move(700, 300)
        w.moved.emit(w.geometry())
        self.assertEqual(self.app.cfg["sheet_at"], [700 / 1920, 300 / 1080])
        w.close()
        self.app.on_stash_open(True)
        self.app.open_sheet()
        self.assertEqual((w.x(), w.y()), (700, 300))
        self.app.on_stash_open(False)
        self.app.cfg["sheet_at"] = [.3, .2, .4, .5]             # from the sheet before: no place for this one
        w.close()
        self.app.open_sheet()
        self.assertEqual((w.x(), w.y()), (g.x(), g.y()))

    def test_every_page_can_be_shown(self):
        w = self.app.open_sheet()
        for page in FACTS.pages.values():
            for part in page.parts:
                w.show_page(f"{page.id}/{part.title}")
                self.assertTrue(len(w.laid) > 1, page.id)
                self.assertFalse(w.grab().isNull())
        for r in FACTS.pages["pools"].rows[1:]:
            if r.go:
                w._do("go:" + r.go)
                self.assertTrue(len(w.laid) > 2, r.title)

    def test_two_clicks_to_every_topic(self):
        w = self.app.open_sheet()
        for tab in sheet.TABS[1:]:
            for page in FACTS.topics(tab):
                self.click(w, "tab:Now")
                self.click(w, "tab:" + tab)
                self.click(w, "go:" + page.id)
                self.assertEqual(w.page.id, page.id)
            self.click(w, "tab:Now")
            self.click(w, "tab:" + tab)
            self.assertEqual(w.page.id, page.id)                # the last topic of the tab is back

    def test_prices_are_live(self):
        w = self.app.open_sheet()
        w.show_page("omens")
        self.assertEqual(self.told(w)[1:3], ["Omen of Light", "Omen of Whittling"])
        self.app.set_unit("chaos")
        self.assertEqual(self.app.cost("Omen of Light"), "1.3k c")
        self.app.set_unit("divine")
        w.show_page("worth")
        self.assertEqual(self.told(w)[1:3], ["Omen of Light", "Morior Invictus"])

    def test_things_open_where_they_stand(self):
        w = self.app.open_sheet()
        w.show_page("omens")
        at = {id(what[0]): y for y, _, _, what in w.laid if what}
        r = self.open_row(w, "Omen of Whittling")
        now = {id(what[0]): y for y, _, _, what in w.laid if what}
        self.assertEqual(now[id(r)], at[id(r)])                 # neither it nor what is above moves
        self.assertEqual(w.title, "Omens")
        w._do("copy:name:Omen of Whittling")
        self.assertEqual((self.qt.clipboard().text(), w.done), ("Omen of Whittling", "name:Omen of Whittling"))
        self.app.cfg["league"], held = "Test", {"Omen of Whittling": 3}
        with mock.patch.object(self.app, "in_stash", lambda: held):
            w.stock = self.app.in_stash
            w.fill(True)
            self.assertEqual(w.held, held)
            self.assertIn(w._key(r), w.opened)
            self.assertFalse(w.grab().isNull())
        w.stock = self.app.in_stash

    def test_a_boss_in_place(self):
        w = self.app.open_sheet()
        w.show_page("bosses")
        self.open_row(w, "The Bodach")
        while w.glide.isActive():                               # it moves into view
            w._glide()
        full = w.tall
        w._do(next(z[1] for z in w.zones if z[2] == "Show all"))
        self.assertGreater(w.tall, full)
        self.assertEqual(w.title, "Bosses")

    def test_search_and_open(self):
        w = self.app.open_sheet()
        w.field.setText("a")
        self.assertEqual(w.title, "Hunting Grounds")            # one letter is no search yet
        w.field.setText("breach")
        self.assertEqual(w.title, "Search")
        heads = [b for b in w.blocks if type(b) is sheet.Row and b.head]
        self.assertLessEqual({b.title for b in heads}, set(sheet.GROUPS))
        self.assertTrue(all(b.few == 4 for b in heads))
        shown = len(w.laid)
        w._do("open:" + w._key(heads[0]))                       # "N more"
        self.assertGreater(len(w.laid), shown)
        w.field.setText("aberration")
        w._first()                                              # Enter
        self.assertIn(w._key(w.blocks[1]), w.opened)
        self.assertEqual(w.title, "Search")
        w._do("go:bosses")                                      # the words stay, and so does what they found
        self.assertEqual((w.title, w.field.text()), ("Bosses", "aberration"))
        w.go_back()
        self.assertEqual(w.title, "Search")
        self.assertIn(w._key(w.blocks[1]), w.opened)
        w._do("tab:Now")
        QTest.mouseClick(w.field, Qt.MouseButton.LeftButton)    # a click into the field: what its words found is back
        self.assertEqual(w.title, "Search")
        w._escape()
        self.assertEqual((w.title, w.field.text(), w.isVisible()), ("Hunting Grounds", "", True))
        w._escape()
        self.assertFalse(w.isVisible())

    def test_the_search_is_remembered(self):
        w = self.app.open_sheet()
        w.field.setText("kulemak")
        w.close()
        self.app.find_in_sheet()                                # Ctrl+Alt+F: what was searched, ready to be written over
        self.assertEqual((w.title, w.field.text(), w.field.selectedText()), ("Search", "kulemak", "kulemak"))
        w.close()
        self.app.toggle_sheet()                                 # Ctrl+Alt+G: always where the player is
        self.assertEqual((w.title, w.field.text()), ("Hunting Grounds", ""))

    def test_a_click_marks_a_modifier(self):
        w = self.app.open_sheet()
        self.addCleanup(lambda: (self.app.cfg["marks"].clear(), self.app.sheet._write_texts()))
        w.show_page("waystones")
        row = next(r for r in w.blocks if type(r) is sheet.Row and r.mark == "MapMonsterPoisoning")
        order, text = self.told(w), self.app.sheet.texts[1].copy
        w._do("mark:MapMonsterPoisoning")
        self.assertEqual((row.tag, self.told(w)), ("careful", order))               # nothing changes its place
        self.assertIn("to poison", self.app.sheet.texts[1].copy)
        self.assertNotIn("to poison", text)
        w._do("copy:" + w._key(self.app.sheet.texts[1]))
        self.assertIn("to poison", self.qt.clipboard().text())
        saved = json.loads(Path(self.dir.name, "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["marks"], {"MapMonsterPoisoning": "careful"})

    def test_sharp_pictures_are_asked_for_once(self):
        w = self.app.open_sheet()
        w.show_page("runes")
        w.grab()
        self.assertTrue(w.missing)
        with mock.patch.object(self.app.book, "images", {n: "https://assets.poe.ninja/x" for n in w.missing}), mock.patch.object(self.overlay.prices, "drawings", return_value={}) as asked:
            self.app.sheet_drawings(sorted(w.missing))
            self.app.sheet_drawings(sorted(w.missing)[:12])
        self.assertEqual(asked.call_count, 1)
        self.assertEqual(len(asked.call_args[0][0]), 12)
        with mock.patch.object(w.asks, "start") as again:       # the next few follow
            w.pictures_came()
        again.assert_called_once()

    def test_the_mouse_scrolls_drags_and_clicks(self):
        w = self.app.open_sheet()
        w.show_page("words")
        at = lambda x, y: QPoint(round(x * w.s), round(y * w.s))
        QTest.mousePress(w, Qt.MouseButton.LeftButton, pos=at(510, 700))            # the bar on the right
        self.assertGreater(w.top, w._lowest() * .8)
        QTest.mouseRelease(w, Qt.MouseButton.LeftButton, pos=at(510, 700))
        self.assertIsNone(w.hold)
        w._scroll(0)
        w.top = 0.0
        w.fit()
        z = next(z for z in w.zones if z[1].startswith("open:"))
        QTest.mousePress(w, Qt.MouseButton.LeftButton, pos=z[0].center().toPoint())
        self.assertFalse(w.opened)                              # a click counts when the button is let go,
        QTest.mouseRelease(w, Qt.MouseButton.LeftButton, pos=at(260, 740))
        self.assertFalse(w.opened)                              # and on the same thing
        QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=z[0].center().toPoint())
        self.assertEqual(w.opened, {z[1][5:]})
        below = [z for z in w.zones if z[1].startswith("open:") and not w._seen().contains(z[0])]
        self.assertEqual(below, [])                             # nothing can be clicked where it can't be seen

    def test_leaves_with_the_game_and_comes_back(self):
        p = mock.patch.object(self.overlay.screen, "game_seen", lambda: False)        # another program covers it
        p.start()
        self.addCleanup(p.stop)
        w = self.app.open_sheet()
        with mock.patch.object(w.__class__, "isActiveWindow", lambda s: False):
            self.app.on_game(None)
            self.app.leave_sheet()
            self.assertFalse(w.isVisible())
        self.app.on_game((0, 0, 1920, 1080))
        self.assertTrue(w.isVisible())
        with mock.patch.object(w.__class__, "isActiveWindow", lambda s: True):     # typing into the search
            self.app.on_game(None)
            self.app.leave_sheet()
            self.assertTrue(w.isVisible())

    def windows(self):
        return {type(w).__name__ for w in self.qt.topLevelWidgets() if w.isVisible()}

    def test_a_new_map_shows_nothing_by_itself(self):
        before = self.windows()
        with open(self.log, "ab") as f:
            f.write(b'4 [DEBUG Client 1] Generating level 79 area "MapRazedFields" with seed 1\n')
        self.app.follow_player()
        self.assertEqual((self.app.place.code, self.windows()), ("MapRazedFields", before))
        with open(self.log, "ab") as f:
            f.write(b'5 [DEBUG Client 1] Generating level 10 area "G1_11" with seed 1\n')
        self.app.follow_player()

    def test_nothing_sits_on_the_game_unasked(self):
        if self.app.sheet_window:
            self.app.sheet_window.close()
        self.app.on_game((0, 0, 1920, 1080))
        self.assertEqual(self.windows(), set())
        self.app.use_sheet()                                    # turned off: no window, no shortcuts
        self.addCleanup(lambda: self.app.cfg.update(sheet=True))
        self.assertEqual(self.windows(), set())
        for key in ("sheet", "find"):
            self.app.hotkey(key)
        self.assertEqual(self.windows(), set())
        self.app.use_sheet()
        self.assertEqual(self.windows(), set())
        self.app.hotkey("sheet")
        self.assertIn("SheetWindow", self.windows())
        self.app.use_sheet()
        self.assertEqual(self.windows(), set())

    def test_the_ring_of_temple_tries(self):
        """Tries as a number, crystals for the next one as pieces of the ring; it never stands in the way."""
        v, mouse = self.app.crystal_view, [(900, 500)]
        self.addCleanup(lambda: (self.app.cfg.update(crystals=None), self.app.draw_crystals()))
        with mock.patch.object(self.overlay.screen, "cursor", lambda: mouse[0]):
            for count, limit, shown in ((2, 60, (0, 2, False)), (6, 60, (1, 0, False)), (27, 60, (4, 3, False)), (60, 60, (10, 6, True)), (0, 60, (0, 0, False)), (6, 6, (1, 6, True))):
                self.app.on_crystals(count, limit)
                self.assertEqual((v.tries, v.filled, v.full), shown)
                self.assertFalse(v.grab().isNull())
            for w, h in ((1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)):
                self.app.on_game((0, 0, w, h))
                self.assertTrue(v.isVisible())
                self.assertEqual(v.width(), v.height())
                self.assertGreaterEqual(v.width(), v.LEAST)
                right = (w - v.x() - v.width()) / h * 1600              # just left of the minimap, above the quests
                self.assertTrue(405 < right < 425 and v.y() + v.height() < 308 * h / 1600 and v.y() > h * .08, (w, h, v.geometry()))
            mouse[0] = (v.x() + 5, v.y() + 5)
            self.app.make_way()
            self.assertFalse(v.isVisible())
            mouse[0] = (900, 500)
            self.app.make_way()
            self.assertTrue(v.isVisible())
            self.app.on_stash_open(True)
            self.assertFalse(v.isVisible())
            self.app.on_stash_open(False)
            self.assertTrue(v.isVisible())
            for covered in (True, False):                               # the world map
                self.app.on_panel(covered)
                self.assertEqual(v.isVisible(), not covered)
            for bag in (True, False):                                   # the bag lies over the place as well
                with mock.patch.object(self.overlay.spot, "bag_open", lambda *_: bag):
                    self.app.mind_alt_e()
                self.assertEqual(v.isVisible(), not bag)
            self.app.toggle_crystals()
            self.assertFalse(v.isVisible())
            self.app.toggle_crystals()

    def test_the_tries_follow_the_game(self):
        """Six crystals are paid at the console, not at the door; a paid run is one more try until the temple is entered."""
        a, v, went = self.app, self.app.crystal_view, []
        self.addCleanup(lambda: (a.cfg.update(crystals=None, run_paid=False, temple_seed=0), a.draw_crystals(), a.mind_beacons()))
        a.cfg.update(temple_seed=0, run_paid=False)

        def go(code, seed):
            with mock.patch.object(a.place, "code", code), mock.patch.object(a.place, "seed", seed), mock.patch.object(a.place, "read", lambda: True):
                a.follow_player()
            went.append((*a.cfg["crystals"], v.tries, v.filled, bool(a.watch.beacons)))
        a.on_crystals(9, 60, True)
        self.assertEqual((v.tries, v.filled), (2, 3))
        go("IncursionTemple", 5)
        go("IncursionHubEndgame", 6)
        go("IncursionTemple", 5)                    # back through the portal
        self.assertEqual(went, [(9, 60, 1, 3, False)] * 3)
        a.on_crystals(3, 60, True)                  # closed and paid
        self.assertEqual((v.tries, v.filled), (1, 3))
        a.on_crystals(3, 60, None)                  # the button was covered: what is known stays
        self.assertEqual(v.tries, 1)
        go("IncursionTemple", 9)
        go("MapMausoleum", 7)
        self.assertEqual(went[3:], [(3, 60, 0, 3, False), (3, 60, 0, 3, True)])
        for want in ((0, 4), (0, 5), (1, 0)):       # three beacons
            a.on_crystal_won()
            self.assertEqual((v.tries, v.filled), want)
        a.on_crystals(60, 60, False)
        a.on_crystal_won()                          # no room for more
        self.assertEqual((a.cfg["crystals"], v.tries, v.full), ([60, 60], 10, True))

    def test_beacons_count_without_the_log(self):
        """Where the game's log can't be found nothing tells the area: then they are looked for everywhere, from the first look at the console on."""
        a = self.app
        self.addCleanup(lambda: (a.cfg.update(crystals=None, run_paid=False), a.draw_crystals(), a.mind_beacons()))
        with mock.patch.object(a.place, "code", None):
            a.mind_beacons()
            self.assertIsNone(a.watch.beacons)          # nothing to add to yet
            a.on_crystals(12, 60, False)
            self.assertTrue(a.watch.beacons)
            a.on_crystal_won()
            self.assertEqual((a.cfg["crystals"], a.cfg["crystals_won"]), ([13, 60], 1))
        with mock.patch.object(a.place, "code", "HideoutDivine"):
            a.mind_beacons()
            self.assertIsNone(a.watch.beacons)

    def test_another_character(self):
        """Each has crystals of its own. After one was picked the number may be that of another, until the console tells it again."""
        a, v = self.app, self.app.crystal_view
        self.addCleanup(lambda: (a.cfg.update(crystals=None, crystals_at=0, run_paid=False), a.draw_crystals(), a.mind_beacons()))
        with mock.patch.object(a.place, "login", time.time() - 60):
            a.on_crystals(12, 60, False)
            self.assertTrue(v.sure)
            plain = v.grab().toImage()
        with mock.patch.object(a.place, "login", time.time() + 60):
            a.draw_crystals()
            self.assertFalse(v.sure)
            self.assertNotEqual(v.grab().toImage(), plain)
        a.cfg["crystals_at"] = 0                        # counted by an older version: no reason for doubt
        with mock.patch.object(a.place, "login", time.time() + 60):
            a.draw_crystals()
            self.assertTrue(v.sure)

    def test_copying_shows_nothing_when_it_is_off(self):
        """Without the prices nothing opens by itself, and the clipboard is not even looked at."""
        before, self.app.cfg["ask_prices"] = self.windows(), False
        with mock.patch.object(self.qt.clipboard().__class__, "text", side_effect=AssertionError("the clipboard is not ours to read")), mock.patch.object(self.overlay.screen, "held", lambda *_: False):
            self.qt.clipboard().setText("Item Class: Rings\nRarity: Rare\nDoom Loop\nSapphire Ring\n")
            self.qt.processEvents()
        self.assertEqual(self.windows(), before)

    def test_every_tier_of_every_item_type(self):
        for r in (r for r in FACTS.pages["pools"].rows if r.go.startswith("pool:")):
            tiers = [x for x in FACTS.page(r.go).rows if not x.head]
            self.assertTrue(tiers, r.title)
            self.assertTrue(all("Item level T1" in x.text and "#" not in x.title for x in tiers), r.title)

    def test_warns_after_a_patch(self):
        w = self.app.open_sheet()
        with mock.patch.object(self.app.place, "version", "1.0.2"):
            self.app.sheet_foot()
        self.assertTrue(w.foot_warn)
        self.assertIn("1.0.2", w.foot)
        self.app.sheet_foot()

    def test_fits_small_and_large_screens(self):
        for size in ((0, 0, 1280, 720), (0, 0, 2560, 1440), (0, 0, 3440, 1440), (100, 50, 3840, 2160)):
            self.app.on_game(size)
            w = self.app.open_sheet()
            g = w.geometry()
            self.assertGreaterEqual(g.x(), size[0])
            self.assertLessEqual(g.right(), size[0] + size[2])
            self.assertLessEqual(g.bottom(), size[1] + size[3])
            self.assertGreaterEqual(15 * w.s, 12)       # the letters stay readable
            bag, map_ = size[0] + size[2] - reader.panel_size(size[3])[0], size[0] + size[2] - size[3] * 402 / 1600
            self.assertLess(g.right(), map_)            # neither on the minimap
            w.close()
            self.app.on_stash_open(True)
            self.assertLessEqual(self.app.open_sheet().geometry().right(), bag)     # nor on the bag
            self.app.on_stash_open(False)
            w.close()


if __name__ == "__main__":
    unittest.main()
