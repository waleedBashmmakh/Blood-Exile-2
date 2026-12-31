"""Finds the cheapest way to the item the player wants, and says it step by step.

How it works: an item in the making is described by what counts, such as which wished modifiers are on it, how many
others are in the way, whether one is locked, crafted or desecrated. For every such state all currencies are tried
with their odds and today's prices, and the way that costs least on average is kept (a Markov decision process,
solved by policy iteration). So the advice holds for whatever comes out: copy the item again and the next step is known.

The rules are those of the game's own texts for 1.0; what the game does not publish is marked as an estimate.
"""
import itertools
import re
from dataclasses import dataclass, field, replace

import numpy as np

from itemtext import ELEMENTS, Goal, Pool

FLOORS = {"rare": (0, 35, 50), "magic": (0, 44, 70)}          # lowest modifier level of plain, Greater and Perfect currency
STRONG = ("", "Greater ", "Perfect ")
LORDS = ("Omen of the Liege", "Omen of the Blackblooded", "Omen of the Sovereign")      # Amanamu, Kurgal, Ulaman
FLUX = {"Fire": "Blazing Flux", "Cold": "Chilling Flux", "Lightning": "Crackling Flux"}
CLICK = 0.3             # what one use costs in time, in Exalted Orbs: stops advice like a thousand clicks to save one orb
CAP = 1e7
BASE = 5.0              # a new white base with the item level, in Exalted Orbs; the player can change it
USUAL = {               # in Exalted Orbs, for when no prices can be loaded: only their order matters
    "Orb of Transmutation": .3, "Greater Orb of Transmutation": .5, "Perfect Orb of Transmutation": 15, "Orb of Augmentation": .3, "Greater Orb of Augmentation": .5,
    "Perfect Orb of Augmentation": 70, "Regal Orb": 1, "Greater Regal Orb": 3, "Perfect Regal Orb": 21, "Exalted Orb": 1, "Greater Exalted Orb": 5, "Perfect Exalted Orb": 900,
    "Orb of Alchemy": 1, "Chaos Orb": 25, "Greater Chaos Orb": 70, "Perfect Chaos Orb": 1600, "Orb of Annulment": 190, "Fracturing Orb": 1400, "Divine Orb": 380}


@dataclass(eq=False)
class Use:
    """One thing to do, whatever state the item is in."""
    kind: str                   # transmute, augment, regal, alchemy, essence, exalt, chaos, annul, swap, bone, fracture, mark, restart
    items: tuple = ()           # what is used up, the orb first, then omens
    cost: float = 0
    goal: int = -1              # the wish it is about
    side: str = ""              # prefix or suffix, when only that side is touched
    count: int = 1              # how many of the first item


@dataclass(eq=False)
class Step:
    """One thing to do: what is shown as pictures, and the words for when the player points at it."""
    kind: str
    title: str
    text: str = ""
    items: tuple = ()           # the orb first, then the omens to make active
    count: int = 1              # so many of the first one
    want: list = field(default_factory=list)        # what it is hoped to bring, in very few words
    chance: float = 1
    miss: str = ""              # when it goes wrong: again, base (take a new one), then (use miss_items)
    miss_items: tuple = ()


POOR, GONE, HALF = .05, .01, .45        # a chance too small to count on; one that is as good as none; what still counts as half the value


@dataclass(eq=False)
class Odds:
    """What this very item is still good for, without taking a new base."""
    own: float                  # the chance that it gets everything that is wished
    state: str = "goal"         # new: a white base; goal: it can get there; half: no more, but to something worth half; near: only to something less; failed: it is no better than a new base
    now: float = 0              # what it would cost to get one as far as this one, in Exalted Orbs
    full: float = 0             # what a finished one costs on average, with its base
    half: float = 0             # the chance that it becomes something worth about half of a finished one, or more
    share: float = 0            # what that would be worth, as a part of a finished one
    without: list = field(default_factory=list)     # the wishes it lacks then, in few words
    near: tuple = ()            # the closest this item can get: (chance, what that is worth as a part, the wishes it lacks, the wishes to go for)
    risks: list = field(default_factory=list)       # [Risk]


@dataclass(eq=False)
class Risk:
    """What an orb that can ruin something would do now."""
    name: str
    lose: float                 # the chance that something wished for goes
    after: float                # what the item is worth then on average, in Exalted Orbs
    final: bool = False         # nothing can be changed afterwards


@dataclass(eq=False)
class Plan:
    item: object = None
    goals: list = field(default_factory=list)
    there: dict = field(default_factory=dict)       # wish -> the modifier on the item that fills it
    flux: dict = field(default_factory=dict)        # wish -> the wrong element that will become it
    steps: list = field(default_factory=list)
    needs: list = field(default_factory=list)       # [(what, how many on average)], the dearest first
    total: float = 0                                # Exalted Orbs, on average
    own: float = 1                                  # the chance that this very item gets there
    bases: float = 0                                # new bases needed on average
    base_cost: float = 0
    done: bool = False
    trouble: str = ""                               # why there is no way
    clicks: float = 0                               # uses on average
    other: list = field(default_factory=list)       # [(what it costs more, steps)]: other good things to do now
    missed: list = field(default_factory=list)      # the steps when the first one goes wrong
    ways: list = field(default_factory=list)        # [(name, Plan)] of other ways to go about it
    notes: list = field(default_factory=list)
    cheaper: list = field(default_factory=list)     # [(what to give up, total then, wishes)]
    budget: float = 0                               # what the player can spend, in Exalted Orbs; 0: not said
    within: list = field(default_factory=list)      # what that is enough for: [(total then, wishes, how they differ)], the best first
    looked: bool = False                            # that is all of them
    odds: object = None                             # Odds: whether this item has failed; None while that is worked out

    def packed(self):
        """A copy that can go through a pipe: modifiers on the item are named by their number."""
        at = {id(a): n for n, a in enumerate(self.item.affixes)}
        number = lambda d: {i: at[id(a)] for i, a in d.items() if id(a) in at}
        return replace(self, item=None, there=number(self.there), flux=number(self.flux), needs=[(n, float(k)) for n, k in self.needs],
                       ways=[(name, q.packed()) for name, q in self.ways])

    def unpacked(self, item):
        return replace(self, item=item, there={i: item.affixes[n] for i, n in self.there.items()}, flux={i: item.affixes[n] for i, n in self.flux.items()},
                       ways=[(name, q.unpacked(item)) for name, q in self.ways])


class Stopped(Exception):
    """Another question came in; this one does not matter any more."""


class Maker:
    """All ways to craft one kind of base at one item level towards a set of wishes."""

    def __init__(self, pool, facts, ilvl, goals, price, base_cost=BASE, dead=(0, 0), crafted=False, fresh=None, click=CLICK, stop=None):
        self.click, self.stop = click, stop or (lambda: False)
        self.pool, self.facts, self.ilvl, self.goals, self.price, self.base_cost = pool, facts, ilvl, goals, price, base_cost
        self.most = pool.most
        self.room = {"prefix": pool.most - dead[0], "suffix": pool.most - dead[1]}       # without what is locked and unwanted
        self.dead, self.has_crafted, self.fresh = sum(dead), crafted, fresh
        self.sides = [g.side(pool) for g in goals]
        self.P = [i for i, s in enumerate(self.sides) if s == "prefix"]
        self.S = [i for i, s in enumerate(self.sides) if s == "suffix"]
        self.fams, self.accept, self.trouble = [], [], ""
        for g in goals:
            lads = g.ladders(pool)
            self.fams.append(frozenset().union(*(m.family for l in lads for m in l.mods + l.special)))
            self.accept.append([m for l in lads for m in l.mods if g.met_by(m, pool) and m.level <= ilvl])
        self._weights()
        self._routes()

    # ---------- the odds ----------
    def _weights(self):
        """For every floor: how likely each wish is, and how much is left of the pool when it is already there."""
        pool, ilvl = self.pool, self.ilvl
        floors = sorted({f for l in FLOORS.values() for f in l} | {40})
        self.w, self.fam, self.all, self.mean = {}, {}, {}, {}
        lads = [l for l in pool.ladders.values() if l.mods]
        for f in floors:
            can = {}
            for l in lads:
                ok = [m for m in l.mods if m.level <= ilvl]
                # the game: "except if a specific Modifier type would be excluded entirely"
                can[l.key] = [m for m in ok if m.level >= f] or ok[:1]
            every = [m for v in can.values() for m in v]
            ids = {m.id for m in every}
            for side in ("prefix", "suffix"):
                mine = [m for m in every if m.side == side]
                self.all[f, side] = sum(m.weight for m in mine) or 1e-9
                by = {}
                for m in mine:
                    by[m.family] = by.get(m.family, 0) + m.weight
                self.mean[f, side] = sum(x * x for x in by.values()) / self.all[f, side]     # what one other modifier takes out of the pool
            for i in range(len(self.goals)):
                self.w[f, i] = sum(m.weight for m in self.accept[i] if m.id in ids)
                self.fam[f, i] = sum(m.weight for m in every if m.family & self.fams[i] and m.side == self.sides[i]) / len(self.goals[i].keys)     # of several, one is there
        # a random modifier can be a weak one of a wished kind, and then it keeps the good one out: how often that is
        self.weak = []
        for i in range(len(self.goals)):
            k, side = len(self.goals[i].keys), self.sides[i]
            share = [(self.fam[f, i] - self.w[f, i] / k) / max(self.all[f, side] - sum(self.w[f, j] for j in range(len(self.goals)) if self.sides[j] == side), 1) for f in (0, 35)]
            self.weak.append(min(max(sum(share) / 2, 0), .6))
        # two wishes that the same modifier would fill: one roll fills only one of them
        self.shared = [[j for j in range(len(self.goals)) if j != i and self.goals[j].keys == self.goals[i].keys] for i in range(len(self.goals))]
        # a wrong element can be turned into the right one
        self.turn = {}
        keys = {e: pool.resistance(e).key for e in ELEMENTS if pool.resistance(e)}
        named = {i: e for i, g in enumerate(self.goals) for e, k in keys.items() if g.keys == (k,)}
        others = [e for e in keys if e not in named.values()]
        if named and others and not any(len(g.keys) > 1 for g in self.goals):
            for i, e in named.items():
                p = self.price(FLUX[e])
                if p is not None:
                    times = 1 if len(named) == 1 else 2     # beside another resistance it turns the wrong one half of the time
                    self.turn[i] = (e, p * times, others, times)
        for i, (e, p, others, _) in self.turn.items():
            for f in floors:
                extra = 0
                for o in others:                        # the same rule as above: when nothing reaches the floor, only the best can come
                    ok = [m for m in pool.ladders[keys[o]].mods if m.level <= ilvl]
                    extra += sum(m.weight for m in [m for m in ok if m.level >= f] or ok[:1] if m.tier <= self.goals[i].tier)
                self.w[f, i, "turn"] = extra

    def _cost(self, *names):
        out = 0
        for n in names:
            p = self.price(n)
            if p is None:
                return None
            out += p
        return out + self.click

    def _routes(self):
        """Essences, bones and the like that can give a wish for certain or nearly."""
        pool = self.pool
        self.sure = []              # (wish, name, swaps, chance)
        for i, g in enumerate(self.goals):
            best = {}
            for name, swap, out in pool.essences:
                p = sum(c for m, c in out if g.met_by(m, pool))
                if p and self._cost(name) is not None:
                    k = (swap, p > .99)
                    if k not in best or self._cost(name) / p < best[k][0]:
                        best[k] = (self._cost(name) / p, name, p)
            self.sure += [(i, name, swap, p) for (swap, _), (_, name, p) in best.items()]
        self.deep = {i: [m for m in pool.abyss if g.met_by(m, pool)] for i, g in enumerate(self.goals)}
        self.vials = {i: [m for m in pool.blood if g.met_by(m, pool)] for i, g in enumerate(self.goals)}
        for i, g in enumerate(self.goals):
            if not (self.accept[i] or self.deep[i] or self.vials[i] or any(s[0] == i for s in self.sure)):
                self.trouble = self.trouble or self._why(i)
        for side, mine in (("prefixes", self.P), ("suffixes", self.S)):
            if len(mine) > self.most:
                self.trouble = f"That is {len(mine)} {side}, and an item has room for {self.most}. Take one away."
        fams = [f for i in range(len(self.goals)) if not self.shared[i] for f in self.fams[i]]
        if len(fams) != len(set(fams)) and not self.trouble:
            twice = next(f for f in fams if fams.count(f) > 1)
            two = [g.label(pool)[0] for i, g in enumerate(self.goals) if twice in self.fams[i]]
            self.trouble = f"“{two[0]}” and “{two[1]}” can never be on one item together. Take one away."
        only = [i for i in range(len(self.goals)) if not self.accept[i]]
        low = next((i for i in only if any(l.mods for l in self.goals[i].ladders(pool))), None)
        if len(only) > 1 and low is not None:
            self.trouble = self.trouble or self._why(low)
        if len([i for i in only if self.deep[i]]) > 1 and not self.trouble:
            self.trouble = "Two of these come only from the Abyss, and an item takes one Desecrated modifier."
        if len([i for i in only if not self.deep[i] and not self.vials[i]]) > 1 and not self.trouble:
            self.trouble = "Two of these come only from Essences or Alloys, and an item takes one Crafted modifier."
        if len([i for i in only if self.vials[i] and not self.deep[i]]) > 1 and not self.trouble:
            self.trouble = "Two of these come only from Bloodvials, and an item takes one."

    def _why(self, i):
        g, lads = self.goals[i], self.goals[i].ladders(self.pool)
        name, tier = g.label(self.pool)
        low = min((m.level for l in lads for m in l.mods if m.tier <= g.tier), default=0)
        best = lads[0].best(self.ilvl)
        if low > self.ilvl:
            return f"“{name}” needs item level {low}; this item is {self.ilvl}." + (f" The best it can get is T{best.tier}." if best else "")
        return f"There is no way to put “{name}” on this base that can be bought right now."

    # ---------- the states ----------
    def _states(self, special):
        """special: [(side, blocked wishes, crafted)] of modifiers in the way on the item as it is now."""
        n, L = len(self.goals), self.most
        self.special, self.never = special[:4], frozenset(i for x in special[4:] for i in x[1])
        special = self.special
        routes = sorted({i for i, _, _, _ in self.sure}, key=lambda i: self.w[35, i] / self.all[35, self.sides[i]])
        self.cand = routes[:3]                                  # wishes that may be the crafted one
        if self.made is not None and self.made not in self.cand:
            self.cand.append(self.made)
        hard = sorted(range(n), key=lambda i: self.w[35, i] / self.all[35, self.sides[i]])
        self.lockable = sorted(hard[:4]) if self.may_lock else []
        locks = len(self.lockable) + 3 if self.may_lock else 1          # none, one of these wishes, another prefix, another suffix
        half = {}
        for name, mine in (("prefix", self.P), ("suffix", self.S)):
            half[name] = [(sum(1 << i for i in c), len(c), j) for k in range(len(mine) + 1) for c in itertools.combinations(mine, k) for j in range(self.room[name] - k + 1)]
        self.turned = sorted(self.turn)                         # wishes that may be there as a wrong element
        rows = [(0,) * 9]                                       # rarity, wishes there, others P, others S, desecrated, locked, crafted, special, waiting for a Flux
        bits = range(1 << len(special))
        spec = [[sum(1 for k, x in enumerate(special) if b >> k & 1 and x[0] == s) for s in ("prefix", "suffix")] for b in bits]
        stop = [frozenset(i for k, x in enumerate(special) if b >> k & 1 for i in x[1]) for b in bits]
        for (mp, np_, jp), (ms, ns_, js) in itertools.product(half["prefix"], half["suffix"]):
            m = mp | ms
            for b in bits:
                if spec[b][0] > jp or spec[b][1] > js or any(m >> i & 1 for i in stop[b]):
                    continue
                wrong = [0] + [k + 1 for k, i in enumerate(self.turned) if m >> i & 1]
                if np_ + jp <= min(1, self.room["prefix"]) and ns_ + js <= min(1, self.room["suffix"]) and np_ + ns_ + jp + js:
                    rows += [(1, m, jp, js, 0, 0, 0, b, x) for x in wrong]
                for d in range(4):
                    if d == 1 and not m or d == 2 and jp <= spec[b][0] or d == 3 and js <= spec[b][1]:
                        continue
                    bad = [k for k, j, there in ((locks - 2, jp, spec[b][0] + (d == 2)), (locks - 1, js, spec[b][1] + (d == 3))) if j > there] if self.may_lock else []
                    for f in [0] + [k + 1 for k, i in enumerate(self.lockable) if m >> i & 1] + bad:
                        for c in [0] + [k + 1 for k, i in enumerate(self.cand) if m >> i & 1]:
                            # a sure modifier or a locked one is never the wrong element
                            rows += [(2, m, jp, js, d, f, c, b, x) for x in wrong if not x or (not 0 < f <= len(self.lockable) or self.lockable[f - 1] != self.turned[x - 1]) and (not c or self.cand[c - 1] != self.turned[x - 1])]
        a = np.array(rows, dtype=np.int64)
        self.R, self.M, self.JP, self.JS, self.D, self.F, self.C, self.U, self.X = a.T
        self.count = len(rows)
        self.radix = (3, 1 << n, L + 1, L + 1, 4, locks, len(self.cand) + 1, 1 << len(special), len(self.turned) + 1)
        self.at = np.full(int(np.prod(self.radix)), -1, dtype=np.int64)
        self.at[self._code(*a.T)] = np.arange(self.count)
        self.has = [(self.M >> i & 1).astype(bool) for i in range(n)]
        self.NS = sum(self.has[i] for i in self.S) if self.S else np.zeros(self.count, dtype=int)
        self.NP = sum(self.has[i] for i in self.P) if self.P else np.zeros(self.count, dtype=int)
        self.NP, self.NS = self.NP.astype(int), self.NS.astype(int)
        self.open = {"prefix": self.NP + self.JP < np.where(self.R == 1, min(1, self.room["prefix"]), self.room["prefix"]), "suffix": self.NS + self.JS < np.where(self.R == 1, min(1, self.room["suffix"]), self.room["suffix"])}
        self.junk = {"prefix": self.JP, "suffix": self.JS}
        self.clear = [(1 - self.weak[i]) ** self.junk[self.sides[i]] for i in range(n)]      # the chance that nothing keeps it out
        self.bit = [(self.U >> k & 1).astype(bool) for k in range(len(special))]
        self.blocked = [np.any([self.bit[k] for k, x in enumerate(special) if i in x[1]], axis=0) if any(i in x[1] for x in special) else np.full(self.count, i in self.never) for i in range(n)]
        self.crafted = (self.C > 0) | self.has_crafted
        for k, x in enumerate(special):
            if x[2]:
                self.crafted = self.crafted | self.bit[k]
        self.full = (1 << n) - 1
        self.locked = [np.isin(self.F, [k + 1 for k, j in enumerate(self.lockable) if j == i]) | (i in self.start_locked) for i in range(n)]
        self.stuck = {"prefix": (self.F == locks - 2) & self.may_lock, "suffix": (self.F == locks - 1) & self.may_lock}      # another modifier is locked there
        # which wish is the desecrated one: known when only the Abyss can give it, else any of them
        deep = [i for i in range(n) if self.deep[i] and not self.accept[i]]
        loose = np.maximum(sum((self.has[i] & ~self.locked[i]).astype(int) for i in range(n)), 1) if n else 1
        sure = np.any([self.has[i] for i in deep], axis=0) if deep else np.zeros(self.count, bool)
        self.dark = [np.where(self.D == 1, np.where(sure, float(i in deep) * self.has[i], 1 / loose), 0.0) for i in range(n)]

    def _code(self, *parts):
        out = 0
        for p, r in zip(parts, self.radix):
            out = out * r + p
        return out

    def _to(self, **new):
        """The index of the state after a change; -1 where it makes no sense."""
        v = [new.get(k, old) for k, old in zip("RMPSDFCUX", (self.R, self.M, self.JP, self.JS, self.D, self.F, self.C, self.U, self.X))]
        good = np.ones(self.count, bool)
        for x, r in zip(v, self.radix):
            good &= (np.asarray(x) >= 0) & (np.asarray(x) < r)
        code = self._code(*[np.where(good, x, 0) for x in v])
        return np.where(good, self.at[code], -1)

    # ---------- what can happen ----------
    def _add(self, floor, only=None):
        """[(chance, next state, extra cost, wish or -1)] of adding one random modifier."""
        tot, parts = np.zeros(self.count), []
        left = {}
        for side, mine in (("prefix", self.P), ("suffix", self.S)):
            if only and side != only:
                continue
            t = self.all[floor, side] - self.junk[side] * self.mean[floor, side] - sum(self.fam[floor, i] * self.has[i] for i in mine)
            left[side] = np.where(self.open[side], np.maximum(t, self.all[floor, side] * .05), 0)
            tot = tot + left[side]
        for side, mine in (("prefix", self.P), ("suffix", self.S)):
            if side not in left:
                continue
            hit, first = np.zeros(self.count), len(parts)
            for i in mine:
                can = self.open[side] & ~self.has[i] & ~self.blocked[i]
                w = self._wished(floor, i)
                nxt = self._to(M=self.M | 1 << i)
                p = np.where(can, w, 0.0)
                parts.append([p, nxt, 0.0, i])
                hit = hit + p
                if (floor, i, "turn") in self.w and self.w[floor, i, "turn"]:
                    share = np.maximum(sum((~self.has[t]).astype(int) for t in self.turned), 1)         # it goes to one of those still missing
                    q = np.where(can & (self.X == 0), self.w[floor, i, "turn"] / share, 0.0)
                    parts.append([q, self._to(M=self.M | 1 << i, X=0 * self.X + self.turned.index(i) + 1), 0.0, i])
                    hit = hit + q
            fit = np.where(hit > left[side], left[side] / np.maximum(hit, 1e-12), 1.0)      # what is left of a small pool is an estimate
            for part in parts[first:]:
                part[0] = part[0] * fit
            hit = hit * fit
            parts.append([left[side] - hit, self._to(P=self.JP + 1) if side == "prefix" else self._to(S=self.JS + 1), 0.0, -1])
        safe = np.where(tot > 0, tot, 1)
        return [(p / safe, nxt, x, i) for p, nxt, x, i in parts]

    def _wished(self, floor, i):
        """The weight of all that would fill a wish now, for every state."""
        w, twins = self.w[floor, i] * self.clear[i], self.shared[i]
        if twins:       # the first of them that is missing takes the roll; what is there already cannot come again
            there = sum(self.has[j].astype(int) for j in twins)
            before = np.all([self.has[j] for j in twins if j < i], axis=0) if any(j < i for j in twins) else np.ones(self.count, bool)
            w = w * np.maximum(1 - there / len(self.goals[i].keys), 0) * before
        return w

    def _remove(self, only=None):
        """[(chance, next state)] of removing one random modifier, and how many there are to choose from."""
        out, n = [], np.zeros(self.count)
        for side, mine in (("prefix", self.P), ("suffix", self.S)):
            if only and side != only:
                continue
            n = n + self.junk[side] - self.stuck[side] + sum((self.has[i] & ~self.locked[i]).astype(int) for i in mine)
        safe = np.where(n > 0, n, 1)
        for side, mine in (("prefix", self.P), ("suffix", self.S)):
            if only and side != only:
                continue
            for i in mine:
                p = np.where(self.has[i] & ~self.locked[i], 1 / safe, 0.0)
                c = np.where(np.isin(self.C, [k + 1 for k, j in enumerate(self.cand) if j == i]), 0, self.C)
                w = np.where(np.isin(self.X, [k + 1 for k, j in enumerate(self.turned) if j == i]), 0, self.X)
                was = self.dark[i]              # it may have been the desecrated one
                gone = self.M & ~(1 << i)
                stay = np.where((self.D == 1) & (gone == 0), 1.0, was)
                out.append((p * (1 - stay), self._to(M=gone, C=c, X=w)))
                out.append((p * stay, self._to(M=gone, C=c, X=w, D=0 * self.D)))
            j = self.junk[side] - self.stuck[side]
            down = {"P": self.JP - 1} if side == "prefix" else {"S": self.JS - 1}
            rest = j.astype(float)
            for k, x in enumerate(self.special):
                if x[0] == side:
                    out.append((np.where(self.bit[k], 1 / safe, 0.0), self._to(U=self.U & ~(1 << k), **down)))
                    rest = rest - self.bit[k]
            des = self.D == (2 if side == "prefix" else 3)
            out.append((np.where(des, 1 / safe, 0.0), self._to(D=0 * self.D, **down)))
            rest = rest - des
            out.append((np.maximum(rest, 0) / safe, self._to(**down)))
        return out, n

    def _weakest(self):
        """The same for the Omen of Whittling: the modifier of the lowest level goes."""
        out = []
        floor = 35
        levels = [round(sum(m.level * m.weight for m in a) / sum(m.weight for m in a)) if a else 65 for a in self.accept]
        low = np.full(self.count, 999.0)
        for i, l in enumerate(levels):
            low = np.where(self.has[i] & ~self.locked[i], np.minimum(low, l), low)
        under = {l: self._share_below(l, floor) for l in set(levels) | {999.0}}
        q = np.select([low == l for l in under], [under[l] for l in under], 1.0)
        j = self.JP + self.JS - self.stuck["prefix"] - self.stuck["suffix"]
        first = np.where(j > 0, 1 - (1 - q) ** np.maximum(j, 0), 0.0)      # one of the others is lower than every wish
        taken = np.zeros(self.count, bool)
        for i, l in enumerate(levels):
            mine = self.has[i] & ~self.locked[i] & (low == l) & ~taken
            taken |= mine
            c = np.where(np.isin(self.C, [k + 1 for k, x in enumerate(self.cand) if x == i]), 0, self.C)
            w = np.where(np.isin(self.X, [k + 1 for k, x in enumerate(self.turned) if x == i]), 0, self.X)
            gone = self.M & ~(1 << i)
            out.append((np.where(mine, 1 - first, 0.0), self._to(M=gone, C=c, X=w, D=np.where((self.D == 1) & (gone == 0), 0, self.D))))
        _, n = self._remove()
        share = np.where(j > 0, first / np.maximum(j, 1), 0.0)
        for side, down in (("prefix", {"P": self.JP - 1}), ("suffix", {"S": self.JS - 1})):
            r = (self.junk[side] - self.stuck[side]).astype(float)
            for k, x in enumerate(self.special):
                if x[0] == side:
                    out.append((np.where(self.bit[k], share, 0.0), self._to(U=self.U & ~(1 << k), **down)))
                    r = r - self.bit[k]
            des = self.D == (2 if side == "prefix" else 3)
            out.append((np.where(des, share, 0.0), self._to(D=0 * self.D, **down)))
            out.append((np.maximum(r - des, 0) * share, self._to(**down)))
        return out, n

    def _share_below(self, level, floor):
        w = b = 0.0
        for l in self.pool.ladders.values():
            ok = [m for m in l.mods if m.level <= self.ilvl]
            for m in [m for m in ok if m.level >= floor] or ok[:1]:
                w += m.weight
                b += m.weight * (m.level < level)
        return b / w if w else 1.0

    # ---------- all there is to do ----------
    def _build(self):
        n = self.count
        again, done = 4 * n, 4 * n + 1              # a new base; all wishes there
        self.nodes = 4 * n + 2
        uses, rows = [], []                         # rows: (use, state, next, chance, extra)
        self.uses = uses

        def put(use, legal, outs, start=0):
            """outs: [(chance, next node, extra)]; legal: states where it can be done."""
            legal = np.nonzero(legal)[0]
            if not len(legal):
                return
            u = len(uses)
            uses.append(use)
            for o in outs:
                p, nxt = o[0], o[1]
                extra = o[2] if len(o) > 2 else 0.0
                p = np.broadcast_to(p, (n,))[legal]
                nxt = np.broadcast_to(nxt, (n,))[legal]
                ok = p > 1e-12
                if ok.any():
                    rows.append((np.full(ok.sum(), u), start + legal[ok], nxt[ok], p[ok], np.full(ok.sum(), float(extra))))

        def virt(s, idx):
            return np.where(idx >= 0, (1 + s) * n + idx, -1)
        go = self.M != self.full
        finished = ~go & (self.X == 0)
        for k, i in enumerate(self.turned):
            put(Use("flux", (FLUX[self.turn[i][0]],), self.turn[i][1] + self.click, i, count=self.turn[i][3]), ~go & (self.X == k + 1), [(1.0, np.full(n, done))])
        rare, magic, normal = (self.R == 2) & go, (self.R == 1) & go, (self.R == 0) & (self.fresh is None)      # a new base is worked out on its own
        room = self.open["prefix"] | self.open["suffix"]
        here = np.arange(n)
        # adding by floor: a place of its own, so that chaos and the like can lead there
        for s in range(3):
            for r, legal in (("rare", rare), ("magic", magic)):
                f = FLOORS[r][s]
                if self.ilvl >= f:
                    put(Use("add", cost=0), legal & room, self._add(f), start=(1 + s) * n)
        blank = {1: self._blank(1), 2: self._blank(2)}
        for s in range(3):
            c = self._cost(STRONG[s] + "Orb of Transmutation")
            if c is not None and self.ilvl >= FLOORS["magic"][s]:
                put(Use("transmute", (STRONG[s] + "Orb of Transmutation",), c), normal, [(p, nxt, x) for p, nxt, x, _ in blank[1][s]])
            c = self._cost(STRONG[s] + "Orb of Augmentation")
            if c is not None and self.ilvl >= FLOORS["magic"][s]:
                put(Use("augment", (STRONG[s] + "Orb of Augmentation",), c), magic & room, [(1.0, virt(s, here))])
            c = self._cost(STRONG[s] + "Regal Orb")
            if c is not None and self.ilvl >= FLOORS["rare"][s]:
                put(Use("regal", (STRONG[s] + "Regal Orb",), c), magic, [(1.0, virt(s, self._to(R=0 * self.R + 2)))])
        c = self._cost("Orb of Alchemy")
        if c is not None and not self.dead:
            four = self._four(blank[2][0])
            put(Use("alchemy", ("Orb of Alchemy",), c), normal | magic, four)
        for i, name, swap, p in self.sure:
            if i not in self.cand:
                continue
            free = go & ~self.has[i] & ~self.blocked[i] & ~self.crafted
            k = self.cand.index(i) + 1
            if not swap:
                nxt = self._to(R=0 * self.R + 2, M=self.M | 1 << i, C=0 * self.C + k)
                put(Use("essence", (name,), self._cost(name), i), magic & free & (nxt >= 0), [(p, nxt), (1 - p, np.full(n, again))])
            else:
                side = self.sides[i]
                for omen, only in ((None, None), ("Omen of Sinistral Crystallisation", "prefix"), ("Omen of Dextral Crystallisation", "suffix")):
                    c = self._cost(name) if not omen else self._cost(name, omen)
                    if c is None:
                        continue
                    # its own side full: the one that goes is from there
                    if only and only != side:
                        cases = [(rare & free & self.open[side], only)]
                    elif only:
                        cases = [(rare & free & self.open[side], only)]
                    else:
                        cases = [(rare & free & self.open[side], None), (rare & free & ~self.open[side], side)]
                    for legal, where in cases:
                        out, m = self._remove(where)
                        put(Use("swap", (name,) + ((omen,) if omen else ()), c, i, only or ""), legal & (m > 0),
                            [(q * p, self._then(nxt, i, k)) for q, nxt in out] + [(1 - p, np.full(n, again))])
        for s in range(3):
            if self.ilvl < FLOORS["rare"][s]:
                continue
            ex, ch = STRONG[s] + "Exalted Orb", STRONG[s] + "Chaos Orb"
            c = self._cost(ex)
            if c is not None:
                put(Use("exalt", (ex,), c), rare & room, [(1.0, virt(s, here))])
            for omen, side in (("Omen of Sinistral Exaltation", "prefix"), ("Omen of Dextral Exaltation", "suffix")):
                c = self._cost(ex, omen)
                other = "suffix" if side == "prefix" else "prefix"
                if c is not None:
                    put(Use("exalt", (ex, omen), c, side=side), rare & self.open[side] & self.open[other], [(p, nxt, x) for p, nxt, x, _ in self._add(FLOORS["rare"][s], side)])
            for omen, side in ((None, None), ("Omen of Sinistral Erasure", "prefix"), ("Omen of Dextral Erasure", "suffix")):
                c = self._cost(ch) if not omen else self._cost(ch, omen)
                if c is None:
                    continue
                out, m = self._remove(side)
                put(Use("chaos", (ch,) + ((omen,) if omen else ()), c, side=side or ""), rare & (m > 0), [(p, virt(s, nxt)) for p, nxt in out])
            c = self._cost(ch, "Omen of Whittling")
            if c is not None:
                out, m = self._weakest()
                put(Use("chaos", (ch, "Omen of Whittling"), c), rare & (m > 0), [(p, virt(s, nxt)) for p, nxt in out])
        for omen, side in ((None, None), ("Omen of Sinistral Annulment", "prefix"), ("Omen of Dextral Annulment", "suffix")):
            c = self._cost("Orb of Annulment") if not omen else self._cost("Orb of Annulment", omen)
            if c is None:
                continue
            out, m = self._remove(side)
            keep = self.NP + self.NS + self.JP + self.JS > 1
            put(Use("annul", ("Orb of Annulment",) + ((omen,) if omen else ()), c, side=side or ""), (rare | (magic if not omen else False)) & (m > 0) & keep, out)
        c = self._cost("Orb of Annulment", "Omen of Light")
        if c is not None:
            for d, down in ((2, {"P": self.JP - 1}), (3, {"S": self.JS - 1})):
                put(Use("annul", ("Orb of Annulment", "Omen of Light"), c), rare & (self.D == d), [(1.0, self._to(D=0 * self.D, **down))])
        self._bones(put, rare, again)
        c = self._cost("Fracturing Orb") if self.may_lock else None
        if c is not None:
            many = self.NP + self.NS + self.JP + self.JS - (self.D > 0)
            out, hit = [], np.zeros(n)
            for k, i in enumerate(self.lockable):
                right = self.X != (self.turned.index(i) + 1 if i in self.turned else -1)       # a locked wrong element stays wrong
                p = np.where(self.has[i] & right, 1 / np.maximum(many, 1), 0.0) * (1 - self.dark[i])
                out.append((p, self._to(F=0 * self.F + k + 1)))
                hit = hit + p
            for k, side, des in ((len(self.lockable) + 1, "prefix", 2), (len(self.lockable) + 2, "suffix", 3)):     # a miss: that place is lost
                free = self.junk[side] - (self.D == des) - sum((self.bit[b].astype(int) for b, x in enumerate(self.special) if x[0] == side), np.zeros(n, int))
                nxt = self._to(F=0 * self.F + k)
                p = np.where(nxt >= 0, np.maximum(free, 0) / np.maximum(many, 1), 0.0)
                out.append((p, nxt))
                hit = hit + p
            put(Use("fracture", ("Fracturing Orb",), c), rare & (self.F == 0) & (many >= 4) & (self.NP + self.NS > 0), out + [(np.maximum(1 - hit, 0), np.full(n, again))])
        self._marks(put, rare, again, done)
        put(Use("restart", (), 0), ~normal & go, [(1.0, np.full(n, again))])
        # leaving a finished state costs nothing
        u, a, b, p, x = (np.concatenate(z) for z in zip(*rows))
        end = np.nonzero(finished)[0]
        b = np.where((b < n) & np.isin(b, end), done, b)
        assert (b >= 0).all(), f"nowhere to go: {uses[u[b < 0][0]]} from {[int(z[a[b < 0][0] % n]) for z in (self.R, self.M, self.JP, self.JS, self.D, self.F, self.C, self.U, self.X)]}"
        self.again, self.done = again, done
        order = np.lexsort((u, a))
        self.u, self.a, self.b, self.p, self.x = u[order], a[order], b[order], p[order], x[order]
        new = np.r_[True, (self.u[1:] != self.u[:-1]) | (self.a[1:] != self.a[:-1])]
        self.row = np.cumsum(new) - 1               # each pair of state and use
        self.pu, self.pa = self.u[new], self.a[new]
        self.pairs = len(self.pu)
        cost = np.array([x.cost for x in uses])[self.pu] + np.bincount(self.row, self.p * self.x, self.pairs)
        total = np.bincount(self.row, self.p, self.pairs)
        assert abs(total - 1).max() < 1e-6, f"odds add up to {total.min()}..{total.max()} for {uses[self.pu[abs(total - 1).argmax()]]}"
        loop = self.b == self.a[:]
        self.loop = np.bincount(self.row, np.where(loop, self.p, 0), self.pairs)
        self.cost = cost
        self.first = np.nonzero(np.r_[True, self.pa[1:] != self.pa[:-1]])[0]
        self.owner = self.pa[self.first]

    def _then(self, nxt, i, k):
        """After a removal the sure modifier comes on: the state index with wish i and the crafted mark."""
        ok = nxt >= 0
        j = np.where(ok, nxt, 0)
        code = self._code(self.R[j], self.M[j] | 1 << i, self.JP[j], self.JS[j], self.D[j], self.F[j], np.full(self.count, k), self.U[j], self.X[j])
        out = self.at[code]
        return np.where(ok & (out >= 0), out, 4 * self.count)

    def _blank(self, r):
        """What the first modifier on an empty magic or rare item can be, for the three strengths."""
        out = {}
        for s in range(3):
            f = FLOORS["magic" if r == 1 else "rare"][s]
            tot = sum(self.all[f, x] for x in ("prefix", "suffix"))
            rows, hit = [], {"prefix": 0.0, "suffix": 0.0}
            for i, side in enumerate(self.sides):
                first = not any(j < i for j in self.shared[i])
                for w, x in ((self.w[f, i] * first, 0), (self.w.get((f, i, "turn"), 0.0) / max(1, len(self.turned)), self.turned.index(i) + 1 if i in self.turn else 0)):
                    if w:
                        rows.append((w / tot, self._node(r, 1 << i, 0, 0, x), 0.0, i))
                        hit[side] += w
            for side, jp, js in (("prefix", 1, 0), ("suffix", 0, 1)):
                rows.append((max(self.all[f, side] - hit[side], 0) / tot, self._node(r, 0, jp, js), 0.0, -1))
            out[s] = rows
        return out

    def _node(self, r, m, jp, js, x=0):
        return int(self.at[self._code(r, m, jp, js, 0, 0, 0, 0, x)])

    def _four(self, first):
        """Four random modifiers at once, as the Orb of Alchemy gives them."""
        now = {}
        for p, nxt, x, _ in first:
            a = now.setdefault(nxt, [0.0, 0.0])
            a[0] += p
            a[1] += p * x
        add = self._add(0)
        for _ in range(3):
            then = {}
            for i, (p, x) in now.items():
                for q, nxt, more, _w in add:
                    if q[i] > 0:
                        a = then.setdefault(int(nxt[i]), [0.0, 0.0])
                        a[0] += p * q[i]
                        a[1] += x * q[i] + p * q[i] * more
            now = then
        return [(p, i, x / p) for i, (p, x) in now.items() if p > 0]

    def _bones(self, put, rare, again):
        """Desecration: one of three modifiers, the first sure to be from the Abyss (preserved and ancient bones)."""
        cls = self.pool.cls
        for name, classes, most, floor, sure, luck, lords in self.facts["craft"]["bones"]:
            if cls not in classes or most and self.ilvl > most or floor and self.ilvl < floor or name.startswith("Altered"):
                continue
            omens = [()]
            if lords:
                wanted = {m.lord for i in self.deep if not self.accept[i] for m in self.deep[i]}
                omens += [(LORDS[l],) for l in wanted if l >= 0]
            for extra in list(omens):
                omens.append(extra + ("Omen of Abyssal Echoes",))
            for extra in omens:
                lord = next((LORDS.index(o) for o in extra if o in LORDS), None)
                twice = "Omen of Abyssal Echoes" in extra
                hit = {}
                for side, mine in (("prefix", self.P), ("suffix", self.S)):
                    deep = [m for m in self.pool.abyss if m.side == side]
                    of = [m for m in deep if lord is None or m.lord == lord]
                    left = np.maximum(self.all[floor, side] - self.junk[side] * self.mean[floor, side] - sum(self.fam[floor, i] * self.has[i] for i in mine), self.all[floor, side] * .05)
                    one, two = {}, {}
                    for i in mine:
                        can = ~self.has[i] & ~self.blocked[i]
                        a = sum(m in self.deep[i] for m in of) / len(of) if of else 0.0
                        a2 = sum(m in self.deep[i] for m in deep) / len(deep) if deep else 0.0
                        w = self._wished(floor, i) / left
                        one[i] = np.where(can, a if sure and of else w, 0.0)
                        two[i] = np.where(can, luck * a2 + (1 - luck) * w, 0.0)
                    s1, s2 = (np.minimum(sum(d.values()) if d else np.zeros(self.count), 1.0) for d in (one, two))
                    s3 = np.minimum(s2 / np.maximum(1 - self.mean[floor, side] / left, .5), 1.0)      # the three never repeat
                    miss = (1 - s1) * (1 - s2) * (1 - s3)
                    miss = miss ** 2 if twice else miss
                    whole = np.maximum(sum(one.values()) + 2 * sum(two.values()) if one else np.zeros(self.count), 1e-12)
                    hit[side] = {i: (1 - miss) * (one[i] + 2 * two[i]) / whole for i in mine}
                for omen, only in ((None, None), ("Omen of Sinistral Necromancy", "prefix"), ("Omen of Dextral Necromancy", "suffix")):
                    names = (name,) + ((omen,) if omen else ()) + extra
                    c = self._cost(*names)
                    if c is None:
                        continue
                    outs, chance = [], np.zeros(self.count)
                    gone, m = self._remove(only)
                    halves = {s: self._remove(s) for s in ("prefix", "suffix")}
                    both = self.open["prefix"] & self.open["suffix"]
                    none = ~self.open["prefix"] & ~self.open["suffix"]
                    n2 = np.maximum(halves["prefix"][1] + halves["suffix"][1], 1)
                    legal = rare & (self.D == 0)
                    for side in ("prefix", "suffix"):
                        if only and only != side:
                            continue
                        if only:
                            to_open, to_full = self.open[side] * 1.0, (~self.open[side] & (halves[side][1] > 0)) * 1.0
                            legal = legal & (self.open[side] | (halves[side][1] > 0))
                        else:
                            to_open = np.where(both, .5, np.where(self.open[side], 1.0, 0.0))
                            to_full = np.where(none, halves[side][1] / n2, 0.0)
                            legal = legal & (~none | (halves["prefix"][1] + halves["suffix"][1] > 0))
                        befores = [(to_open, np.arange(self.count))] + [(to_full * q, nxt) for q, nxt in halves[side][0]]
                        for q, base in befores:
                            j = np.where(base >= 0, base, 0)
                            q = np.where(base >= 0, q, 0.0)
                            left_over = np.ones(self.count)
                            for i, h in hit[side].items():
                                nxt = self._from(j, M=self.M[j] | 1 << i, D=np.ones(self.count, int))
                                outs.append((q * h, np.where(nxt >= 0, nxt, 4 * self.count)))
                                left_over = left_over - h
                                chance = chance + q * h
                            d = 2 if side == "prefix" else 3
                            nxt = self._from(j, D=np.full(self.count, d), **({"P": self.JP[j] + 1} if side == "prefix" else {"S": self.JS[j] + 1}))
                            outs.append((q * np.maximum(left_over, 0), np.where(nxt >= 0, nxt, 4 * self.count)))
                    put(Use("bone", names, c, side=only or ""), legal & (chance > 1e-9), outs)

    def _from(self, j, **new):
        v = [new.get(k, old[j]) for k, old in zip("RMPSDFCUX", (self.R, self.M, self.JP, self.JS, self.D, self.F, self.C, self.U, self.X))]
        good = np.ones(self.count, bool)
        for x, r in zip(v, self.radix):
            good &= (x >= 0) & (x < r)
        return np.where(good, self.at[self._code(*[np.where(good, x, 0) for x in v])], -1)

    def _marks(self, put, rare, again, done):
        """Forgemarks: modifiers in the way are swapped for new, locked ones. Once per item, so all that is missing has to come at once."""
        cls = self.pool.cls
        plain = [(n, floor) for n, classes, most, floor, blood in self.facts["craft"]["marks"] if cls in classes and not blood and (not most or self.ilvl <= most) and self.ilvl >= floor]
        vials = {n: 0 for n, classes, most, floor, blood in self.facts["craft"]["marks"] if cls in classes and blood and self.ilvl >= floor}
        for name, floor in plain:
            if self._cost(name) is None:
                continue
            for lean in (False, True):          # every modifier in the way, or only as many as are missing
                self._mark(put, rare, again, done, name, floor, None, lean)
        for i, mods in self.vials.items():
            for vial in {m.vial for m in mods} & set(vials):
                if self._cost(vial) is not None:
                    for name, floor in plain or [(None, 0)]:
                        if name is None or self._cost(name) is not None:
                            self._mark(put, rare, again, done, name, floor, (i, vial), False)

    def _mark(self, put, rare, again, done, name, floor, blood, lean):
        n = self.count
        win, marks, legal = np.ones(n), np.zeros(n, int), rare & (self.F == 0) & (not self.dead and not self.start_locked)
        hope = ~self.has[blood[0]] if blood else True
        legal = legal & hope
        for side, mine in (("prefix", self.P), ("suffix", self.S)):
            mine = [i for i in mine if not blood or i != blood[0]]
            j = self.junk[side] - (1 if blood and side == "suffix" else 0)
            need = sum((~self.has[i]).astype(int) for i in mine) if mine else np.zeros(n, int)
            legal = legal & (j >= need) & (j >= 0)
            use = np.where(need > 0, need if lean else j, 0)
            marks = marks + use
            left = np.maximum(self.all[floor, side] - sum(self.fam[floor, i] * self.has[i] for i in mine), self.all[floor, side] * .05)
            odds = [np.where(self.has[i], 0.0, (self.w[floor, i] + self.w.get((floor, i, "turn"), 0.0) / np.maximum(sum((~self.has[t]).astype(int) for t in self.turned), 1)) / left) for i in mine]
            for i, o in zip(mine, odds):
                if self.shared[i]:              # two alike: each fills one wish only, and the second has fewer left
                    there, of = sum(self.has[j].astype(int) for j in self.shared[i]), len(self.goals[i].keys)
                    o *= np.where(there > 0, 1 - there / of, ((1 - 1 / of) / 2) ** .5)
            win = win * self._all_of(odds, [~self.has[i] for i in mine], use)
        cost = np.zeros(n)
        if blood:
            list_ = [m for m in self.pool.blood if m.vial == blood[1]]
            win = win * sum(m in self.vials[blood[0]] for m in list_) / len(list_)
            legal = legal & (self.JS >= 1)
        for k in range(0 if blood else 1, 2 * self.most + 1):
            here = legal & (marks == k) & (win > 1e-7)
            if k and name is None or not here.any():
                continue
            names = ((name,) if k else ()) + ((blood[1],) if blood else ())
            c = self.click * (k + 1) + (self.price(name) * k if k else 0) + (self.price(blood[1]) if blood else 0)
            put(Use("mark", names, c, blood[0] if blood else -1, count=k or 1), here, [(win, np.full(n, done)), (1 - win, np.full(n, again))])

    def _all_of(self, odds, missing, use):
        """The chance that every missing wish comes in so many draws."""
        n, out = self.count, np.zeros(self.count)
        k = len(odds)
        for bits in range(1 << k):              # inclusion and exclusion over the wishes that never come
            lack, sign, ok = np.zeros(n), 1, np.ones(n, bool)
            for i in range(k):
                if bits >> i & 1:
                    lack = lack + odds[i]
                    sign = -sign
                    ok &= missing[i]
            out += np.where(ok, sign * np.maximum(1 - lack, 0) ** use, 0.0)
        return np.clip(out, 0, 1)

    # ---------- the cheapest way ----------
    def _value(self, V):
        """Per pair: its cost and what comes after, with waiting for something else than the same state worked in."""
        q = self.cost + np.bincount(self.row, self.p * np.where(self.b == self.a, 0, V[self.b]), self.pairs)
        return q / np.maximum(1 - self.loop, 1e-9)

    def solve(self, special=(), locked=(), begin=None, made=None, lock=False):
        """lock: also look at the Fracturing Orb; many more states. begin: the item at hand as (rarity, wishes there, …), see _states."""
        self.start_locked, self.made = list(locked), made      # wishes that are locked or crafted already
        self.may_lock = lock and not self.dead and not self.start_locked and self.price("Fracturing Orb") is not None
        self._states(list(special))
        self._build()
        n = self.count
        V = np.full(self.nodes, CAP)
        V[self.done] = 0
        V[:n][(self.M == self.full) & (self.X == 0)] = 0
        zero = int(self.at[0])
        self.begin = begin(self) if begin else None
        for _ in range(26):                     # a first rough idea
            q = self._value(V)
            V[self.owner] = np.minimum(np.minimum.reduceat(q, self.first), CAP)
            V[self.again] = min(CAP, self.base_cost + V[zero]) if self.fresh is None else self.fresh
        best, self.kept = None, None
        for _ in range(40):
            if self.stop():
                raise Stopped
            q = self._value(V)
            low = np.minimum.reduceat(q, self.first)
            pick = self._argmin(q, low)
            if best is not None:                # keep what is as good, so that it ends
                stay = q[best] <= low * (1 + 1e-7) + 1e-9
                pick = np.where(stay, best, pick)
                if (pick == best).all():
                    break
            best = pick
            V = self._follow(best, zero)
        self.V, self.best = V, dict(zip(self.owner.tolist(), best.tolist()))
        self.pick, self.zero = best, zero
        return self

    def slim(self):
        """Lets go of what was only needed for solving."""
        for name in ("R", "JP", "JS", "D", "F", "C", "U", "X", "NP", "NS", "u", "x", "has", "bit", "blocked", "crafted", "locked", "clear", "junk", "kept", "first", "owner", "stuck", "dark"):
            if hasattr(self, name):
                delattr(self, name)
        self.a, self.b, self.row, self.p = self.a.astype(np.int32), self.b.astype(np.int32), self.row.astype(np.int32), self.p.astype(np.float32)

    def _argmin(self, q, low):
        size = np.diff(np.r_[self.first, self.pairs])
        hit = np.nonzero(q <= np.repeat(low, size))[0]
        return hit[np.unique(np.repeat(np.arange(len(size)), size)[hit], return_index=True)[1]]

    def _sub(self, pick):
        """The transitions of one policy."""
        chosen = np.zeros(self.pairs, bool)
        chosen[pick] = True
        k = chosen[self.row]
        a, b, r = self.a[k], self.b[k], self.row[k]
        stay = b == a
        free = np.maximum(1 - self.loop[r], 1e-9)
        return a[~stay], b[~stay], (self.p[k] / free)[~stay]

    def _follow(self, pick, zero):
        """What a policy costs from every state. New bases are worked out exactly, not by waiting."""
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
        if not ends.all():                      # round in circles for good: as dear as never, or the equations have no answer
            p, c[~ends] = np.where(ends[a], p, 0), CAP
        if self.kept is None:
            self.kept = np.zeros(self.nodes), np.zeros(self.nodes)
            self.kept[1][self.again] = 1
        A, B = self.kept                        # the last policy's costs are close already
        near = self._reached(a, b, zero)
        exact = 0 < len(near) <= 3000
        if exact:                               # the states this policy visits: solved as equations
            where = np.full(self.nodes, -1)
            where[near] = np.arange(len(near))
            k = where[a] >= 0
            M = np.zeros((len(near), len(near) + 2))
            to = np.where(b[k] == self.again, len(near), np.where(b[k] == self.done, len(near) + 1, where[b[k]]))
            np.add.at(M, (where[a[k]], to), p[k])
            left = np.eye(len(near)) - M[:, :-2]
            try:
                sol = np.linalg.solve(left, np.c_[c[near], M[:, -2]])
                A, B = A.copy(), B.copy()
                A[near], B[near] = sol[:, 0], np.clip(sol[:, 1], 0, 1)
            except np.linalg.LinAlgError:
                exact = False
        for turn in range(100 if exact else 1500):
            A2, B2 = c + np.bincount(a, p * A[b], self.nodes), np.bincount(a, p * B[b], self.nodes)
            B2[self.again] = 1
            if turn % 20 == 0 and np.abs(A2 - A).max() < max(1e-3, 1e-6 * A2.max()) and np.abs(B2 - B).max() < 2e-7:
                A, B = A2, B2
                break
            A, B = A2, B2
        self.kept = A, B
        if self.fresh is not None:
            return np.minimum(A + B * self.fresh, CAP)
        stuck = B[zero] > 1 - 1e-6
        x = CAP if stuck else (self.base_cost + A[zero]) / (1 - B[zero])
        return np.minimum(A + B * x, CAP)

    def _reached(self, a, b, zero):
        """The states a policy can come to from a new base or from the item at hand."""
        seen = np.zeros(self.nodes, bool)
        seen[[n for n in (zero, self.begin) if n is not None]] = True
        while True:
            more = seen.copy()
            more[b[seen[a]]] = True
            if (more == seen).all():
                break
            seen = more
        seen[[self.again, self.done]] = False
        return np.nonzero(seen)[0]

    # ---------- said to the player ----------
    def outcomes(self, node, pair=None):
        """[(chance, next node, extra)] of the best use in a state, seen through the places in between."""
        r = self.best.get(node) if pair is None else pair
        out = {}
        if r is None:
            return []
        lo, hi = np.searchsorted(self.row, [r, r + 1])
        for b, p in zip(self.b[lo:hi].tolist(), self.p[lo:hi].tolist()):
            if self.count <= b < 4 * self.count:
                for q, c in self.outcomes(b):
                    out[c] = out.get(c, 0) + p * q
            else:
                out[b] = out.get(b, 0) + p
        return [(p, b) for b, p in out.items()]

    def use(self, node):
        r = self.best.get(node)
        return self.uses[self.pu[r]] if r is not None else None

    def visits(self, start):
        """How often each use happens on average from here to the end, new bases included."""
        a, b, p = self._sub(self.pick)

        def run(at):
            x, seen, back = np.zeros(self.nodes), np.zeros(self.nodes), 0.0
            x[at] = 1
            for turn in range(6000):
                seen += x
                x = np.bincount(b, p * x[a], self.nodes)
                back += x[self.again]
                x[self.again] = x[self.done] = 0
                if x.sum() < 1e-5:
                    break
            return seen, back
        seen, back = run(start)
        if back > 1e-9 and self.fresh is None:      # else what comes after giving up is worked out on its own
            more, over = run(self.zero)
            again = back / max(1 - over, 1e-9)
        else:
            more, again = 0, 0.0
        total = seen + again * more
        times = {}
        for node, r in self.best.items():
            if total[node] > 0:
                u = int(self.pu[r])
                times[u] = times.get(u, 0) + total[node] / max(1 - self.loop[r], 1e-9)
        return times, again, 1 - back


class Adviser:
    """Keeps what was worked out, so that the next look at the same item is quick."""
    MOST = 9                    # so many of them; a large one takes some 15 MB

    def __init__(self, facts):
        self.facts, self.pools, self.makers = facts, {}, {}
        self._now, self._now_flux, self.stop = {}, {}, None

    def pool(self, base):
        if base not in self.pools:
            self.pools[base] = Pool(self.facts, base)
        return self.pools[base]

    def _maker(self, base, ilvl, goals, price, stamp, base_cost, special=(), dead=(0, 0), crafted=False, locked=(), fresh=None, click=CLICK, begin=None, made=None):
        k = (round(fresh or 0, 3), round(click, 3), base, ilvl, tuple((g.keys, g.tier) for g in goals), stamp, base_cost, tuple(special), dead, crafted, tuple(locked), made)
        if k not in self.makers:
            m = Maker(self.pool(base), self.facts, ilvl, goals, price, base_cost, dead, crafted, fresh, click, self.stop)
            if not m.trouble:
                m.solve(special, locked, begin, made)
                orb = price("Fracturing Orb")
                if orb is not None and not dead[0] and not dead[1] and not locked and orb < m.V[m.zero if m.begin is None else m.begin]:
                    m.solve(special, locked, begin, made, True)         # it can only pay when the whole costs more than the orb
                m.slim()
            while len(self.makers) >= self.MOST:                # the one not asked for longest goes
                del self.makers[next(iter(self.makers))]
        else:
            m = self.makers.pop(k)
        self.makers[k] = m
        return m

    # ---------- the item as it is ----------
    def match(self, item, goals, turn=None):
        """Which modifier fills which wish: {wish: affix}. turn: {wish: elements a Flux may make it from}."""
        pool, found, left = self.pool(item.base), {}, [a for a in item.affixes if a.mod]
        for i in sorted(range(len(goals)), key=lambda i: len(goals[i].keys)):
            a = next((a for a in left if goals[i].met_by(a.mod, pool, a.values)), None)
            if a:
                found[i] = a
                left.remove(a)
        flux = {}
        for i, elements in (turn or {}).items():
            if i in found:
                continue
            keys = [pool.resistance(e).key for e in elements]
            a = next((a for a in left if a.mod.source == "roll" and a.kind != "fractured" and pool.ladder(a.mod).key in keys and a.mod.tier <= goals[i].tier), None)
            if a:
                flux[i] = a
                left.remove(a)
        return found, flux

    def _place(self, item, goals, there):
        """(what is special about the item, the state it is in) for a maker."""
        pool = self.pool(item.base)
        most = 1 if item.rarity == "Magic" else pool.most
        fams = [frozenset().union(*(m.family for l in g.ladders(pool) for m in l.mods + l.special)) for g in goals]
        taken = {id(a): i for i, a in there.items()}
        junk = {"prefix": 0, "suffix": 0}
        dead, special, des, crafted = {"prefix": 0, "suffix": 0}, [], 0, False
        locked = []
        for a in item.affixes:
            side = a.side or ("suffix" if junk["prefix"] + dead["prefix"] >= most else "prefix")
            if id(a) in taken:
                i = taken[id(a)]
                if a.kind == "fractured":
                    locked.append(i)
                if a.kind == "desecrated":
                    des = des or 1
                continue
            if a.kind == "fractured":
                dead[side] += 1
                crafted = crafted or a.crafted
                continue
            junk[side] += 1
            # any of several: a weak one stops only itself
            stops = tuple(i for i in range(len(goals)) if i not in there and a.mod and a.mod.family & fams[i] and len(goals[i].keys) == 1)
            if a.kind == "desecrated":
                des = 2 if side == "prefix" else 3
            elif stops or a.crafted:
                special.append((side, stops, a.crafted))
        special.sort(key=lambda x: not x[2])
        return special, (dead["prefix"], dead["suffix"]), crafted, locked, junk, des

    def look(self, item, goals, price, stamp=0, base_cost=BASE, click=CLICK, keep=False):
        """The maker for this item, the state in it, and the wishes a Flux finishes. Several readings are tried, the cheapest counts."""
        fresh = self._maker(item.base, item.level, goals, price, stamp, base_cost, click=click)
        if fresh.trouble:
            return fresh, None, {}, {}
        if item.rarity == "Normal":
            return fresh, fresh.zero, {}, {}
        best = None
        there, flux = self.match(item, goals, {i: t[2] for i, t in fresh.turn.items()})
        for extra in ({}, flux) if flux else ({},):
            have = {**there, **extra}
            special, dead, crafted, locked, junk, des = self._place(item, goals, have)
            made = next((i for i, a in have.items() if a.crafted), None)
            if keep or special or dead != (0, 0) or crafted or locked or made is not None and made not in fresh.cand:
                new = base_cost + fresh.V[fresh.zero]
                # to keep an item, losing it has to hurt
                m = self._maker(item.base, item.level, goals, price, stamp, base_cost, special, dead, crafted, locked, new * 6 + 3000 if keep else new, click,
                                lambda m: max(self._node(m, item, have, junk, des, special, locked, next(iter(extra), None)), 0), made)
            else:
                m = fresh
            node = self._node(m, item, have, junk, des, special, locked, next(iter(extra), None))
            if node < 0:
                continue
            cost = 0 if node == m.done else m.V[node]
            if best is None or cost < best[0]:
                best = (cost, m, node, there, extra)
        return best[1:] if best else (fresh, -1, there, {})

    def _node(self, m, item, there, junk, des, special, locked, wrong):
        mask = sum(1 << i for i in there)
        if mask == m.full and wrong is None:
            return m.done
        crafted = next((i for i, a in there.items() if a.crafted), None)
        c = m.cand.index(crafted) + 1 if crafted in m.cand else 0
        rare = item.rarity != "Magic"
        parts = (2 if rare else 1, mask, junk["prefix"], junk["suffix"], des if rare else 0, 0, c if rare else 0, (1 << min(len(special), 4)) - 1, 0 if wrong is None else m.turned.index(wrong) + 1)
        if any(p >= r for p, r in zip(parts, m.radix)):
            return -1
        return int(m.at[m._code(*parts)])

    # ---------- in words ----------
    def plan(self, item, goals, price, stamp=0, base_cost=BASE, stop=lambda: False, early=None, budget=0):
        """What to do now, what comes after it, and all it takes. stop: asked now and then, True gives up. budget: what the
        player can spend, in Exalted Orbs; when it is not enough, p.within says what it is enough for.
        early: gets the plan before the cheaper ways are looked for, which takes longest."""
        p = Plan(item, goals, base_cost=base_cost, budget=budget)
        pool, self.stop = self.pool(item.base), stop if early else None
        if item.locked:
            p.trouble = f"This item is {item.locked.lower()}: nothing on it can be changed any more."
        elif item.rarity == "Unique":
            p.trouble = "Modifiers cannot be added to a unique item."
        elif item.unidentified:
            p.trouble = "Identify the item first (Scroll of Wisdom), then copy it again."
        waiting = next((a.kind for a in item.affixes if a.kind in ("unrevealed", "forgemark")), "")
        if not p.trouble and waiting == "unrevealed":
            p.steps = [Step("reveal", "Take it to the Well of Souls", "Reveal the Desecrated modifier and pick the one closest to your list. Then copy the item again.")]
        elif not p.trouble and waiting:
            p.steps = [Step("reforge", "Reforge it at the Reforging Bench", "The Forgemarks become new, locked modifiers. Then copy the item again.")]
        p.there, _ = self.match(item, goals)
        if p.trouble or p.steps or not goals:
            return p
        m, node, p.there, p.flux = self.look(item, goals, price, stamp, base_cost)
        if m.trouble:
            p.trouble = m.trouble
            return p
        if node is None or node < 0:
            p.trouble = "This item has something I do not know. Copy it with Ctrl+Alt+C, so that the game names every modifier."
            return p
        if pool.sure < 50:
            p.notes.append("Nobody has published how often modifiers come on this kind of base. The odds are estimates from similar ones.")
        if not stamp:
            p.notes.append("No prices from poe.ninja right now: usual prices are used.")
        if node == m.done:
            p.done = True
        elif m.V[node] >= CAP * .9:
            p.trouble = "I found no way with what can be bought right now. Lower a tier or take one away."
            return p
        else:
            self._route(p, m, node, price, stamp)
            if early:
                early(replace(p, ways=list(p.ways)))      # what is on the screen does not change any more
            if not stop():                              # what the player waits for first: whether it has failed
                mine = dict(self.makers)                # these questions are not asked again: nothing of them is kept
                self._odds(p, item, goals, price, stamp, base_cost, stop, lambda: early and not stop() and early(replace(p, ways=list(p.ways), odds=replace(p.odds))))
                if budget and p.total > budget and not stop():
                    say = lambda: early and not stop() and early(replace(p, ways=list(p.ways), within=list(p.within)))
                    say()
                    self._within(p, item, goals, price, stamp, base_cost, budget, stop, say)
                    say()
                self.makers = mine
            clicks = max(p.clicks, 1)
            for name, click, keep in (("Fewer clicks", min(max(3 * p.total / clicks, 4), 400), False), ("Keep this item", CLICK, True)):
                if stop() or keep and (item.rarity == "Normal" or p.own > .97) or not keep and clicks < 12:
                    continue
                m, node, there, flux = self.look(item, goals, price, stamp, base_cost, click, keep)
                if m.trouble or node is None or node < 0 or node == m.done:
                    continue
                q = Plan(item, goals, there, flux, base_cost=base_cost)
                self._route(q, m, node, price, stamp)
                better = q.own > p.own + .1 if keep else q.clicks < p.clicks * .8
                if better and q.total < CAP * .5:
                    p.ways.append((name, q))
                    if early:
                        early(replace(p, ways=list(p.ways)))      # what is on the screen does not change any more
            if not stop():
                p.cheaper = self._cheaper(p, item, goals, price, stamp, base_cost, stop)
        p.notes += self._last(item, pool, goals, p)
        return p

    def _sum_up(self, p, m, node, price, stamp):
        """Fills in all it takes from a state, on average."""
        item, goals = p.item, p.goals
        times, p.bases, p.own = m.visits(node)
        needs, p.clicks = self._count(m, times), self._clicks(m, times)
        if m.fresh is not None and p.own < .9999:        # new bases are worked out on their own
            f = self._maker(item.base, item.level, goals, price, stamp, p.base_cost, click=m.click)
            more, again, _ = f.visits(f.zero)
            p.bases = (1 - p.own) * (1 + again)
            p.clicks += self._clicks(f, more) * (1 - p.own)
            for k, v in self._count(f, more).items():
                needs[k] = needs.get(k, 0) + v * (1 - p.own)
        p.needs = sorted(needs.items(), key=lambda n: -(price(n[0]) or 0) * n[1])
        p.total = sum((price(n) or 0) * k for n, k in p.needs) + p.bases * p.base_cost

    def _route(self, p, m, node, price, stamp):
        """Fills in the way from a state: the steps, the branches and all it takes."""
        self._now, self._now_flux = p.there, p.flux
        item, goals = p.item, p.goals
        p.steps = self._steps(m, node, item, p)
        self._sum_up(p, m, node, price, stamp)
        # what else is good to do now
        at = m.best.get(node)
        if at is None:
            return
        q = m._value(m.V)
        lo, hi = np.searchsorted(m.pa, [node, node + 1])
        used = {m.uses[m.pu[at]].items[:1]}
        for r in sorted(range(lo, hi), key=lambda r: q[r]):
            use, more = m.uses[m.pu[r]], float(q[r] - q[at])
            if r == at or use.items[:1] in used or use.kind == "restart" or more > max(.2 * q[at], 3) or len(p.other) > 2:
                continue
            used.add(use.items[:1])
            step, go, _ = self._one(m, node, r, item, True)
            p.other.append((more, [step] + (self._steps(m, go, item, p, {node}) if go not in (m.done, m.again) else [])))
        if m.uses[m.pu[at]].kind != "restart":
            _, _, bad = self._one(m, node, at, item, True)
            b = bad[0][1] if bad else None
            if b is not None and b not in (node, m.again) and p.steps and p.steps[0].miss == "then":
                p.missed = self._steps(m, b, item, p, {node})

    @staticmethod
    def _clicks(m, times):
        """Only what the player does with an orb: not a new base, nor the places in between."""
        return sum(n for u, n in times.items() if m.uses[u].items)

    @staticmethod
    def _count(m, times):
        needs = {}
        for u, n in times.items():
            use = m.uses[u]
            for k, name in enumerate(use.items):
                many = use.count if k == 0 or use.kind == "flux" else 1
                needs[name] = needs.get(name, 0) + n * many
        return needs

    def _odds(self, p, item, goals, price, stamp, base_cost, stop, tell):
        """Whether this item can still get there; if not, whether it can become something worth half of that, and what is
        the closest it can get. Fills in p.odds and calls tell() whenever something new is known."""
        def new(wishes):
            """What one with these wishes is worth: what it costs from a new base, clicks and all."""
            f = self._maker(item.base, item.level, wishes, price, stamp, base_cost)
            return f, None if f.trouble or f.V[f.zero] >= CAP * .9 else base_cost + float(f.V[f.zero])
        f, whole = new(goals)
        if not whole:
            return
        times, again, _ = f.visits(f.zero)
        full = sum((price(n) or 0) * k for n, k in self._count(f, times).items()) + (1 + again) * base_cost
        saved = max(full - p.total, 0)          # what a new one costs more than going on with this one
        o = Odds(p.own, now=saved, full=full)
        if item.rarity == "Normal":
            o.state, o.now, p.odds = "new", base_cost, o
            return tell()
        pool, n, tried = self.pool(item.base), len(goals), []
        # one wish fewer, or two of four; never one that is on the item already
        fewer = [c for many in ((1, 2) if n == 4 else (1,)) if n > many for c in itertools.combinations([i for i in range(n) if i not in p.there], many)]
        for gone in fewer:
            if stop():
                return
            less = [g for i, g in enumerate(goals) if i not in gone]
            _, worth = new(less)
            if not worth:
                continue
            m, node, *_ = self.look(item, less, price, stamp, base_cost)
            if m.trouble or node is None or node < 0:
                continue
            left = 0 if node == m.done else float(m.V[node])
            if worth - left > base_cost:            # else a new base would do as well: that is no merit of this item
                tried.append((1.0 if node == m.done else m.visits(node)[2], min(worth / whole, 1), gone, less))
        names = lambda gone: [tiny(goals[i], pool) for i in gone]
        half = max((t for t in tried if t[1] >= HALF), key=lambda t: (round(t[0], 2), t[1]), default=None)
        if half:
            o.half, o.share, o.without = half[0], half[1], names(half[2])
        o.half = max(o.half, o.own)
        near = max(tried, key=lambda t: t[0] * t[1], default=None)
        if near and near[0] * near[1] > o.own * 1.15 and near[0] >= POOR:
            o.near = (near[0], near[1], names(near[2]), near[3])
        saves = saved > base_cost and p.steps[:1] and p.steps[0].kind != "restart"
        o.state = "goal" if o.own >= POOR or saves and o.own >= GONE else "half" if o.half >= POOR else "near" if o.near else "goal" if saves else "failed"
        if p.there:                             # as it is it is worth what its good modifiers cost, too
            o.now = max(saved, full * min((new([g for i, g in enumerate(goals) if i in p.there])[1] or 0) / whole, 1))
        p.odds = o
        tell()
        if p.there and not stop():
            o.risks = self._risks(p, item, goals, price, stamp, base_cost, whole, new)
            tell()

    def _within(self, p, item, goals, price, stamp, base_cost, budget, stop, tell):
        """What the budget is enough for on average: all wishes but weaker, fewer of them, or one fewer and the rest
        weaker. What is on the item already is never given up. When nothing fits, the least that has to be spent. Fills in
        p.within and calls tell() for each."""
        pool, known, rows, least = self.pool(item.base), {}, {}, [budget]
        name = lambda wishes: tuple((g.keys, g.tier) for g in wishes)

        def cost(wishes):
            """What has to be paid from this item on."""
            k = name(wishes)
            if k not in known:
                m, node, there, flux = self.look(item, wishes, price, stamp, base_cost)
                q = Plan(item, wishes, there, flux, base_cost=base_cost)
                if stop() or m.trouble or node is None or node < 0 or node != m.done and m.V[node] >= CAP * .9:
                    return 1e18
                if node != m.done:
                    q.total = float(m.V[node])          # with the clicks: far too dear stays too dear, and that is known at once
                    if q.total < 3 * budget or not rows and q.total < 3 * least[0]:
                        self._sum_up(q, m, node, price, stamp)
                    least[0] = min(least[0], q.total)
                known[k] = float(q.total)
            return known[k]

        def often(g, tier):
            """How much of what can come on that side is this good."""
            return sum(m.weight for m in g.ladders(pool)[0].mods if m.tier <= tier and m.level <= item.level) or 1e-9
        open_ = [i for i in range(len(goals)) if i not in p.there]

        def weaker(wishes):
            """Step by step one tier less, each time where it helps most."""
            path, now = [], list(wishes)
            while True:
                best = None
                for k, g in enumerate(now):
                    first = next((o for o in goals if o.keys == g.keys), g)
                    if goals.index(first) in p.there or len(g.keys) > 1 or g.tier >= min(len(g.ladders(pool)[0].mods), first.tier + 4):
                        continue
                    gain = np.log(often(g, g.tier + 1) / often(g, g.tier)) / (1 + .25 * (g.tier - first.tier))
                    if best is None or gain > best[0]:
                        best = (gain, k)
                if best is None:
                    return path
                g = now[best[1]]
                now = now[:best[1]] + [Goal(g.keys, g.tier + 1, 0, g.text)] + now[best[1] + 1:]
                path.append(now)

        def first_that_fits(path):
            """Costs fall along the way, so it is found by halving."""
            if not path or cost(path[-1]) > budget:
                return None
            lo, hi = 0, len(path) - 1
            while lo < hi and not stop():
                mid = (lo + hi) // 2
                lo, hi = (lo, mid) if cost(path[mid]) <= budget else (mid + 1, hi)
            return path[hi]
        less = lambda gone: [g for i, g in enumerate(goals) if i not in gone]

        def offer(wishes):
            """One more that can be shown."""
            if not wishes or name(wishes) in rows or stop():
                return
            tiers = {g.keys: g.tier for g in wishes}
            differs = [tiny(next(g for g in wishes if g.keys == o.keys), pool) for o in goals if tiers.get(o.keys, o.tier) != o.tier]
            gone = [re.sub(r" T\d+\+?$", "", tiny(o, pool)) for o in goals if o.keys not in tiers]
            kept = sum(max(1 - .12 * (tiers[o.keys] - o.tier), .4) for o in goals if o.keys in tiers)
            rows[name(wishes)] = (kept, cost(wishes), wishes, ", ".join(differs + ["without " + " and ".join(gone)] * bool(gone)))
            p.within = [r[1:] for r in sorted(rows.values(), key=lambda r: -r[0])]
            tell()
        ones = [(i,) for i in open_] if len(goals) > 1 else []
        fits = [c for c in ones if cost(less(c)) <= budget]
        if not fits and len(goals) > 2:
            fits = [c for c in itertools.combinations(open_, 2) if cost(less(c)) <= budget]
        if fits:                                    # the dearest that fits keeps most of the value
            offer(less(max(fits, key=lambda c: cost(less(c)))))
        offer(first_that_fits(weaker(goals)))
        if ones and (not fits or len(fits[0]) > 1):
            offer(first_that_fits(weaker(less(min(ones, key=lambda c: cost(less(c)))))))
        now = less(min(itertools.combinations(open_, 2), key=lambda c: cost(less(c)))) if len(open_) > 1 and len(goals) > 2 else goals
        while not rows and not stop():              # still too dear: one wish after the other goes, and what is left may be weaker
            offer(now if cost(now) <= budget else first_that_fits(weaker(now)))
            left = [g for g in now if goals.index(g) in open_]
            if rows or len(now) < 2 or not left:
                break
            now = min(([g for g in now if g is not x] for x in left), key=cost)
        if not rows and not stop():
            offer(min((w for w in (now, *weaker(now)[-1:]) if w), key=cost))
        p.looked = True

    def _risks(self, p, item, goals, price, stamp, base_cost, whole, new):
        """What the orbs that can ruin something would do to this item now: [Risk]."""
        m, node, *_ = self.look(item, goals, price, stamp, base_cost)
        out = []
        if node is None or node < 0 or node == m.done:
            return out
        had, kept = int(m.M[node]), {0: 0.0}

        def worth(b):
            """What the item is worth in a state: what it saves, or what its good modifiers cost to make."""
            if b in (m.done, m.again):
                return whole if b == m.done else 0
            mask = int(m.M[b])
            if mask not in kept:
                kept[mask] = min(new([g for i, g in enumerate(goals) if mask >> i & 1])[1] or 0, whole)
            return max(whole - float(m.V[b]), kept[mask])
        lo, hi = np.searchsorted(m.pa, [node, node + 1])
        for r in range(lo, hi):
            use = m.uses[m.pu[r]]
            if use.items not in (("Orb of Annulment",), ("Chaos Orb",)):
                continue
            lose = after = 0.0
            for q, b in m.outcomes(node, r):
                lose += q * (b != m.done and (b == m.again or bool(had & ~int(m.M[b]))))
                after += q * worth(b)
            out.append(Risk(use.items[0], lose, p.odds.full * after / whole))
        # after a Vaal Orb nothing can be added any more: then only what is on it counts
        worth(node)
        out.append(Risk("Vaal Orb", 1.0, p.odds.full * kept[had] / whole, True))
        return sorted(out, key=lambda x: x.name)

    def _cheaper(self, p, item, goals, price, stamp, base_cost, stop):
        """What a little less would cost: one tier lower, or one wish fewer."""
        out = []
        if p.total < 30 or len(goals) < 2:
            return out
        mine = dict(self.makers)                                # these questions are not asked again: nothing of them is kept
        pool = self.pool(item.base)

        def ask(what, less):
            if stop():
                return
            m, node, *_ = self.look(item, less, price, stamp, base_cost)
            if not m.trouble and node is not None and node >= 0:
                cost = 0 if node == m.done else float(m.V[node])
                if CLICK < cost < p.total * .7:
                    out.append((what, cost, less))
        names = {i: re.sub(r" T\d+\+?$", "", tiny(g, pool)) for i, g in enumerate(goals) if i not in p.there}
        for i, name in names.items():
            ask(f"without {name}", goals[:i] + goals[i + 1:])
        # one tier lower, where the wish weighs most
        for what, _, less in sorted(out, key=lambda x: x[1])[:2]:
            i = next(i for i in names if goals[i] not in less)
            g, lad = goals[i], goals[i].ladders(pool)[0]
            if g.tier < len(lad.mods):
                ask(f"{names[i]} T{g.tier + 1}+", goals[:i] + [Goal(g.keys, g.tier + 1, 0, g.text)] + goals[i + 1:])
        self.makers = mine
        return sorted(out, key=lambda x: x[1] * (1.6 if x[0].startswith("without") else 1))[:3]

    def _steps(self, m, node, item, p, seen=()):
        """Follows the way with luck; each step says what to do without it."""
        steps, been, at = [], set(seen), node
        while at != m.done and at not in been and len(steps) < 12:
            been.add(at)
            use = m.use(at)
            if use is None:
                break
            if use.kind == "restart":
                steps.append(Step("restart", f"Take a new white {item.base}", f"Mending this one costs more than starting again. The new one needs item level {item.level}."))
                if at != node or seen:              # a branch ends here; the way of a new base is shown when there is one
                    break
                f = next((v for k, v in self.makers.items() if v.fresh is None and v.click == m.click and k[2] == item.base and v.ilvl == m.ilvl and v.base_cost == m.base_cost
                          and [(g.keys, g.tier) for g in v.goals] == [(g.keys, g.tier) for g in m.goals]), None)
                return steps + (self._steps(f, f.zero, item, p, {-1}) if f and not f.trouble else [])
            step, go, _ = self._one(m, at, m.best[at], item, at == node and not seen)
            steps.append(step)
            at = go
            if at == m.again:
                break
        return steps

    def _one(self, m, at, pair, item, first):
        """(the step in pictures and words, where it leads with luck, [(chance, state)] without luck)"""
        use, outs = m.uses[m.pu[pair]], m.outcomes(at, pair)
        had, worth = int(m.M[at]), float(m.V[at])

        def gained(b):
            now = m.full if b == m.done else 0 if b == m.again else int(m.M[b])
            return [] if had & ~now else [i for i in range(len(m.goals)) if (now & ~had) >> i & 1]
        hits = [(q, b) for q, b in outs if gained(b)]
        fine = [o for o in outs if o[1] != m.again and (o[1] == m.done or m.V[o[1]] <= worth + 1e-6)]
        if hits:
            go = max(hits, key=lambda o: o[0] * max(worth - (0 if o[1] == m.done else m.V[o[1]]), 1e-6))[1]
        else:
            go = max(fine or outs)[1]
        by = {}
        for q, b in hits:
            for i in gained(b):
                by[i] = by.get(i, 0) + q
        chance = sum(q for q, _ in hits or fine)
        bad = sorted((o for o in outs if not gained(o[1]) and o[1] != go), reverse=True)
        return self._say(m, use, by, min(chance, 1), bad, at, item, first), go, bad

    def _say(self, m, use, by, chance, bad, at, item, first):
        pool, goals = m.pool, m.goals
        orb, omens = use.items[0] if use.items else "", list(use.items[1:])
        names = {i: short(g, pool) for i, g in enumerate(goals)}
        hope = ", ".join(f"{names[i]} ({percent(q)})" if len(by) > 1 else names[i] for i, q in sorted(by.items(), key=lambda x: -x[1])[:4])
        title, text, tip = orb, "", ""
        if use.kind == "transmute":
            title, text = f"{orb} on a white {item.base}", f"You want {hope}." if by else "It becomes magic."
        elif use.kind == "augment":
            text = f"Fills the free side. You want {hope}." if by else "Fills the free side."
        elif use.kind == "regal":
            text = f"Makes it rare and adds one. You want {hope}." if by else "Makes it rare; any modifier will do."
        elif use.kind == "alchemy":
            text = f"Makes it rare with four new modifiers. You want {hope}."
        elif use.kind == "essence":
            text = f"Makes it rare and adds {names[use.goal]}" + (" for certain." if chance > .99 else ".")
        elif use.kind == "exalt":
            side = f"a {use.side}" if use.side else "one modifier"
            text = f"Adds {side}. " + (f"You want {hope}." if by else "Any will do.")
        elif use.kind == "chaos":
            what = "the modifier of the lowest level" if "Omen of Whittling" in use.items else f"a random {use.side}" if use.side else "a random modifier"
            text = f"Swaps {what} for a new one. " + (f"You want {hope}." if by else "")
        elif use.kind == "annul":
            text = "Takes the Desecrated modifier off." if "Omen of Light" in use.items else f"Takes a random {use.side or 'modifier'} off, to make room."
        elif use.kind == "swap":
            text = f"Takes a random {use.side or 'modifier'} off and adds {names[use.goal]}" + (" for certain." if chance > .5 or not by else ".")
        elif use.kind == "bone":
            text = "Adds a hidden " + (use.side or "modifier") + (f"; on a full item a random {use.side or 'one'} goes first" if not m.open["prefix"][at] or not m.open["suffix"][at] else "") + \
                   f". Reveal it at the Well of Souls and take {hope} if it is offered."
        elif use.kind == "fracture":
            text = f"Locks one modifier at random for good. You want one of your own: {percent(chance)}."
        elif use.kind == "flux":
            wrong = next((a.text for a in [*self._now_flux.values()]), "") if first else ""
            text = f"Turns {wrong or 'the wrong resistance'} into {names[use.goal]}, just as strong." + (" It picks at random between the resistances it can turn; use the other Flux to correct a wrong one." if use.count > 1 else "")
        elif use.kind == "mark":
            title = f"{use.count} × {orb}" if use.count > 1 else orb
            bad_now = [a.text.replace("\n", " / ") for a in item.affixes if a not in self._now.values() and a not in self._now_flux.values()] if first else []
            where = " Put them on: " + "; ".join(bad_now[:use.count]) + "." if bad_now and len(bad_now) == use.count else ""
            text = f"Put one on {'each modifier' if use.count > 1 else 'a modifier'} you don't want" + (" (the Bloodvial on a suffix)" if any("Blood" in x for x in use.items) else "") + \
                   f", then reforge once at the Reforging Bench. They become new, locked modifiers. You want {hope}.{where}"
        if omens and use.kind != "mark":
            tip = f"First right-click {' and '.join(omens)} in your inventory so that " + ("they are" if len(omens) > 1 else "it is") + " active."
        elif omens:
            title += " + " + " + ".join(omens)
        miss, then, more = self._else(m, use, bad, at, chance)
        want = [tiny(goals[i], pool) for i, _ in sorted(by.items(), key=lambda x: -x[1])[:4]]
        if use.kind == "flux":
            want = [tiny(goals[use.goal], pool)]
        if use.kind == "fracture":
            want = ["Lock a good one"]
        if not by and use.kind in ("regal", "exalt", "augment", "transmute"):
            chance = 1                      # whatever comes is fine
        return Step(use.kind, title, " ".join(x for x in (tip, text.strip(), more) if x), use.items, use.count, want, chance, miss, then)

    def _else(self, m, use, bad, at, chance):
        """What to do when it did not work: (again, base or then; the items for that; the same in words)."""
        if not bad or chance > .995:
            return "", (), ""
        b = bad[0][1]
        if b == m.again:
            return "base", (), "If it misses, take a new base." if use.kind == "fracture" else "If it misses, this item is finished: take a new base."
        now = m.use(b)
        if b == at or now is use:
            return "again", (), f"Not it? The same again, about {max(2, round(1 / max(chance, 1e-6))):,} tries."
        if now is None:
            return "", (), ""
        if now.kind == "restart":
            return "base", (), "Not it? Take a new base."
        return "then", now.items, f"Not it? Then {brief(now)}. Copy the item again to see how it goes on."

    def _last(self, item, pool, goals, p):
        """The finishing touches, which the costs do not count."""
        out = []
        low = [short(goals[i], pool) for i, a in p.there.items() if goals[i].least and a.values and max(abs(v) for v in a.values) < goals[i].least]
        if low:
            out.append(f"{', '.join(low)} is still below your number: a Divine Orb rolls all numbers again.")
        if p.done or len(p.steps) < 4:
            if pool.cls in ("Rings", "Amulets"):
                tags = [t for g in goals for l in g.ladders(pool) for m in l.mods[:1] for t in self.facts["craft"]["tags"][m.id]]
                best = max(CATALYST, key=lambda t: tags.count(t)) if tags else None
                if best and tags.count(best):
                    out.append(f"Quality: {CATALYST[best]} makes the {best} modifiers stronger.")
            elif pool.cls != "Jewels" and pool.cls not in ("Belts", "Quivers") and item.quality < 20:
                tool = "Armourer's Scrap" if pool.cls in ARMOUR else "Arcanist's Etcher" if pool.cls in ("Wands", "Staves", "Sceptres") else "Blacksmith's Whetstone"
                out.append(f"Quality: {tool} up to 20%." + (f" It has {item.quality}% now." if item.quality else ""))
            if pool.cls not in ("Rings", "Amulets", "Belts", "Quivers", "Jewels"):
                out.append("Sockets: Artificer's Orb adds one; put runes in at the end.")
        return out


ARMOUR = ("Body Armours", "Helmets", "Gloves", "Boots", "Tower Shields", "Targes", "Crest Shields", "Bucklers", "Foci")
CATALYST = {"life": "Flesh Catalyst", "mana": "Neural Catalyst", "defences": "Carapace Catalyst", "attribute": "Adaptive Catalyst", "fire": "Xoph's Catalyst", "cold": "Tul's Catalyst",
            "lightning": "Esh's Catalyst", "chaos": "Chayula's Catalyst", "physical": "Uul-Netol's Catalyst", "attack": "Reaver Catalyst", "caster": "Sibilant Catalyst",
            "speed": "Skittering Catalyst", "minion": "Necrotic Catalyst"}


def verdict(p):
    """(whether the item of a plan has failed, in very few words; good, bad or neither: 1, -1, 0). Empty while it is not known."""
    if p is None or p.trouble or not p.done and not p.steps or p.steps and p.steps[0].kind in ("reveal", "reforge"):
        return "", 0
    if p.done:
        return "Finished", 1
    o = p.odds
    if o is None:
        return ("", 0) if p.item is None or p.item.rarity == "Normal" else ("Looking what is left in it …" if p.own < POOR else f"Goal {percent(p.own)}", 0)
    if o.state == "new":
        return f"1 in {max(1, round(1 + p.bases)):,} gets there", 0
    if o.state == "failed":
        return "Failed: no better than a new base", -1
    if o.state == "half":
        return "Goal failed  ·  half value " + ("for sure" if o.half > .995 else percent(o.half)), -1
    if o.state == "near":
        return f"Goal failed  ·  {o.near[1]:.0%} of the value {percent(o.near[0])}", -1
    return f"Goal {percent(o.own)}" + (f"  ·  half value {'for sure' if o.half > .995 else percent(o.half)}" if o.half > o.own + .03 else ""), 1 if o.own > .5 else 0


def percent(p):
    return f"{p:.0%}" if p >= .0995 else f"{p:.1%}" if p >= .001 else "under 0.1%"


def short(goal, pool):
    """A wish in few words: 'maximum Life T3+'."""
    lads = goal.ladders(pool)
    if len(lads) > 1:
        name = "any elemental Resistance"
    else:
        name = " and ".join(re.sub(r"\s+", " ", re.sub(r"^(\+?#%?\s+(to\s+)?|Adds # to #\s+)", "", t)).strip() for t in lads[0].texts)
        name = name[:1].upper() + name[1:]
        if "#%" in lads[0].text and not re.search(r"Resistance|Speed|Chance|Bonus", name):
            name = "% " + name
    top = lads[0].mods
    return f"{name} T{goal.tier}" + ("+" if goal.tier > 1 else "") if top else name


LESS = ((r"^% (?:Increased |More )?(.*)", r"\1 %"), (r"^(?:Increased|More) ", ""), (r"\bMaximum ", ""), (r"\bLevel of all (.*?)s? Skills", r"\1 levels"), (r"Critical Hit Chance", "Crit chance"), (r"Critical Damage Bonus", "Crit damage"),
        (r"Resistances?", "Res"), (r"^all Elemental Res", "All Res"), (r"^any elemental Res", "Any Res"), (r"Rarity of Items found", "Rarity"), (r" Damage as Extra ", " as "), (r"\bRating\b", ""), (r" to Attacks$", ""), (r"\s+", " "))


def tiny(goal, pool):
    """A wish in very few words, for a small sign: 'Life T3+'."""
    t = short(goal, pool)
    t, tier = (t.rsplit(" ", 1) if re.search(r" T\d+\+?$", t) else (t, ""))
    for a, b in LESS:
        t = re.sub(a, b, t).strip()
    t = t[:1].upper() + t[1:]
    return (t if len(t) < 27 else t[:25].rstrip() + "…") + (" " + tier if tier else "")


def brief(use):
    """A use in a few words, for the end of a sentence."""
    if not use.items:
        return "take a new base"
    first = use.items[0]
    if use.kind == "mark":
        first = f"{use.count} × {first}" if use.count > 1 else first
    return " with ".join([first] + ([" and ".join(use.items[1:])] if use.items[1:] else [])) + (", then reforge" if use.kind == "mark" else "")
