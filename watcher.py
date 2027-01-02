"""Background loop: looks at the game a few times a second and reports what is open."""
import sys
import time
import traceback

import numpy as np
from PySide6.QtCore import QThread, Signal

import crystals
import mapreader
import reader
import screen
import uniques


def luma(a):
    return a.astype(np.float32) @ np.array([0.3, 0.6, 0.1], np.float32)


_looks = {}


def once(x, y, w, h):
    """A part of the screen, looked at once for all that want it in the same moment: each look waits for the next picture
    of the screen and costs the game time as well, however small it is."""
    now = time.monotonic()
    for (a, b, wide, tall), (when, picture) in list(_looks.items()):
        if now - when > .1:
            del _looks[a, b, wide, tall]
        elif a <= x and b <= y and x + w <= a + wide and y + h <= b + tall:
            return picture[y - b:y - b + h, x - a:x - a + w]
    picture = screen.grab(x, y, w, h)
    if picture is not None:
        _looks[x, y, w, h] = now, picture
    return picture


class StashReader:
    """Keeps what was read from the open tab between looks."""

    def __init__(self):
        self.tab = None         # (layout, origin)
        self.items = {}         # slot index -> (name, count)
        self.misses = 0         # looks in a row that did not match any tab
        self.known = set()      # slots seen at least once without a tooltip on them
        self.doubt = {}         # slot index -> a new reading that still has to repeat itself
        self.was_clear = None

    def look(self, rgb, s, cursor=None):
        """rgb: the stash panel. Returns the state to show, or None when no known tab is open."""
        g = reader.grey(rgb)
        if self.tab:
            slots = self.tab[0]["slots"]
            clear = reader.slots_in_view(g, slots, self.tab[1], s)
            fixed = np.array([not sl.get("opt") for sl in slots])
            share = clear[fixed].mean() if fixed.any() else clear.mean()
        # a tooltip hides part of a tab; a different tab matches far better than the old one
        if not self.tab or share < 0.93:
            found = reader.find_tab(g, s)
            if found and (not self.tab or found[0] is not self.tab[0] or found[1] != self.tab[1]):
                self.tab, self.items, self.known = found, {}, set()
                self.doubt, self.was_clear = {}, None
            self.misses = 0 if found else self.misses + 1
            # one covered by a tooltip matches again soon; one that was closed or switched does not
            if not found and (not self.tab or share < 0.35 or self.misses > 12):
                self.tab, self.items, self.known = None, {}, set()
                self.doubt, self.was_clear = {}, None
                return None
            slots = self.tab[0]["slots"]
            clear = reader.slots_in_view(g, slots, self.tab[1], s)
        else:
            self.misses = 0
        layout, origin = self.tab
        hover = None
        for i, sl in enumerate(layout["slots"]):
            x, y, w, h = reader.slot_rect(sl, origin, s)
            if cursor and x <= cursor[0] < x + w and y <= cursor[1] < y + h:
                hover = i
                if i in self.items:
                    continue    # the pointer covers the digits; read it once the mouse has moved on
            elif not clear[i] and i in self.items:
                continue        # covered: keep what we knew
            elif not clear[i] and not sl.get("opt"):
                continue
            self.known.add(i)
            got = reader.read_slot(rgb, g, sl, origin, s)
            if i not in self.items:
                if got is not None:
                    self.items[i] = got
                continue
            if got == self.items[i] or (got is not None and got[1] is None):
                self.doubt.pop(i, None)
            elif i in self.doubt and self.doubt[i] == got:
                del self.doubt[i]
                if got is None:
                    del self.items[i]
                else:
                    self.items[i] = got
            else:
                self.doubt[i] = got
        # hide at once under a tooltip, come back only when it is really gone
        shown = clear if self.was_clear is None else clear & self.was_clear
        self.was_clear = clear
        unseen = sum(i not in self.known for i, sl in enumerate(layout["slots"]) if not sl.get("opt"))
        return {"tab": layout["tab"], "slots": layout["slots"], "origin": origin, "scale": s,
                "items": dict(self.items), "clear": shown.tolist(), "hover": hover, "unseen": unseen}


class MapSight:
    """Decides when the screen is worth searching for the campaign map: only when it stands
    still, and only once for the same sight. The game itself hardly ever stands still."""

    def __init__(self):
        self.last = self.read = None
        self.shown = False
        self.when = 0.0

    def look(self, small, now=None):
        now = now or time.monotonic()
        last, self.last = self.last, small

        def differs(other):
            return 1.0 if other is None or other.shape != small.shape else (np.abs(small - other) > 18).mean()
        if self.shown and differs(self.read) > 0.12:
            self.shown, self.read = False, None     # closed, moved, or another act
            return "gone"
        if differs(last) > 0.02 or differs(self.read) <= 0.12 or now - self.when < 1:
            return None
        self.read, self.when = small, now
        return "read"


class ConsoleSight:
    """Decides when the console is worth another reading: when something changed and it stands
    still again. A glow or a card that never stops moving only delays that, it cannot stop it."""
    PATIENCE = 2.5

    def __init__(self, rest=1.5):
        self.last = self.read = None
        self.when = self.since = 0.0
        self.rest = rest        # seconds between two readings

    def look(self, small, now, again=False):
        """small: the console in a few grey dots. True when it should be read now."""
        last, self.last = self.last, small
        if last is None or last.shape != small.shape:
            self.since = now
            return False
        changed = self.read is None or self.read.shape != small.shape or (np.abs(small - self.read) > 26).sum() > 3
        if not (changed or again):
            self.since = now
            return False
        still = np.abs(small - last).max() <= 26
        if now - self.when < self.rest or not (still or now - self.since > self.PATIENCE):
            return False
        self.read, self.when, self.since = small, now, now
        return True


class Watcher(QThread):
    game = Signal(object)       # game rectangle, or None when the game is not in front
    stash = Signal(object)      # StashReader state, or None
    stash_open = Signal(bool)   # any stash tab, also those that are not read
    console = Signal(object)    # (rgb picture, rect) of a Temple Console that changed and settled
    console_open = Signal(bool)
    crystals = Signal(int, int, object)     # Energised Crystals in stock, how many can be kept, and whether a run is paid (None: not to be seen)
    crystal_won = Signal()      # a Vaal Beacon gave one
    panel = Signal(bool)        # one that fills the screen, such as the world map
    vault = Signal(str)         # the unique named in the open box of a Reliquary Vault, "" if unreadable
    campaign = Signal(object)   # mapreader.find() of the open campaign map, or None

    def __init__(self):
        super().__init__()
        self.running = True
        self.want_console = True
        self.want_map = True
        self.beacons = None     # set from outside in maps: the crystals.Beacons that looks for new ones
        self.eye, self.uniques = None, []
        self.fresh = False      # set from outside: forget what was seen and read the console anew
        self.again = False      # set from outside: look at the console once more

    def stop(self):
        self.running = False
        self.wait(3000)

    def run(self):
        while self.running:
            try:
                self._watch()
            except Exception:       # never leave old prices on screen because of one bad look
                traceback.print_exc(file=sys.stderr)
                self.stash.emit(None)
                self.console_open.emit(False)
                time.sleep(2)

    def _watch(self):
        stash, rect, last_stash, was_open = StashReader(), None, None, False
        any_stash, missed, covered = False, 0, False
        guild, glance, peek = False, ConsoleSight(), ConsoleSight(0.4)
        counter, counted = crystals.Console(), 0.0
        sight = MapSight()
        while self.running:
            began = time.perf_counter()
            now = screen.game_rect()
            if now != rect:
                rect = now
                stash = StashReader()
                self.game.emit(rect)
                sight = self._map_gone(sight)
            if rect is None:
                if last_stash is not None:
                    last_stash = None
                    self.stash.emit(None)
                if was_open:
                    was_open = False
                    self.console_open.emit(False)
                if any_stash:
                    any_stash = False
                    self.stash_open.emit(False)
                glance, peek = ConsoleSight(), ConsoleSight(0.4)
                time.sleep(0.5)
                continue
            gx, gy, gw, gh = rect
            s = reader.scale_for(gh)

            state = None
            # once a tab is open, its slots tell when it closes; the title alone can flicker
            own = last_stash is None and self._title("stash", "Stash", rect, s, 0.5)
            if last_stash is None:
                guild = not own and self._title("stash", "Guild Stash", rect, s, 0.5)
            if last_stash is not None or own or guild:
                pw, ph = reader.panel_size(gh)
                rgb = screen.grab(gx, gy, min(pw, gw), min(ph, gh))
                if rgb is not None:
                    cx, cy = screen.cursor()
                    state = stash.look(rgb, s, (cx - gx, cy - gy))
            if state is None:
                stash = StashReader()
            else:
                state["guild"] = guild
            if state != last_stash:
                last_stash = state
                self.stash.emit(state)
            seen = bool(state is not None or own or guild)
            missed = 0 if seen else missed + 1          # the title can flicker: gone is what is missed twice
            if seen != any_stash and (seen or missed > 1):
                any_stash = seen
                self.stash_open.emit(seen)

            is_open = state is None and self._title("temple", "Temple Console", rect, s, 0.2 if was_open else 0.35)
            if is_open != was_open:
                was_open = is_open
                counter, counted = crystals.Console(), 0.0
                self.console_open.emit(is_open)
                glance, peek = ConsoleSight(), ConsoleSight(0.4)
            if is_open and (self.want_console or began - counted > 0.4):
                # only the board and the cards matter; skip the globes and the skill bar
                rgb = screen.grab(gx, gy, gw, gh)
                if rgb is not None:
                    if began - counted > 0.4:
                        counted = began
                        # the picture's top is not needed; an empty stand-in saves the work
                        low = np.zeros((gh, gw), np.float32)
                        low[int(gh * .9):] = luma(rgb[int(gh * .9):])
                        news = counter.look(crystals.read(low), crystals.paid(rgb))
                        if news:
                            self.crystals.emit(*news)
                if rgb is not None and self.want_console:       # the planner can be switched off; the crystals count all the same
                    small = luma(rgb[int(gh * .06):int(gh * .80):8, ::8])
                    if peek.look(small, began):
                        self._read_vault(rgb)
                    if self.fresh:
                        self.fresh, glance = False, ConsoleSight()
                    if glance.look(small, began, self.again):
                        self.again = False
                        self.console.emit((rgb, rect))
            beacons, soon = self.beacons, False
            if beacons:
                soon = beacons.busy(time.monotonic())       # a crystal may be taken any moment: no time for anything slow
            hides = is_open or state is None and self._panel(rect, s)
            # a picture of the whole game costs the game time as well: only while a panel that can be the map fills the screen
            if not hides or is_open or not self.want_map:
                sight = self._map_gone(sight)
            elif not soon:
                self._look_for_map(sight, rect)
            if hides != covered:
                covered = hides
                self.panel.emit(hides)
            if beacons and state is None and not hides:
                for _ in range(beacons.look(lambda x, y, w, h: screen.grab(gx + x, gy + y, w, h), gw, gh, time.monotonic())):
                    self.crystal_won.emit()
            # a calm pace: about 4 looks a second with a panel open or beside a beacon, 2 otherwise
            pause = 0.22 if state or is_open or soon else 0.45
            time.sleep(max(0.05, pause - (time.perf_counter() - began)))

    def _can_read(self):
        if self.eye is None:
            try:
                self.eye = uniques.Eye()
            except Exception as e:      # an old Windows without the text reader: do without
                print("text reader:", e, file=sys.stderr)
                self.eye = False
        return bool(self.eye)

    @staticmethod
    def _panel(rect, s):
        gx, gy, gw, _ = rect
        x, y, w, h = crystals.panel_box(gw, s)
        a = once(gx + x, gy + y, w, h)
        return a is not None and crystals.panel_open(luma(a), s)

    def _read_vault(self, rgb):
        if self._can_read():
            self.uniques = self.uniques or list(uniques.names())
            h = rgb.shape[0]
            lines = self.eye.read(luma(rgb[int(h * .04):int(h * .86)]))
            name = uniques.find(lines, self.uniques, h)
            if name is not None:
                if not name:
                    print("vault box without a known name:", uniques.text_of(lines), file=sys.stderr)
                self.vault.emit(name)

    def _map_gone(self, sight):
        if sight.shown:
            self.campaign.emit(None)
        return MapSight() if sight.shown else sight

    def _look_for_map(self, sight, rect):
        rgb = screen.grab(*rect)
        if rgb is None:
            return
        todo = sight.look(luma(rgb[::12, ::12]))
        if todo == "gone":
            self.campaign.emit(None)
        elif todo == "read":
            found = mapreader.find(rgb, lambda: not self.running or screen.game_rect() != rect, self.campaign.emit)
            sight.shown = found is not None
            self.campaign.emit(found)

    @staticmethod
    def _title(where, text, rect, s, needed):
        gx, gy, gw, gh = rect
        x, y, w, h = reader.title_box(where, gw, s)
        if where != "stash":                    # it lies in the place where _panel looks next
            a, b, wide, tall = crystals.panel_box(gw, s)
            once(gx + a, gy + b, wide, tall)
        a = once(gx + x, gy + y, w, h)
        return a is not None and reader.title_score(luma(a), text, s) >= needed
