"""Asks the Python adviser many questions and writes its answers to cases/*.json, for the tests in Blood to compare.

    python blood/craft/cases.py                    all groups
    python blood/craft/cases.py rings jewels       only these
    python blood/craft/cases.py luck 500 40 out/   40 more by chance from seed 500, written to another folder

Prices are those of one day (tests/craft_prices.json). A question is an item, given modifier by modifier, and wishes.
Words and steps that come again and again are stored once and named by their number.

The answers are not those of crafting.py as it is, but with two things mended here (class Mended):
- some ways go round in circles for good, and then its equations have no answer or a senseless one; and what a state costs
  that nobody visits yet is only guessed by repetition. It may then stop at a dear way: 40,921 instead of 19,209 Exalted
  Orbs for a club, and rolling real items agrees with the lower one. Here circles are as dear as never, and the equations
  are solved for all states.
- between things that are equally good, the last digit of a number decided. Now the first one wins; also among the
  wishes that can be given up (class Steady).
Where crafting.py as it is ends at another cost, that stands beside the answer as "plain"; it must not be the lower one.
"""
import json
import os
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")       # several questions at once instead
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import numpy as np
from scipy.sparse import csc_matrix, identity
from scipy.sparse.linalg import splu

import crafting
import itemtext
import sheet

FACTS = sheet.facts()
PRICES = json.loads((ROOT / "tests" / "craft_prices.json").read_text(encoding="utf-8"))
LIFE, MANA, FIRE, COLD, LIGHTNING, CHAOS = "+# to maximum Life", "+# to maximum Mana", "+#% to Fire Resistance", "+#% to Cold Resistance", "+#% to Lightning Resistance", "+#% to Chaos Resistance"
ACC, INT, DEX, STR, RARITY, REGEN = "+# to Accuracy Rating", "+# to Intelligence", "+# to Dexterity", "+# to Strength", "#% increased Rarity of Items found", "#% increased Mana Regeneration Rate"
SPEED, PHYS, FLAT, ATTACK = "#% increased Movement Speed", "#% increased Physical Damage", "Adds # to # Physical Damage", "#% increased Attack Speed"
MELEE, PER_KILL, CLUB = "+# to Level of all Melee Skills", "Gain # Mana per enemy killed", "flat phys t1, +4 melee skills, attack speed t5"
D, FR, CR = "desecrated", "fractured", "crafted"

# group -> [(base, item level, rarity, [(sentence, tier, kind)], wishes, more)]
# more: stamp, base_cost, locked, unidentified, quality, prices (usual or none), waiting (a kind that has to be finished first),
# budget (as a part of what the whole costs)
ASKED = {
    "rings": [
        ("Sapphire Ring", 82, "Normal", [], "life t3, fire res t3, cold res t3", {}),
        ("Sapphire Ring", 82, "Normal", [], "life t2", {}),
        ("Sapphire Ring", 82, "Normal", [], "life t3, 2 res t3", {}),
        ("Sapphire Ring", 82, "Normal", [], "life t4, fire res t4", {"prices": "usual"}),
        ("Sapphire Ring", 82, "Normal", [], "life, blorp", {"prices": "none"}),
        ("Sapphire Ring", 12, "Normal", [], "life t8, fire res t7", {}),
        ("Sapphire Ring", 30, "Normal", [], "life t1", {}),
        ("Sapphire Ring", 81, "Rare", [(LIFE, 1, ""), (FIRE, 2, ""), (INT, 8, "")], "life t1, fire res t2", {}),
        ("Sapphire Ring", 81, "Rare", [(LIFE, 1, ""), (FIRE, 2, ""), (INT, 8, "")], "life t1, lightning res t2", {}),
        ("Sapphire Ring", 81, "Rare", [(LIFE, 1, ""), (FIRE, 2, ""), (INT, 8, "")], "life t1, fire res t2, mana t6", {"stamp": 5, "base_cost": 40.0}),
        ("Sapphire Ring", 81, "Rare", [(LIFE, 1, ""), (FIRE, 2, ""), (INT, 8, ""), (MANA, 10, ""), (ACC, 8, ""), (DEX, 8, "")], "life t1, fire res t2, mana t6", {}),
        ("Sapphire Ring", 81, "Rare", [(LIFE, 1, ""), (FIRE, 2, ""), (INT, 8, "")], "life t1, fire res t2, cold res t3, chaos res t3", {}),
        ("Sapphire Ring", 81, "Rare", [(LIFE, 1, ""), (FIRE, 2, ""), (INT, 8, "")], "life t2, fire res t3, cold res t5", {}),
        ("Sapphire Ring", 82, "Rare", [(LIFE, 5, FR), (MANA, 5, FR), (ACC, 5, FR)], "fire res t2, cold res t2", {}),
        ("Sapphire Ring", 82, "Rare", [(LIFE, 1, FR), (FIRE, 1, FR), (ACC, 5, ""), (DEX, 6, "")], "life t1, fire res t1, cold res t1", {}),
        ("Sapphire Ring", 82, "Rare", [(LIFE, 6, ""), (MANA, 9, ""), (FIRE, 6, ""), (COLD, 6, ""), (REGEN, 5, CR)], "life t1, mana t1, fire res t1, cold res t1, mana regen t1", {}),
        ("Sapphire Ring", 81, "Rare", [(LIFE, 1, ""), (FIRE, 2, ""), (INT, 8, FR)], "life t1, fire res t2, mana t4", {}),
        ("Sapphire Ring", 81, "Rare", [(LIFE, 1, CR), (FIRE, 2, ""), (INT, 8, "")], "life t1, fire res t2, chaos res t4", {}),
        ("Sapphire Ring", 81, "Rare", [(LIFE, 1, ""), (MANA, 7, CR), (FIRE, 2, ""), (INT, 8, "")], "life t4, mana t7, mana regen t2, chaos res t3", {}),
        ("Sapphire Ring", 82, "Magic", [(LIFE, 2, ""), (DEX, 7, "")], "life t2, fire res t3, chaos res t3", {}),
        ("Sapphire Ring", 82, "Rare", [(MANA, 9, "")], "blood", {}),
        ("Sapphire Ring", 82, "Rare", [("abyss s", 0, D), (LIFE, 1, ""), (COLD, 6, ""), (ACC, 5, ""), (MANA, 9, "")], "abyss s, life t1, chaos res t1, rarity t1", {}),
        ("Emerald Ring", 75, "Rare", [("abyss p", 0, D), (LIFE, 4, ""), (FIRE, 5, "")], "life t4, fire res t4, dex t4", {}),
        ("Emerald Ring", 80, "Rare", [(FIRE, 3, ""), (COLD, 3, "")], "2 res t3, life t3", {"budget": .5}),
        ("Sapphire Ring", 81, "Rare", [(LIFE, 1, ""), (FIRE, 2, ""), (INT, 8, "")], "life t1, fire res t2, chaos res t3, mana t4", {"budget": .3}),
        ("Sapphire Ring", 82, "Normal", [], "life t2, fire res t2, cold res t2", {"budget": .2}),
        ("Sapphire Ring", 82, "Normal", [], "life t2, 2 res t2", {"budget": .01}),
    ],
    "amulets": [
        ("Crimson Amulet", 74, "Normal", [], "life t1, +3 minion levels", {}),
        ("Crimson Amulet", 82, "Normal", [], "life, mana, es, spirit", {}),
        ("Crimson Amulet", 82, "Normal", [], "strength t1, +15 to strength and dexterity", {}),
        ("Crimson Amulet", 82, "Normal", [], "+3 minion levels, spirit 50", {}),
        ("Crimson Amulet", 80, "Normal", [], "spirit t2, life t3, all res t4", {}),
        ("Crimson Amulet", 80, "Rare", [(LIFE, 3, ""), (STR, 5, "")], "life t3, spirit t3, crit chance t3, rarity t3", {}),
        ("Heavy Belt", 82, "Normal", [], "life t3, 2 res t4", {}),
        ("Heavy Belt", 82, "Rare", [(LIFE, 2, ""), (FIRE, 7, ""), (STR, 6, "")], "life t2, cold res t3, chaos res t4", {}),
        ("Heavy Belt", 70, "Magic", [(FIRE, 4, "")], "life t5, fire res t4", {}),
    ],
    "armour": [
        ("Laced Boots", 82, "Normal", [], "ms t2, life t3, triple res t3", {}),
        ("Laced Boots", 78, "Normal", [], "ms t3, life t4, 2 res t4, chaos res t4", {}),
        ("Laced Boots", 80, "Rare", [(SPEED, 2, ""), (FIRE, 4, ""), (DEX, 6, ""), (LIFE, 9, "")], "ms t2, life t4, fire res t4, cold res t4", {"quality": 12}),
        ("Laced Boots", 82, "Rare", [(SPEED, 1, FR), (FIRE, 4, ""), (DEX, 6, "")], "ms t1, life t3, fire res t4", {"quality": 20}),
        ("Tattered Robe", 82, "Normal", [], "es t3, life t3, fire res t3", {}),
        ("Tattered Robe", 60, "Rare", [(INT, 4, ""), (COLD, 5, "")], "life t5, cold res t5", {}),
        ("Tattered Robe", 82, "Rare", [(LIFE, 5, "")], "life t5, fire res t2, cold res t2, lightning res t2", {"base_cost": 200.0}),
    ],
    "weapons": [
        ("Wooden Club", 82, "Normal", [], "% phys t4, flat phys t3", {}),
        ("Wooden Club", 82, "Normal", [], "% phys t1, attack speed, crit multi", {}),
        ("Wooden Club", 82, "Rare", [(PHYS, 3, ""), (ACC, 6, ""), (STR, 5, "")], "% phys t3, flat phys t3, attack speed t3", {}),
        ("Wooden Club", 82, "Rare", [(PHYS, 6, ""), (ATTACK, 2, "")], "% phys t2, attack speed t2", {}),
        ("Wooden Club", 82, "Rare", [(PHYS, 2, ""), (FLAT, 7, D), (ATTACK, 5, "")], "% phys t2, flat phys t4, attack speed t3", {}),
        ("Wooden Club", 40, "Magic", [(PHYS, 7, "")], "% phys t7, flat phys t6", {}),
        ("Akoyan Club", 82, "Rare", [(FLAT, 1, ""), (MELEE, 1, "")], CLUB, {"base_cost": 400.0}),
        ("Akoyan Club", 82, "Rare", [(MELEE, 1, ""), (ACC, 8, ""), (PER_KILL, 7, "")], CLUB, {"base_cost": 400.0}),
        ("Akoyan Club", 82, "Rare", [(ACC, 8, ""), (PER_KILL, 7, "")], CLUB, {"base_cost": 400.0}),
        ("Akoyan Club", 82, "Normal", [], CLUB, {"base_cost": 100.0, "budget": .3}),
    ],
    "states": [            # what stops the way, or ends it
        ("Sapphire Ring", 81, "Rare", [(LIFE, 1, "")], "life", {"locked": "Corrupted"}),
        ("Sapphire Ring", 81, "Unique", [], "life", {}),
        ("Sapphire Ring", 81, "Rare", [], "life", {"unidentified": True}),
        ("Sapphire Ring", 81, "Rare", [(LIFE, 1, "")], "life t1", {"waiting": "unrevealed"}),
        ("Sapphire Ring", 81, "Rare", [(LIFE, 1, "")], "life t1", {"waiting": "forgemark"}),
        ("Sapphire Ring", 81, "Rare", [(LIFE, 1, "")], "", {}),
        ("Sapphire Ring", 82, "Rare", [(LIFE, 3, "")], "life 100", {}),
    ],
}
KINDS = {"jewels": ("Jewels",), "luck": None}


def white(base, level, rarity="Normal"):
    return itemtext.Item(itemtext.Pool(FACTS, base).cls, rarity, base if rarity == "Normal" else "Test", base, level)


def affix(pool, m, kind, dice):
    """This modifier as it stands on an item, with numbers from its range."""
    values = [round(dice.uniform(a, b)) if float(a).is_integer() and float(b).is_integer() else a for _, r in m.parts for a, b in r]
    left = iter(values)
    text = "\n".join("".join(f"{next(left):g}" if c == "#" else c for c in t) for t, _ in m.parts)
    return itemtext.Affix(text, m.side, m, [float(v) for v in values], kind, kind == "crafted")


def find(pool, name, tier):
    if name in ("abyss s", "abyss p"):         # the first that only the Abyss has
        return next(l for l in pool.ladders.values() if not l.mods and l.special[0].source == "abyss" and l.side[0] == name[-1]).special[0]
    lad = next(l for l in pool.ladders.values() if l.texts == (name,) and l.mods)
    return lad.mods[min(tier, len(lad.mods)) - 1]


def given(row):
    """(item, wishes, stamp, price of a base, prices, budget) of one row above."""
    base, level, rarity, mods, words, more = row
    pool, dice, it = itemtext.Pool(FACTS, base), random.Random(1), white(base, level, rarity)
    it.affixes = [affix(pool, find(pool, n, t), k, dice) for n, t, k in mods]
    it.locked, it.unidentified, it.quality = more.get("locked", ""), more.get("unidentified", False), more.get("quality", 0)
    if "waiting" in more:
        it.affixes.append(itemtext.Affix("", "", None, [], more["waiting"]))
    goals = []
    for w in ("abyss s", "blood"):
        if words.startswith(w):
            lad = next(l for l in pool.ladders.values() if not l.mods and l.special[0].source == w.split()[0] and (w == "blood" and PRICES.get(l.special[0].vial) or l.side[0] == w[-1]))
            goals, words = [itemtext.Goal((lad.key,))], words[len(w):].lstrip(", ")
    goals += itemtext.wish(words, pool, level)[0] if words else []
    return it, goals, more.get("stamp", 0), more.get("base_cost", crafting.BASE), more.get("prices", ""), more.get("budget", 0)


def lucky(seed, classes=None):
    """A question by chance: any base, any modifiers on it, any wishes."""
    dice = random.Random(seed)
    first = {}
    for b, (g, _) in FACTS["affixes"]["bases"].items():
        if classes is None or FACTS["affixes"]["groups"][g][0] in classes:
            first.setdefault(g, b)
    base = dice.choice(sorted(first.values()))
    pool = itemtext.Pool(FACTS, base)
    level = dice.choice((82, 82, 82, 80, 75, 68, 45, 20))
    rarity = dice.choice(("Normal", "Magic", "Rare", "Rare", "Rare"))
    it = white(base, level, rarity)
    room = {"Normal": 0, "Magic": 1, "Rare": pool.most}[rarity]
    lads = [l for l in pool.ladders.values() if any(m.level <= level for m in l.mods)]
    kinds = [""] * 8
    if rarity == "Rare":
        kinds = [dice.choice(("", "", "", "", "crafted")), dice.choice(("", "", "fractured")), dice.choice(("", "", "", "desecrated"))] + [""] * 5
    for side in ("prefix", "suffix"):
        for _ in range(dice.randint(0, room)):
            there = {f for a in it.affixes for f in a.mod.family}
            fit = [m for l in lads for m in l.mods if m.side == side and m.level <= level and not m.family & there]
            if fit:
                it.affixes.append(affix(pool, dice.choice(fit), kinds.pop(0), dice))
    if rarity == "Magic" and not it.affixes:
        it.affixes.append(affix(pool, dice.choice(lads).mods[-1], "", dice))
    goals, taken, sides = [], set(), {"prefix": 0, "suffix": 0}
    for a in it.affixes:                       # some of what is there is wished
        if dice.random() < .45:
            lad = pool.ladder(a.mod)
            goals.append(itemtext.Goal((lad.key,), min(len(lad.mods), a.mod.tier + dice.choice((0, 0, 1))), 0, ""))
            taken |= a.mod.family
            sides[a.side] += 1
    for _ in range(dice.choice((1, 1, 2, 2, 3))):
        fit = [l for l in lads if not taken & frozenset().union(*(m.family for m in l.mods)) and sides[l.side] < pool.most]
        if not fit:
            break
        lad = dice.choice(fit)
        low = next(m for m in lad.mods if m.level <= level).tier
        goals.append(itemtext.Goal((lad.key,), min(len(lad.mods), low + dice.choice((0, 1, 2, 3))), 0, ""))
        taken |= frozenset().union(*(m.family for m in lad.mods + lad.special))
        sides[lad.side] += 1
    return it, goals, dice.choice((0, 7)), dice.choice((5.0, 5.0, 60.0)), "", dice.choice((0, .6, .25, .05))


class Mended(crafting.Maker):
    """crafting.Maker with sound equations; see the top of this file."""

    def _follow(self, pick, zero):
        a, b, p = self._sub(pick)
        c = np.zeros(self.nodes)
        c[self.owner] = self.cost[pick] / np.maximum(1 - self.loop[pick], 1e-9)
        ends = np.ones(self.nodes, bool)        # from where this way comes to an end at all
        ends[self.owner] = False
        while True:
            more = ends.copy()
            more[a[ends[b]]] = True
            if (more == ends).all():
                break
            ends = more
        p, c[~ends] = np.where(ends[a], p, 0), crafting.CAP          # round in circles for good: as dear as never
        to = np.where(b == self.again, self.nodes, b)
        M = csc_matrix((p, (a, to)), (self.nodes, self.nodes + 1))
        A, B = splu(identity(self.nodes, format="csc") - M[:, :-1]).solve(np.c_[c, M[:, -1].toarray()]).T
        B = np.clip(B, 0, 1)
        B[self.again] = 1
        if self.fresh is not None:
            return np.minimum(A + B * self.fresh, crafting.CAP)
        x = crafting.CAP if B[zero] > 1 - 1e-6 else (self.base_cost + A[zero]) / (1 - B[zero])
        return np.minimum(A + B * x, crafting.CAP)

    def _argmin(self, q, low):
        return super()._argmin(q, low * (1 + 1e-9))

    def solve(self, *args, **more):
        super().solve(*args, **more)
        self.V = round_10(self.V)
        return self


    def visits(self, start):
        times, again, own = super().visits(start)
        return times, again, float(round_10(own))


def round_10(x):
    size = 10.0 ** (9 - np.floor(np.log10(np.maximum(x, 1e-9))))       # ten digits: more are noise
    return np.round(x * size) / size


class Steady(crafting.Adviser):
    """crafting.Adviser where of equals the first one is given up, not one by chance."""

    def _sum_up(self, p, *args):
        super()._sum_up(p, *args)
        p.total = float(round_10(p.total))


PLAIN = crafting.Maker


class Store:
    """Words and steps, each kept once."""

    def __init__(self):
        self.words, self.steps = {}, {}

    def word(self, s):
        return self.words.setdefault(s, len(self.words))

    def step(self, s):
        row = (self.word(s.kind), self.word(s.title), self.word(s.text), tuple(map(self.word, s.items)), s.count, tuple(map(self.word, s.want)), number(s.chance), self.word(s.miss), tuple(map(self.word, s.miss_items)))
        return self.steps.setdefault(row, len(self.steps))

    def way(self, p):
        at = {id(a): n for n, a in enumerate(p.item.affixes)}
        return {
            "there": [[i, at[id(a)]] for i, a in p.there.items()], "flux": [[i, at[id(a)]] for i, a in p.flux.items()],
            "steps": [self.step(s) for s in p.steps], "needs": [[self.word(n), number(k)] for n, k in p.needs],
            "total": number(p.total), "own": number(p.own), "bases": number(p.bases), "base_cost": p.base_cost, "clicks": number(p.clicks),
            "done": p.done, "trouble": self.word(p.trouble), "other": [[number(m), [self.step(s) for s in steps]] for m, steps in p.other],
            "missed": [self.step(s) for s in p.missed], "ways": [[self.word(n), self.way(q)] for n, q in p.ways], "notes": [self.word(n) for n in p.notes],
            "cheaper": [[self.word(w), number(c), [wish(g) for g in less]] for w, c, less in p.cheaper]}

    def verdict(self, p):
        """Whether the item has failed, and what the budget is enough for. Wishes are [place in the list, tier]."""
        at = lambda goals: [[next(i for i, o in enumerate(p.goals) if o is g or o.keys == g.keys), g.tier] for g in goals]
        out, o = {"says": [self.word(crafting.verdict(p)[0]), crafting.verdict(p)[1]], "looked": p.looked, "within": [[number(c), at(goals), self.word(differs)] for c, goals, differs in p.within]}, p.odds
        if o:
            out["odds"] = [self.word(o.state), *map(number, (o.own, o.now, o.full, o.half, o.share)), [self.word(n) for n in o.without],
                           [number(o.near[0]), number(o.near[1]), [self.word(n) for n in o.near[2]], at(o.near[3])] if o.near else [], [[self.word(r.name), number(r.lose), number(r.after), r.final] for r in o.risks]]
        return out


def wish(g):
    return [list(g.keys), g.tier, g.least, g.text]


def number(x):
    return float(f"{float(x):.7g}")


def price_of(which):
    return {"": PRICES, "usual": crafting.USUAL, "none": {}}[which]


def ask(question, maker):
    it, goals, stamp, base_cost, which, part = question
    early, t, budget = [], time.perf_counter(), 0
    crafting.Maker = maker
    adviser = (Steady if maker is Mended else crafting.Adviser)(FACTS)
    try:
        if part:
            budget = number(adviser.plan(it, goals, price_of(which).get, stamp, base_cost, lambda: True).total * part)
        p = adviser.plan(it, goals, price_of(which).get, stamp, base_cost, lambda: False, lambda q: early.append([number(q.total), len(q.ways), int(q.odds is not None), len(q.within)]), budget)
    except AssertionError:                      # what craft_worker.py makes of it
        p = crafting.Plan(it, goals, base_cost=base_cost, trouble="I could not work this one out. Try other wishes, or copy the item again.", notes=["The odds of a step do not add up."])
    return p, early, time.perf_counter() - t


def answer(what):
    question = given(what) if isinstance(what, tuple) else lucky(*what)
    return question, ask(question, Mended), ask(question, PLAIN)


def write(path, asked):
    store, rows = Store(), []
    with ProcessPoolExecutor(3) as several:
        for (it, goals, stamp, base_cost, which, _), (p, early, seconds), (plain, _, before) in several.map(answer, asked):
            row = {"cls": it.cls, "rarity": it.rarity, "base": it.base, "level": it.level, "locked": it.locked, "unidentified": it.unidentified, "quality": it.quality,
                   "affixes": [[a.text, a.side, -1 if a.mod is None else a.mod.id, "" if a.mod is None else a.mod.source, a.values, a.kind, a.crafted] for a in it.affixes],
                   "goals": [wish(g) for g in goals], "stamp": stamp, "ask_cost": base_cost, "prices": which, "early": early, "budget": p.budget, "plan": store.way(p), **store.verdict(p)}
            mine, its = (q.total + crafting.CLICK * q.clicks for q in (p, plain))           # what is made as small as possible
            row["plain"] = [number(its)] if abs(its - mine) > .001 * mine else []
            rows.append(row)
            print(f"{seconds:6.2f} s, plain {before:6.2f} s  {it.base} {it.rarity} {it.level}  {len(goals)} wishes  {p.total:.0f} ex  {[n for n, _ in p.ways]}  {p.trouble[:60]}  {crafting.verdict(p)[0]}  {len(p.within)} within  {row['plain'] or ''}", flush=True)
    path.write_text(json.dumps({"cases": rows, "steps": list(store.steps), "words": list(store.words)}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")
    print(path.name, len(rows), "questions,", path.stat().st_size // 1000, "KB")


def names():
    """What the wishes of every kind of base are called, as one sum per base."""
    rows = []
    for base in {g: b for b, (g, _) in FACTS["affixes"]["bases"].items()}.values():
        pool, h = itemtext.Pool(FACTS, base), 0xcbf29ce484222325
        for l in pool.ladders.values():
            for tier in (1, max(1, len(l.mods))):
                goal = itemtext.Goal((l.key,), tier)
                for b in f"{crafting.short(goal, pool)}\n{crafting.tiny(goal, pool)}\n".encode():
                    h = (h ^ b) * 0x100000001b3 & 0xffffffffffffffff
        rows.append([base, f"{h:016x}"])
    chances = [k / 1000 for k in range(1001)] + [k / 1e6 for k in range(0, 3000, 7)] + [1 - k / 1e6 for k in range(0, 3000, 7)]
    (HERE / "cases" / "names.json").write_text(json.dumps({"names": rows, "percent": [[p, crafting.percent(p)] for p in chances[::5]]}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")


def main(args):
    if args[:1] == ["luck"] and len(args) > 1:
        first, many = int(args[1]), int(args[2])
        return write(Path(args[3]) / f"luck{first}.json", [[s] for s in range(first, first + many)])
    if not args or "names" in args:
        names()
    for name in [n for n in args if n != "names"] or not args and [*ASKED, *KINDS] or ():
        write(HERE / "cases" / f"{name}.json", ASKED.get(name) or [[s, KINDS[name]] for s in range(1, 13)])


if __name__ == "__main__":
    main(sys.argv[1:])
