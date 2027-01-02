"""Prices of single items. Run:  python -m unittest discover tests

The trade site and poe.ninja are never asked: their answers here are samples.
"""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, unquote, urlparse

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
HERE = Path(__file__).parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import history
import itemtext
import market
import prices
import sheet
from test_craft import PLAIN, RING

FACTS = sheet.facts()
BOW = """Item Class: Bows
Rarity: Rare
Doom Song
Warden Bow
--------
Physical Damage: 100-200 (augmented)
Fire Damage: 10-20 (augmented)
Attacks per Second: 1.20
--------
Item Level: 80
--------
45% increased Physical Damage
"""
ORB = "Item Class: Stackable Currency\nRarity: Currency\nChaos Orb\n--------\nStack Size: 1,012/20\n--------\nRemoves a random modifier\n"
UNIQUE = "Item Class: Belts\nRarity: Unique\nHeadhunter\nHeavy Belt\n--------\nItem Level: 80\n--------\n+52 to maximum Life\n"


def listing(amount, money="exalted", **more):
    return {"id": "x", "listing": {"indexed": "2026-12-29T14:28:46Z", "price": {"type": "~b/o", "amount": amount, "currency": money}, "account": {"name": "somebody"}},
            "item": {"ilvl": 81, "explicitMods": [{"description": "+112 to [Life|maximum Life]"}], "implicitMods": ["+21% to [Resistances|Cold Resistance]"], **more}}


class Answer:
    def __init__(self, data, code=200, **headers):
        self.data, self.status_code, self.headers = data, code, headers

    def json(self):
        return self.data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise market.requests.HTTPError(str(self.status_code))


def limits(used, most=5, period=10, shut=0):
    return {"X-Rate-Limit-Rules": "Ip", "X-Rate-Limit-Ip": f"{most}:{period}:60", "X-Rate-Limit-Ip-State": f"{used}:{period}:{shut}"}


class Questions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asker = market.Asker(FACTS)

    def check(self, text, exchange=()):
        return self.asker.check(itemtext.parse(text, FACTS), text, lambda n: n in exchange)

    def test_gear(self):
        c = self.check(PLAIN)
        self.assertEqual((c.kind, c.name, c.base), ("gear", "Doom Loop", "Sapphire Ring"))
        on = {f.label: f.value for f in c.filters if f.on}
        self.assertEqual(on, {"Life in all: 127": 127, "Elemental resistance in all: 65%": 65})        # with the implicit
        q = market.ask(c)["query"]
        self.assertEqual(q["filters"]["type_filters"]["filters"], {"category": {"option": "accessory.ring"}, "rarity": {"option": "nonunique"}})
        self.assertEqual([f["value"]["min"] for f in q["stats"][0]["filters"]][:2], [114.3, 58.5])
        self.assertTrue(q["stats"][0]["filters"][-1]["disabled"])
        c.close = 0
        self.assertNotIn("value", market.ask(c)["query"]["stats"][0]["filters"][0])

    def test_a_weapon_by_its_damage(self):
        c = self.check(BOW)
        own = {f.ids[0]: (round(f.value), f.on) for f in c.filters if f.own}
        self.assertEqual(own, {"pdps": (180, True), "edps": (18, False)})
        self.assertEqual(market.ask(c)["query"]["filters"]["equipment_filters"], {"filters": {"pdps": {"min": 162.0}}})
        local = next(f for f in c.filters if "Physical Damage" in f.label and not f.own)
        self.assertTrue(local.ids[0].startswith("explicit."))

    def test_attack_speed_of_gloves_is_not_that_of_a_weapon(self):
        def ids(cls, base, line):
            c = self.check(f"Item Class: {cls}\nRarity: Rare\nDoom Loop\n{base}\n--------\nItem Level: 80\n--------\n{line}\n")
            return next(f.ids for f in c.filters if f.label == line)
        speed, aim = "12% increased Attack Speed", "+120 to Accuracy Rating"
        for cls, base in (("Gloves", "Massive Mitts"), ("Quivers", "Visceral Quiver")):
            self.assertEqual(ids(cls, base, speed), ("explicit.stat_681332047",))
            self.assertEqual(ids(cls, base, aim), ("explicit.stat_803737631",))
        self.assertEqual(ids("Bows", "Gemini Bow", speed), ("explicit.stat_210067635",))
        self.assertEqual(ids("Bows", "Gemini Bow", aim), ("explicit.stat_691932474",))
        self.assertEqual(ids("Gloves", "Massive Mitts", "40% increased Armour"), ("explicit.stat_1062208444",))

    def test_others(self):
        self.assertEqual(self.check(ORB, {"Chaos Orb"}).kind, "exchange")
        u = self.check(UNIQUE)
        q = market.ask(u)["query"]
        self.assertEqual((u.kind, q["name"], q["type"]), ("unique", "Headhunter", "Heavy Belt"))
        w = self.check("Item Class: Boots\nRarity: Normal\nLaced Boots\n--------\nItem Level: 82\n")
        q = market.ask(w)["query"]
        self.assertEqual((q["type"], q["filters"]["type_filters"]["filters"]["ilvl"]), ("Laced Boots", {"min": 82}))
        w = self.check("Item Class: Waystones\nRarity: Rare\nBlighted Passage\nWaystone (Tier 15)\n--------\nItem Level: 80\n--------\nMonsters deal 22% of Damage as Extra Chaos\n")
        self.assertEqual(market.ask(w)["query"]["filters"]["map_filters"]["filters"]["map_tier"], {"min": 15, "max": 15})
        self.assertEqual(market.ask(self.check(PLAIN + "--------\nCorrupted\n"))["query"]["filters"]["misc_filters"]["filters"]["corrupted"], {"option": "true"})

    def test_every_kind_of_item_can_be_asked_for(self):
        for cls, base in {FACTS["affixes"]["groups"][g][0]: b for b, (g, _) in FACTS["affixes"]["bases"].items()}.items():
            text = f"Item Class: {cls}\nRarity: Rare\nDoom Loop\n{base}\n--------\nItem Level: 80\n--------\n+20 to Strength\n"
            json.dumps(market.ask(self.check(text)))
            self.assertIn(cls, market.CATEGORY)

    def test_the_way_to_the_site(self):
        c = self.check(PLAIN)
        ask = json.loads(parse_qs(urlparse(market.page("A League", c, {})).query)["q"][0])
        self.assertEqual(ask, market.ask(c))
        c.question = "abc"
        self.assertEqual(market.page("A League", c, {}), "https://www.pathofexile.com/trade2/search/poe2/A%20League/abc")
        url = unquote(market.page("L", self.check(ORB, {"Chaos Orb"}), self.asker.exchange))
        self.assertIn('/exchange/poe2/L?q={"exchange"', url)
        self.assertIn('"want":["chaos"]', url)


class TheSite(unittest.TestCase):
    def test_offers(self):
        c = market.Asker(FACTS).check(itemtext.parse(PLAIN, FACTS), PLAIN, lambda n: False)
        site = market.Site()
        answers = [Answer({"id": "q", "result": [str(i) for i in range(12)], "total": 12}), Answer({"result": [listing(a) for a in (1, 5, 6, 7)] + [listing(1, "divine"), None]}), Answer({"result": [listing(9)]})]
        with mock.patch.object(site.said, "request", side_effect=answers) as asked:
            market.look(site, c, "L", {"exalted": 380.0}, {"Chaos Orb": .06})
            self.assertEqual((c.total, [o.exalted for o in c.offers], c.worth()), (12, [1, 5, 6, 7, 380.0], 6))       # not the first bait
            self.assertEqual(c.offers[0].lines, ["+21% to Cold Resistance", "+112 to maximum Life"])
            market.look(site, c, "L", {"exalted": 380.0}, {})
            self.assertEqual(asked.call_args[0][1].split("fetch/")[1], "10,11")
            self.assertEqual(len(c.offers), 6)

    def test_never_faster_than_the_site_allows(self):
        site = market.Site()
        with mock.patch.object(site.said, "request", return_value=Answer({"id": "q", "result": [], "total": 0}, **limits(2))):
            site.search("L", {})
            self.assertLessEqual(site.free["search"], time.monotonic())
        with mock.patch.object(site.said, "request", return_value=Answer({"id": "q", "result": [], "total": 0}, **limits(4))) as asked:
            site.search("L", {})
            with self.assertRaises(market.Pause):               # one before the limit: wait, do not ask
                site.search("L", {})
            self.assertEqual(asked.call_count, 1)
        self.assertLessEqual(site.free["fetch"], time.monotonic())
        site = market.Site()
        with mock.patch.object(site.said, "request", return_value=Answer({}, 429, **{"Retry-After": "33"})):
            with self.assertRaisesRegex(market.Pause, "33 s"):
                site.search("L", {})

    def test_what_it_refuses_is_said(self):
        site = market.Site()
        with mock.patch.object(site.said, "request", return_value=Answer({"error": {"message": "Unknown item"}}, 400)):
            with self.assertRaisesRegex(ValueError, "Unknown item"):
                site.search("L", {})


class History(unittest.TestCase):
    def test_days(self):
        d = {"pairs": [{"id": "divine", "history": [{"timestamp": "2026-12-29T00:00:00Z", "rate": .07, "volumePrimaryValue": 5}, {"timestamp": "2026-12-28T00:00:00Z", "rate": .05}]}]}
        with mock.patch.object(prices, "_get", return_value=d):
            self.assertEqual(prices.history("L", "Currency", "chaos-orb", {"exalted": 100.0}), ("exalted", [("2026-12-28", 5.0, 0), ("2026-12-29", 7.000000000000001, 5)]))
        with mock.patch.object(prices, "_get", return_value={"pairs": []}):
            self.assertEqual(prices.history("L", "Currency", "x", {}), ("", []))


class TheList(unittest.TestCase):
    def test_stars_stay_and_the_rest_makes_room(self):
        with tempfile.TemporaryDirectory() as d:
            s = market.Shelf(Path(d) / "items.json")
            for n in range(40):
                s.note(market.Check("exchange", f"Item {n}"))
                if n == 0:
                    s.star("Item 0")
            self.assertEqual((len(s.rows), s.shown()[0]["name"], s.shown()[1]["name"]), (market.Shelf.RECENT + 1, "Item 0", "Item 39"))
            again = market.Shelf(Path(d) / "items.json")
            self.assertEqual(again.rows, s.rows)
            (Path(d) / "items.json").write_text("{broken", encoding="utf-8")
            self.assertEqual(market.Shelf(Path(d) / "items.json").rows, [])

    def test_how_a_looked_up_price_moved(self):
        now = time.time()
        self.assertAlmostEqual(market.change([[now - 9 * 86400, 1], [now - 3 * 86400, 10], [now, 15]]), 50)
        self.assertIsNone(market.change([[now, 15]]))


class Shortcuts(unittest.TestCase):
    def test_no_shortcut_without_the_prices(self):
        import overlay
        with mock.patch.object(overlay.screen, "user") as user:
            keys = lambda call: {chr(c.args[3]) if len(c.args) > 3 else c.args[1] for c in call.call_args_list}
            k = overlay.HotKeys()
            k.claim(True)
            self.assertIn("P", keys(user.RegisterHotKey))
            self.assertNotIn("E", keys(user.RegisterHotKey))    # the key of other price apps
            user.reset_mock()
            k.with_prices(False)                                # Ctrl+Alt+P is free for others
            self.assertIn(11, keys(user.UnregisterHotKey))
            self.assertNotIn("P", keys(user.RegisterHotKey))
            self.assertTrue({"A", "S", "U"} <= keys(user.RegisterHotKey))
            user.reset_mock()
            k.with_prices(True)
            self.assertIn("P", keys(user.RegisterHotKey))


class TheWindow(unittest.TestCase):
    """The window for prices in the whole app, without the game, the screen, the shortcuts or the internet."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        import overlay
        cls.overlay = overlay
        days = [(f"2026-12-{d:02}", 10.0 + d, 5.0) for d in range(10, 30)]

        def look(site, check, league, rates, divine):
            check.question, check.total, check.ids = "q", 25, [str(i) for i in range(25)]
            check.offers += [market.Offer(n + 1, "Exalted Orb", time.time() - 4000 * n, 80, ["+112 to maximum Life"], n + 1) for n in range(10)]
        cls.patches = [mock.patch.object(overlay, "STORE", Path(cls.dir.name)), mock.patch.object(overlay.Watcher, "start"), mock.patch.object(overlay.Watcher, "stop"),
                       mock.patch.object(overlay.HotKeys, "claim"), mock.patch.object(overlay.App, "refresh_prices"), mock.patch.object(overlay.App, "look_for_update"),
                       mock.patch.object(overlay.App, "refresh_uniques"), mock.patch.object(overlay.App, "_read_log"), mock.patch.object(history, "log_file", lambda: None),
                       mock.patch.object(prices, "history", lambda *a: ("exalted", days)), mock.patch.object(prices, "drawings", lambda *a: {}), mock.patch.object(market, "look", look)]
        for p in cls.patches:
            p.start()
        cls.qt = overlay.QApplication.instance() or overlay.QApplication([])
        cls.app = overlay.App(cls.qt)
        cls.app.cfg["league"] = "Test"
        cls.app.book = prices.Book("Test", 1.0, {"Chaos Orb": .07, "Divine Orb": 1.0, "Omen of Light": 19.0}, {"divine": 1.0, "exalted": 380.0, "chaos": 15.0},
                                   trend={"Chaos Orb": 87.0, "Exalted Orb": -20.0}, more={"Chaos Orb": ["Currency", "chaos-orb", 5000.0]})
        cls.app.unique_prices = {"league": "Test", "when": time.time(), "prices": {"Headhunter": (270.0, 270.0, 9)}}
        cls.app.unique_facts = {"Headhunter": ("Heavy Belt", [], 5.0)}

    @classmethod
    def tearDownClass(cls):
        cls.app.steps.stop()
        cls.qt.clipboard().dataChanged.disconnect(cls.app.on_clipboard)        # the next test class has an app of its own
        for p in cls.patches:
            p.stop()

    def setUp(self):
        self.mouse, self.held = (600, 500), ()
        for p in (mock.patch.object(self.overlay.screen, "cursor", lambda: self.mouse), mock.patch.object(self.overlay.screen, "held", lambda *k: set(k) <= set(self.held)),
                  mock.patch.object(self.overlay.QDesktopServices, "openUrl")):
            self.opened = p.start()
            self.addCleanup(p.stop)
        self.app.on_game((0, 0, 1920, 1080))

    def tearDown(self):
        if self.app.price_window:
            self.app.price_window.past, self.app.price_window.check = [], None
            self.app.price_window.close()

    def copy(self, text):
        self.qt.clipboard().setText("")
        self.qt.clipboard().setText(text)
        self.qt.processEvents()
        w = self.app.price_window
        end = time.time() + 10
        while w and w.check and w.check.busy and time.time() < end:
            self.qt.processEvents()
            time.sleep(.005)
        return w

    def test_an_exchange_item(self):
        w = self.copy(ORB)
        self.assertTrue(w.isVisible())
        self.assertEqual((w.check.kind, len(w.check.history)), ("exchange", 20))
        w.grab()
        self.assertTrue(any(z[2].startswith("15 Dec: 25.0 ex") for z in w.zones))
        w._do("browser")
        self.assertIn("/trade2/exchange/poe2/Test", self.opened.call_args[0][0].toString())

    def test_gear_its_filters_and_offers(self):
        w = self.copy(PLAIN)
        self.assertEqual((w.check.kind, len(w.check.offers)), ("gear", 10))
        w.grab()
        self.wheel(w, 8)                                        # near the end the next ones are fetched by themselves
        self.wait(lambda: len(w.check.offers) == 20)
        self.assertGreater(w.top, 0)
        size, place = w.size(), w.pos()
        first = w.check
        w._do("filter:0")
        w._do("near:1")                                         # two clicks, one question
        self.assertIs(w.check, first)
        quick = market.look
        p = mock.patch.object(market, "look", side_effect=lambda *a: time.sleep(.2) or quick(*a))        # an answer takes a moment
        p.start()
        self.addCleanup(p.stop)
        self.assertTrue(w.loading() and w.seen().offers)
        self.wait(lambda: w.check is not first)
        self.assertEqual((len(w.check.offers), len(w.seen().offers)), (0, 20))      # the answer before stays until the new one is there
        self.assertEqual(w.pos(), place)
        self.assertFalse(w.grab().isNull())
        self.wait(lambda: len(w.check.offers) == 10)
        self.assertEqual((w.check.filters[0].on, w.check.close, w.top), (False, .8, 0))
        self.wait(lambda: not w.check.busy)
        self.assertEqual((w.size(), w.pos()), (size, place))
        w._do("offer:7")                                        # opens where it is, whole
        self.assertFalse(self.opened.called)
        w.grab()
        self.assertEqual(w.open, 7)
        self.assertLessEqual(sum(w._tall(w.check, k) for k in range(w.top, 8)), w.ROOM * 28 * w.s)
        self.assertEqual((w.size(), w.pos()), (size, place))
        w._do("offer:7")
        self.assertIsNone(w.open)
        w._do("browser")
        self.assertTrue(self.opened.call_args[0][0].toString().endswith("/trade2/search/poe2/Test/q"))

    def wheel(self, w, clicks):
        for _ in range(clicks):
            w.wheelEvent(mock.Mock(modifiers=lambda: self.overlay.Qt.KeyboardModifier.NoModifier, angleDelta=lambda: mock.Mock(y=lambda: -120)))

    def wait(self, ready):
        end = time.time() + 10
        while not ready() and time.time() < end:
            self.qt.processEvents()
            time.sleep(.005)
        self.assertTrue(ready())

    def test_the_own_list(self):
        self.copy(ORB)
        self.app.price_window._do("star")
        self.copy(UNIQUE)
        w = self.copy(PLAIN)
        w._do("tab:list")
        rows = w.entries()
        self.assertEqual((rows[0][1], rows[0][5]), ("Chaos Orb", True))
        self.assertEqual({r[1] for r in rows}, {"Chaos Orb", "Headhunter", "Doom Loop"})
        self.assertEqual(next(r[3] for r in rows if r[1] == "Doom Loop"), 3)
        self.assertAlmostEqual(next(r[3] for r in rows if r[1] == "Headhunter"), 270 * 380)
        self.assertFalse(w.grab().isNull())
        w._do("site:Headhunter")
        self.assertIn("/trade2/search/poe2/Test", self.opened.call_args[0][0].toString())
        w.field.setText("omen li")
        self.assertEqual([r[1] for r in w.entries()], ["Omen of Light"])
        w._enter()
        self.assertEqual((w.tab, w.check.name), ("item", "Omen of Light"))
        w.field.setText("")
        w.show_list()
        w._do("row:" + next(r[0] for r in w.entries() if r[1] == "Doom Loop"))        # looked up again from the kept text
        self.wait(lambda: len(w.check.offers) == 10)
        self.assertEqual(w.check.base, "Sapphire Ring")

    def test_the_divine_orb_is_priced_in_exalted(self):
        w = self.app.open_prices()
        price, change = self.app.quote("Divine Orb")
        self.assertEqual((w.said("Divine Orb", price), round(change)), ("380 ex", 25))

    def mouse_on(self, w, action, down=True, up=True, at=None):
        """The mouse on what does this: button down, button up."""
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        w.grab()
        at = at or next(z for z in w.zones if z[1] == action)[0].center()
        glob = QPointF(w.pos()) + at
        for kind, on, call in ((QEvent.Type.MouseButtonPress, down, w.mousePressEvent), (QEvent.Type.MouseButtonRelease, up, w.mouseReleaseEvent)):
            if on:
                call(QMouseEvent(kind, at, glob, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))

    def test_it_stays_until_it_is_closed(self):
        w = self.copy(PLAIN)
        self.held, self.mouse = (1,), (5, 5)                    # clicks beside it, in the game
        for _ in range(5):
            self.app.mind_bag()
            self.qt.processEvents()
        self.assertTrue(w.isVisible())
        self.held = ()
        self.mouse_on(w, "filter:0", up=False)                  # down on one thing, up on another: nothing
        self.assertTrue(w.check.filters[0].on)
        self.mouse_on(w, "close", down=False)
        self.assertTrue(w.isVisible())
        self.mouse_on(w, "filter:0")
        self.assertFalse(w.check.filters[0].on)
        self.mouse_on(w, "close")
        self.assertFalse(w.isVisible())

    def press(self, text):
        """Alt+C; what the game copies then."""
        with mock.patch.object(self.overlay.screen, "copy_item", side_effect=lambda: text and self.qt.clipboard().setText(text)), mock.patch.object(self.app, "craft_item") as craft:
            self.app.hotkey("craft")
            end = time.time() + .8
            while time.time() < end:
                self.qt.processEvents()
                time.sleep(.01)
        self.app.craft_asked = self.app.keys_down = 0.0         # the next test is not about crafting
        return craft

    def test_alt_c_after_typing(self):
        """A click into the search gives our window the keyboard. The shortcuts go on, and the game gets the keyboard back before it is asked."""
        scr, app = self.overlay.screen, self.app
        app.toggle_prices()
        with mock.patch.object(app, "keys") as keys, mock.patch.object(scr, "ours_in_front", lambda: True), mock.patch.object(scr, "game_seen", lambda: True):
            keys.on = True
            app.on_game(None)
            app.leave_sheet()
            self.assertEqual([c.args for c in keys.claim.call_args_list], [(True,), (True,)])
            front = []
            with mock.patch.object(scr, "to_game", side_effect=lambda: front.append(1) or True), mock.patch.object(scr, "game_rect", lambda: front and (0, 0, 1920, 1080) or None):
                craft = self.press(PLAIN)
            self.assertEqual((craft.call_count, app.rect), (1, (0, 0, 1920, 1080)))
        with mock.patch.object(app, "keys") as keys, mock.patch.object(scr, "ours_in_front", lambda: False), mock.patch.object(scr, "game_seen", lambda: True):
            keys.on = True
            app.on_game(None)                                   # another program: its keys are its own
            self.assertEqual(keys.claim.call_args.args, (False,))
            with mock.patch.object(scr, "to_game", lambda: True), mock.patch.object(scr, "game_rect", lambda: None), mock.patch.object(scr, "copy_item") as pressed:
                app.copy_now()                                  # the game did not come: nothing is pressed for others
                pressed.assert_not_called()

    def test_back_to_the_item_before(self):
        w = self.copy(PLAIN)
        self.assertEqual(w.past, [])
        self.copy(ORB)
        w.grab()
        self.assertIn("back", [z[1] for z in w.zones])
        w._do("back")
        self.assertEqual((w.check.kind, w.past), ("gear", []))

    def test_in_maps_it_stays_when_the_bag_cannot_be_seen(self):
        """An item's own box, our window or a closed bag: none of them closes it, and the bag counts as open while it is only covered."""
        w = self.copy(ORB)
        seen = [True]
        with mock.patch.object(self.overlay.spot, "bag_open", lambda *a: seen[0]), mock.patch.object(self.app.place, "code", "MapMausoleum"):
            w.move(0, 0)
            self.app.mind_bag()
            seen[0] = False
            left, top, cols, rows, c = self.overlay.spot.grids(1920, 1080)[0]
            self.mouse = (round(left + 2 * c), round(top + 2 * c))       # on an item: its box covers the bag
            self.app.mind_bag()
            self.assertTrue(w.isVisible() and self.app.bag)
            self.mouse = (600, 500)
            w.move(round(left), round(top))                              # our own window covers it
            self.app.mind_bag()
            self.assertTrue(w.isVisible() and self.app.bag)
            w.move(0, 0)                                                 # it is really closed
            self.app.mind_bag()
            self.assertFalse(self.app.bag)
            self.assertTrue(w.isVisible())

    def test_another_overlay_does_not_hide_it(self):
        """One that takes the keyboard: the game is not in front any more, but it is there."""
        w = self.copy(PLAIN)
        self.assertTrue(w.isVisible())
        with mock.patch.object(w.__class__, "isActiveWindow", lambda s: False):
            with mock.patch.object(self.overlay.screen, "game_seen", lambda: True):
                self.app.on_game(None)
                for _ in range(3):
                    self.app.leave_sheet()
                self.assertTrue(w.isVisible())
            with mock.patch.object(self.overlay.screen, "game_seen", lambda: False):        # then a browser over the game
                self.app.leave_sheet()
                self.assertFalse(w.isVisible())
            with mock.patch.object(self.overlay.screen, "game_seen", lambda: True):         # and away again
                self.app.leave_sheet()
                self.assertTrue(w.isVisible())
        self.app.on_game((0, 0, 1920, 1080))
        self.assertTrue(w.isVisible())

    def test_it_is_there_again_after_the_browser(self):
        w = self.copy(ORB)
        with mock.patch.object(w.__class__, "isActiveWindow", lambda s: False), mock.patch.object(self.overlay.screen, "game_seen", lambda: False):
            self.app.on_game(None)
            self.app.leave_sheet()
        self.assertFalse(w.isVisible())
        self.app.on_game((0, 0, 1920, 1080))
        self.assertTrue(w.isVisible())

    def test_keys_and_the_switch(self):
        self.app.hotkey("prices")
        self.assertTrue(self.app.price_window.isVisible() and self.app.price_window.tab == "list")
        self.app.hotkey("prices")
        self.assertFalse(self.app.price_window.isVisible())
        self.app.toggle_ask_prices()
        try:
            self.copy(ORB)
            self.assertFalse(self.app.price_window.isVisible())
        finally:
            self.app.toggle_ask_prices()
        with mock.patch.object(self.app.place, "code", "MapMausoleum"):         # the adviser rests here: with tiers it is a price too
            self.assertTrue(self.copy(RING).isVisible())
            self.assertIsNone(self.app.craft_window)

    def entries(self):
        """What the tray menu offers for prices."""
        sub = next(a.menu() for a in self.app.menu.actions() if a.text() == "Item prices")
        return [a.text().split("\t")[0] for a in sub.actions()]

    def test_switched_off_for_another_price_app(self):
        """No window, no key, no question to the trade site; only the player's own Alt+C still means us."""
        app, screen = self.app, self.overlay.screen
        w = self.copy(PLAIN)
        self.assertTrue(w.isVisible())
        self.assertEqual(len(self.entries()), 3)
        for p in (mock.patch.object(self.overlay.spot, "bag_open", lambda *a: True), mock.patch.object(screen, "to_game", lambda: False), mock.patch.object(app.place, "code", "HideoutDivine")):
            p.start()
            self.addCleanup(p.stop)
        with mock.patch.object(app, "ask_offers") as asked, mock.patch.object(app, "craft_item") as craft:
            app.use_prices()
            try:
                self.assertFalse(w.isVisible())
                self.assertEqual(len(self.entries()), 1)
                self.assertFalse(app.keys.prices)
                for held in ((), (0x12, 0x45), (0x11, 0x45), (0x11, 0x12)):         # Ctrl+C, and what other price apps press
                    self.held = held
                    app.look_at_keys()
                    self.copy(RING)
                    self.copy(ORB)
                with mock.patch.object(app, "copy_item", return_value=0) as pressed:
                    app.hotkey("prices")
                pressed.assert_not_called()
                app.on_game(None)
                app.on_game((0, 0, 1920, 1080))                 # it does not come back with the game
                self.assertFalse(w.isVisible())
                asked.assert_not_called()
                craft.assert_not_called()
                with mock.patch.object(screen, "copy_item", side_effect=lambda: self.qt.clipboard().setText(RING)):
                    self.held = ()
                    app.hotkey("craft")                         # Alt+C is ours as before
                    self.qt.processEvents()
                craft.assert_called_once()
            finally:
                app.craft_asked = app.keys_down = app.others = 0.0      # the next test is not about crafting
                app.use_prices()
        self.assertTrue(app.cfg["prices"])
        self.assertTrue(self.copy(PLAIN).isVisible())

    def test_the_keys_of_other_price_apps_are_not_ours(self):
        """Alt+E and Ctrl+E: PoE Overlay II copies the item for itself. No window of ours opens, also when the key is up again
        before the copy comes."""
        app = self.app
        for held in ((0x12, 0x45), (0x11, 0x45), (0x11, 0x12, 0x45)):
            for text in (PLAIN, RING, ORB):
                self.held = held
                app.look_at_keys()
                self.qt.clipboard().setText("")
                self.qt.clipboard().setText(text)
                self.qt.processEvents()
                self.held = ()
                self.qt.clipboard().setText("")
                self.qt.clipboard().setText(text)
                self.qt.processEvents()
        self.assertFalse(app.price_window and app.price_window.isVisible())
        self.assertIsNone(app.craft_window)
        app.others = 0.0
        self.assertTrue(self.copy(PLAIN).isVisible())           # Ctrl+C still asks for the price
        self.assertNotIn("alt_e", app.cfg)

    def test_what_is_pressed(self):
        import ctypes
        sent = []
        with mock.patch.object(self.overlay.screen, "user") as user:
            user.SendInput.side_effect = lambda n, keys, size: sent.append(([(k.key.vk, k.key.flags) for k in keys], size)) or n
            self.assertTrue(self.overlay.screen.copy_item())
        self.assertEqual(sent, [([(0x11, 0), (0x43, 0), (0x43, 2), (0x11, 2)], 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)])

    def test_the_site_says_no(self):
        with mock.patch.object(market, "look", side_effect=market.Pause(23)):
            w = self.copy(PLAIN)
        self.assertIn("23 s", w.check.note)
        w.grab()
        self.assertIn("again", [z[1] for z in w.zones])
        with mock.patch.object(market, "look", side_effect=OSError("no net")), mock.patch("sys.stderr"):
            w = self.copy(BOW)
        self.assertIn("can't be reached", w.check.note)


if __name__ == "__main__":
    unittest.main()
