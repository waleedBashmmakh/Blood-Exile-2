"""Rolls real items, one modifier at a time from the whole pool, and does what the adviser says. Shares no arithmetic
with it: this is how its promises are checked.

    python tests/craft_simulator.py "Sapphire Ring" "life t3, 2 res t3" 82 20      (base, wishes, item level, seconds)
"""
import json
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
import crafting
import itemtext
import sheet

PRICES = json.loads((HERE / "craft_prices.json").read_text(encoding="utf-8"))        # one day's, in Exalted Orbs


class Bench:
    def __init__(self, facts, base, words, level, seed=7):
        self.facts, self.base, self.level, self.dice = facts, base, level, random.Random(seed)
        self.adviser = crafting.Adviser(facts)
        self.adviser.MOST = 60
        self.pool = self.adviser.pool(base)
        self.goals, _ = itemtext.wish(words, self.pool, level)
        self.can = {}

    def blank(self):
        return itemtext.Item(self.pool.cls, "Normal", self.base, self.base, self.level)

    def rolls(self, floor):
        if floor not in self.can:
            out = []
            for lad in self.pool.ladders.values():
                fit = [m for m in lad.mods if m.level <= self.level]
                out += [m for m in fit if m.level >= floor] or fit[:1]
            self.can[floor] = out
        return self.can[floor]

    def room(self, it, side):
        return (1 if it.rarity == "Magic" else self.pool.most) - sum(a.side == side for a in it.affixes)

    def pick(self, it, floor, side=None, more=()):
        there = {f for a in it.affixes for f in a.mod.family} | {f for m in more for f in m.family}
        fit = [m for m in self.rolls(floor) if (m.side == side if side else self.room(it, m.side) > 0) and not m.family & there]
        return self.dice.choices(fit, [m.weight for m in fit])[0]

    def add(self, it, floor, side=None, kind=""):
        m = self.pick(it, floor, side)
        it.affixes.append(itemtext.Affix("", m.side, m, [], kind))

    def drop(self, it, side=None, lowest=False):
        fit = [a for a in it.affixes if a.kind != "fractured" and (not side or a.side == side)]
        a = min(fit, key=lambda a: a.mod.level) if lowest else self.dice.choice(fit)
        it.affixes.remove(a)
        return a

    def desecrate(self, it, use):
        _, _, _, floor, sure, luck, _ = next(b for b in self.facts["craft"]["bones"] if b[0] == use.items[0])
        side = use.side or (self.dice.choice(free) if (free := [s for s in ("prefix", "suffix") if self.room(it, s) > 0]) else self.drop(it).side)
        if self.room(it, side) <= 0:
            self.drop(it, side)
        lord = next((crafting.LORDS.index(o) for o in use.items if o in crafting.LORDS), None)
        there, _ = self.adviser.match(it, self.goals)
        best = None
        for _ in range(2 if "Omen of Abyssal Echoes" in use.items else 1):
            got = []
            for k in range(3):
                taken = {f for a in it.affixes for f in a.mod.family} | {f for m in got for f in m.family}
                deep = [m for m in self.pool.abyss if m.side == side and not m.family & taken]
                if k == 0 and lord is not None:
                    deep = [m for m in deep if m.lord == lord] or deep
                got.append(self.dice.choice(deep) if deep and (k == 0 and sure or self.dice.random() < luck) else self.pick(it, floor, side, got))
            best = next((m for i, g in enumerate(self.goals) if i not in there for m in got if g.met_by(m, self.pool)), None)
            if best:
                break
        it.affixes.append(itemtext.Affix("", side, best or self.dice.choice(got), [], "desecrated"))

    def reforge(self, it, use, there, flux):
        floor = next(m[3] for m in self.facts["craft"]["marks"] if m[0] == use.items[0])
        need = [g.side(self.pool) for i, g in enumerate(self.goals) if i not in there and i not in flux]
        wanted = [*there.values(), *flux.values()]
        bad = [a for a in it.affixes if a not in wanted and a.side in need]
        if len(bad) > use.count:
            bad = [a for s in set(need) for a in [b for b in bad if b.side == s][:need.count(s)]]
        for a in bad:
            it.affixes.remove(a)
        for a in bad:
            self.add(it, floor, a.side, "fractured")

    def once(self):
        """What one finished item really cost."""
        it, cost = self.blank(), 0.0
        while True:
            m, node, there, flux = self.adviser.look(it, self.goals, PRICES.get)
            if node == m.done:
                return cost
            use = m.use(node)
            cost += use.cost
            name = use.items[0] if use.items else ""
            rank = 1 if name.startswith("Greater ") else 2 if name.startswith("Perfect ") else 0
            magic, rare = crafting.FLOORS["magic"][rank], crafting.FLOORS["rare"][rank]
            if use.kind == "flux":
                return cost
            elif use.kind == "restart":
                it, cost = self.blank(), cost + crafting.BASE
            elif use.kind in ("transmute", "augment"):
                it.rarity = "Magic"
                self.add(it, magic)
            elif use.kind == "regal":
                it.rarity = "Rare"
                self.add(it, rare)
            elif use.kind == "alchemy":
                it.rarity, it.affixes = "Rare", []
                for _ in range(4):
                    self.add(it, 0)
            elif use.kind == "exalt":
                self.add(it, rare, use.side or None)
            elif use.kind == "chaos":
                self.drop(it, use.side or None, "Omen of Whittling" in use.items)
                self.add(it, rare)
            elif use.kind == "annul" and "Omen of Light" in use.items:
                it.affixes = [a for a in it.affixes if a.kind != "desecrated"]
            elif use.kind == "annul":
                self.drop(it, use.side or None)
            elif use.kind in ("essence", "swap"):
                out = next(o for n, _, o in self.pool.essences if n == name)
                mod = self.dice.choices([m for m, _ in out], [p for _, p in out])[0]
                if use.kind == "swap":
                    self.drop(it, use.side or (mod.side if self.room(it, mod.side) <= 0 else None))
                it.rarity = "Rare"
                it.affixes.append(itemtext.Affix("", mod.side, mod, [], "crafted", True))
            elif use.kind == "bone":
                self.desecrate(it, use)
            elif use.kind == "fracture":
                self.dice.choice([a for a in it.affixes if a.kind != "desecrated"]).kind = "fractured"
            elif use.kind == "mark":
                self.reforge(it, use, there, flux)
            else:
                raise ValueError(use.kind)

    def compare(self, seconds, least=0, most=100000):
        """(what was promised, what it really cost on average, how sure that is, how many items). A slow computer takes
        longer, until it has made the least number of items."""
        m = self.adviser._maker(self.base, self.level, self.goals, PRICES.get, 0, crafting.BASE)
        if m.trouble:
            raise ValueError(m.trouble)
        promised, got, end = float(m.V[m.zero]), [], time.time() + seconds
        while len(got) < most and (time.time() < end or len(got) < least and time.time() < end + 9 * seconds):
            got.append(self.once())
        mean = sum(got) / len(got)
        return promised, mean, (sum((x - mean) ** 2 for x in got) / max(1, len(got) - 1) / len(got)) ** .5, len(got)


if __name__ == "__main__":
    base, words, level, seconds = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4])
    said, real, sure, n = Bench(sheet.facts(), base, words, level).compare(seconds)
    print(f"{base} [{words}]: promised {said:.0f} Exalted Orbs, really {real:.0f} ± {sure:.0f} over {n} items")
