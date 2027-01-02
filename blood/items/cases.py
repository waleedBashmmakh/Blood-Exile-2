"""Asks the Python reference (itemtext.py) and writes its answers for cases_tests.blood.

    python cases.py                         the cases in cases/*.json
    python cases.py sweep FILE COUNT SEED   many more, for a file outside the project
    python cases.py letters                 letters.blood, when Python gets a newer Unicode

A case is [[what, input, ...], row, row, ...]: everything is text, so both sides can be compared as they are.
"""
import contextlib
import io
import json
import os
import random
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("OVERLAY", HERE.parent.parent))
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import itemtext as I
import sheet

FACTS = sheet.facts()
BASES = list(FACTS["affixes"]["bases"])
KINDS = list({g: b for b, (g, _) in FACTS["affixes"]["bases"].items()}.values())       # a base of every kind
POOLS = {}


def pool(base):
    if base not in POOLS:
        POOLS[base] = I.Pool(FACTS, base)
    return POOLS[base]


# ---------- answers as rows of text ----------
def num(x):
    return "0" if x == 0 else repr(float(x)).removesuffix(".0")


def flag(x):
    return "yes" if x else ""


def mod(m):
    return f"{m.id} {m.source} {m.tier} {m.lord} {m.vial} {num(m.weight)}" if m else "-"


def item(it):
    if not it:
        return [["none"]]
    return [[it.cls, it.rarity, it.name, it.base, str(it.level), it.locked, flag(it.unidentified), str(it.quality), flag(it.guess)], it.others,
            *([a.text, a.side, mod(a.mod), " ".join(map(num, a.values)), a.kind, flag(a.crafted)] for a in it.affixes)]


def goal(g, p):
    there = bool(g.ladders(p))
    return [" & ".join(g.keys), str(g.tier), num(g.least), g.text, *(g.label(p) if there else ("", "")), g.side(p) if there else ""]


def fnv(text):
    h = 0xcbf29ce484222325
    for b in text.encode():
        h = (h ^ b) * 0x100000001b3 & 0xffffffffffffffff
    return f"{h:016x}"


def whole(p):
    """All there is to know about a pool."""
    def one(m):
        return "; ".join((mod(m), m.name, m.side, str(m.level), " ".join(sorted(m.family)), num(m.top), "|".join(t + "".join(f"<{num(a)},{num(b)}>" for a, b in r) for t, r in m.parts)))
    out = [f"{p.base}; {p.group}; {p.cls}; {' '.join(p.tags)}; {p.sure}; {p.most}"]
    for l in p.ladders.values():
        best = [b.id if b else "-" for b in (l.best(1), l.best(50), l.best(100))]
        out += [f"= {l.key}; {l.side}; {l.text}; {I.usual_tier(l)} {I.usual_tier(l, 30)}; {best[0]} {best[1]} {best[2]}", *map(one, l.mods), "+", *map(one, l.special)]
    out += [f"! {n}; {flag(s)}; " + "; ".join(f"{mod(m)} x{num(c)}" for m, c in o) for n, s, o in p.essences]
    out += ["abyss", *map(mod, p.abyss), "blood", *map(mod, p.blood)]
    out += [f"> {k}: " + ", ".join(f"{mod(m)} {l.key}" for m, l in v) for k, v in p.lines.items()]
    out += [f"by id {i}: {mod(m)} {p.ladder(m).key}" for i, m in sorted(p.mods.items())]
    out += [r.key if (r := p.resistance(e)) else "-" for e in (*I.ELEMENTS, "Chaos")]
    return out


def answer(what, *a):
    if what == "parse":
        return item(I.parse(a[0], FACTS))
    if what == "wish":
        goals, lost = I.wish(a[1], p := pool(a[0]), int(a[2]))
        return [lost, *(goal(g, p) for g in goals)]
    if what == "from item":
        goals, lost = I.goals_from_item(I.parse(a[0], FACTS), p := pool(a[1]))
        return [lost, *(goal(g, p) for g in goals)]
    if what == "lines":
        p, own = pool(a[0]), [I.key(t) for t in FACTS["craft"]["implicits"].get(a[0], ())] if a[1] else []
        goals, lost = I.goals_from_lines(list(a[2:]), p, own)
        main, spare = I.main_ones(goals, p)
        return [[str(lost)], *(goal(g, p) for g in main), ["spare"], *(goal(g, p) for g in spare)]
    if what == "base":
        return [[I.class_in(list(a), FACTS) or "none"]]
    if what == "kind":
        return [[I.kind_of(list(a), FACTS) or "none"]]
    if what == "line":
        return [[I.key(a[0]), I.shown(a[0]), I.clean(a[0]), *map(num, I.numbers(a[0]))]]
    if what == "range":
        plain, every = I.unspan(a[0])
        return [[plain, "-" if every is None else " ".join(f"{num(x)}..{num(y)}" for x, y in every)]]
    if what == "suggest":
        return [[l.key, f"{s:.6f}"] for s, l in I.suggestions(a[1], pool(a[0]), 100, int(a[2]))]
    if what == "words":
        g = I.goal_from_words(pool(a[0]).ladders[a[1]], a[2], int(a[3]), int(a[4]))
        return [goal(g, pool(a[0])), [json.dumps(g.keys, ensure_ascii=False)[1:-1], json.dumps(g.text, ensure_ascii=False)]]
    if what == "met":
        g, p = I.Goal(tuple(a[1].split(" & ")), int(a[2])), pool(a[0])
        return [[flag(g.met_by(m, p)) for m in (*l.mods, *l.special)] for l in p.ladders.values() if l.key.split("|")[1] in a[1]]
    if what == "same":
        return [[flag(I.parse(a[0], FACTS).same_as(I.parse(a[1], FACTS)))]]
    if what == "rows":
        return [picture(json.loads(a[0]))]
    if what == "number":
        return [[f"{float(a[0]):g}", num(round(float(a[0]), 1))]]
    if what == "pool":
        return [[str(len(rows := whole(pool(a[0])))), fnv("\n".join(rows))]]
    if what == "whole pool":
        return [[r] for r in whole(pool(a[0]))]
    raise KeyError(what)


def picture(found):
    """The second half of read_picture, with what Windows would have read."""
    import types
    from unittest import mock
    import numpy as np
    eye = types.SimpleNamespace(Eye=lambda: types.SimpleNamespace(read=lambda _: [tuple(r) for r in found]))
    with mock.patch.dict(sys.modules, {"uniques": eye}):
        return I.read_picture(np.zeros((1000, 1000, 3), np.uint8))


# ---------- what is asked ----------
class Inputs:
    def __init__(self, seed):
        self.dice = random.Random(seed)

    def ranges(self, parts):
        """The lines of a modifier with what its numbers can be instead of numbers, as crafting simulators show it."""
        d, out = self.dice, []
        sep, (left_, right_), pad = d.choice(("-", "-", "—", "–", " - ", "−")), d.choice(("()", "()", "[]")), d.choice(("", "", "", " "))
        for text, ranges in parts:
            left = iter(ranges)

            def fill(_):
                r = next(left, None)
                if r is None:
                    return "#"
                a, b = sorted(map(abs, r))
                return f"{a:g}" if a == b else str(d.randint(int(a), int(b))) if d.random() < .05 else f"{left_}{pad}{a:g}{sep}{b:g}{pad}{right_}"
            out.append(re.sub("#", fill, text) + d.choice(("", "", f" {d.choice('PST')}{d.randint(1, 13)}")))
        return out

    def roll(self, parts, plain):
        """The lines of a modifier with numbers it can have, as the game writes them with or without its ranges."""
        out = []
        for text, ranges in parts:
            left = iter(ranges)

            def fill(_):
                r = next(left, None)
                if r is None:
                    return "#"
                a, b = sorted(r)
                v = self.dice.randint(int(a), int(b)) if a == int(a) and b == int(b) else round(self.dice.uniform(a, b), 2)
                return f"{v:g}" if plain or a == b else f"{v:g}({r[0]:g}-{r[1]:g})"
            out.append(re.sub("#", fill, text))
        return out

    def item(self, base, plain, rarity="Rare"):
        d, p = self.dice, pool(base)
        level = d.choice((1, 12, 45, 68, 75, 81, 82, 100))
        out = [f"Item Class: {p.cls}", f"Rarity: {rarity}", "Doom Loop", d.choice(("", "", "Superior ")) + base, "--------"]
        if d.random() < .3:
            out += [f"Quality: +{d.randint(1, 20)}% (augmented)", "--------"]
        if d.random() < .5:
            out += ["Requires: Level 65", "--------"]
        out += [f"Item Level: {level}", "--------"]
        own = FACTS["craft"]["implicits"].get(base)
        if own:
            out += ["{ Implicit Modifier }"] * (not plain) + [re.sub("#", lambda _: str(d.randint(1, 30)), t) + (" (implicit)" if plain else "") for t in own] + ["--------"]
        if d.random() < .15:
            out += ["+9 to Dexterity (rune)" if plain else "{ Rune Modifier }\n+9 to Dexterity", "--------"]
        for side in ("prefix", "suffix"):
            lads = [l for l in p.ladders.values() if l.side == side]
            for l in d.sample(lads, min(len(lads), d.randint(0, 3))):
                m = d.choice(l.mods if l.mods and d.random() < .85 else l.special or l.mods)
                kind = d.choice(("", "", "", "", "", "Crafted ", "Fractured ", "Desecrated "))
                if not plain:
                    out.append(f"{{ {kind}{side.title()} Modifier \"{m.name}\"" + (f" (Tier: {m.tier})" if m.tier else "") + " — Life }")
                out += [t + (f" ({kind.strip().lower()})" if plain and kind else "") for t in self.roll(m.parts, plain)]
        if d.random() < .15:
            out.append(d.choice(("Desecrated Prefix", "Unrevealed Desecrated Suffix Modifier", "Greater Forgemark of Something", "{ Desecrated Prefix Modifier }\nUnrevealed Desecrated Prefix")))
        if d.random() < .2:
            out += ["--------", d.choice(("Corrupted", "Mirrored", "Sanctified", "Twice Corrupted", "Unidentified", "Fractured Item", "Note: ~price 1 divine"))]
        return "\n".join(out) + "\n"

    def broken(self, text):
        """The same with something wrong in it."""
        d = self.dice
        for _ in range(d.randint(1, 5)):
            k = d.randrange(len(text) + 1)
            text = text[:k] + d.choice(("", "\n", "--------\n", " ", "{ ", "}", "(", ")", "–", "−", "\u00a0", "٣", "5", "%", "#", "+", "é", "İ", '"', "\r\n", ": ")) + text[k + d.randint(0, 3):]
        if d.random() < .3:
            rows = text.split("\n")
            k = d.randrange(len(rows))
            rows.insert(d.randrange(len(rows) + 1), rows[k])
            text = "\n".join(rows)
        return text

    def misread(self, line):
        """A line as a picture gives it."""
        d = self.dice
        for a, b, chance in (("1", "l", .15), ("0", "O", .15), ("I", "l", .1), ("%", " %", .15), ("-", "—", .1), ("rn", "m", .3), ("m", "rn", .08), ("e", "c", .05), ("'", "’", .5)):
            if d.random() < chance:
                line = line.replace(a, b, 1)
        k = d.random()
        side = d.choice("PST") + str(d.randint(1, 13))
        line = f"{side} {line}" if k < .15 else f"{line} {side}" if k < .25 else f"{line} [{side}]" if k < .3 else f"• {line}" if k < .35 else f"[{side}] {line}" if k < .4 else line
        if d.random() < .08:
            line = line.upper()
        if d.random() < .1 and line:
            k = d.randrange(len(line))
            line = line[:k] + line[k + 1:]
        return line

    def lines(self, base, spans=False):
        d, p, out = self.dice, pool(base), []
        if d.random() < .6:
            out += [d.choice(("Doom Loop", base.upper(), f"Superior {base}")), base, "Item Level: 81"]
        own = FACTS["craft"]["implicits"].get(base)
        if own and d.random() < .5:
            out += [t.replace("#", "7") for t in own]
        for l in d.sample(list(p.ladders.values()), min(len(p.ladders), d.randint(1, 7))):
            one = d.choice(l.mods or l.special).parts
            for t in self.ranges(one) if spans else self.roll(one, d.random() < .7):
                if len(t) > 40 and d.random() < .5:         # a long one goes on in the next line
                    k = t.index(" ", 25) if " " in t[25:] else len(t)
                    out += [self.misread(t[:k]), t[k + 1:]]
                else:
                    out.append(self.misread(t))
        if d.random() < .3:
            out.insert(d.randrange(len(out) + 1), d.choice(("Level: 65", "+99 to blorp", "adds 5 of nothing", "", "Corrupted", "17% increased Wibble")))
        return out

    WORDS = ("life", "max life", "hp", "ms", "move speed", "movespeed 30", "fire res", "cold res", "light res", "lightning resistance", "chaos res", "res", "2 res", "2x res", "res x2", "triple res", "tri res", "dual ele res", "all res", "any res", "all ele res",
             "ele res", "str", "dex", "int", "all attributes", "mana", "mana regen", "spirit", "es", "energy shield", "flat es", "% es", "armour", "eva", "evasion", "phys", "% phys", "flat phys", "adds 5 to 10 fire", "cold damage", "crit", "crit chance",
             "crit multi", "ias", "attack speed", "cast speed", "spell dmg", "minion levels", "+3 minion levels", "+2 to level of all spell skills", "proj lvls", "melee skills", "rarity", "mf", "iir", "leech", "life leach", "accuracy", "stun", "thorns",
             "lifee", "liife", "fir", "chao", "dext", "spirt", "reistance", "fire ress", "blorp", "nice boots please", "something good", "fire and cold res", "fire, cold and lightning res", "fire/cold res 40", "cold & chaos res t2", "light+fire res t1",
             "increased physical damage", "more spell damage", "gain as extra fire", "damage", "speed", "level", "regen", "minions", "attributes", "charm", "flask", "block", "ailment", "life and mana", "life with spirit", "1,200 armour")

    def wish(self):
        d, out = self.dice, []
        for _ in range(d.choice((1, 1, 1, 2, 2, 3, 4, 6))):
            w = d.choice(self.WORDS)
            k = d.random()
            w = f"{w} t{d.randint(0, 9)}" if k < .2 else f"{w} {d.choice((5, 12, 20, 35, 40, 80, 120, 200, 1.5))}" if k < .4 else f"{d.randint(1, 150)}% {w}" if k < .47 else f"{w} tier {d.randint(1, 12)}+" if k < .52 else f"best {w}" if k < .56 else f"+{d.randint(1, 90)} {w}" if k < .6 else w
            if d.random() < .08:                            # a slip of the finger
                k = d.randrange(len(w))
                w = w[:k] + d.choice(("", w[k] * 2, "e", " ")) + w[k + 1:]
            out.append(w.upper() if d.random() < .05 else w)
        return "".join(w + d.choice((", ", ", ", "; ", "\n", " and ", " + ", " | ", " with ")) for w in out[:-1]) + out[-1]


def known():
    """The texts of the Python tests, with what those tests do to them."""
    with contextlib.redirect_stdout(io.StringIO()):
        from test_craft import PLAIN, RING
        from test_market import BOW, ORB, UNIQUE
    fractured = RING.replace("{ Suffix Modifier \"of Magma", "{ Fractured Suffix Modifier \"of Magma")
    crafted = RING.replace("{ Prefix Modifier \"Virile", "{ Crafted Prefix Modifier \"Virile")
    return [RING, PLAIN, BOW, ORB, UNIQUE, fractured, crafted,
            fractured.replace("{ Prefix Modifier \"Virile", "{ Crafted Prefix Modifier \"Virile") + "{ Desecrated Suffix Modifier \"of Ulaman\" (Tier: 1) }\n+15(13-17)% to Lightning and Chaos Resistances\n",
            RING + "--------\nCorrupted\n", PLAIN + "--------\nCorrupted\n", RING + "Desecrated Prefix\n", PLAIN.replace("(implicit)", "(implicit) (unscalable value)"),
            RING + "{ Desecrated Prefix Modifier }\nUnrevealed Desecrated Prefix\n{ Rune Modifier }\n+9 to Dexterity\n",
            RING.replace("{ Suffix Modifier \"of the Pupil", "{ Fractured Suffix Modifier \"of the Pupil"),
            RING.replace("{ Suffix Modifier \"of the Pupil", "{ Crafted Prefix Modifier \"Opalescent\" (Tier: 7) }\n+85(80-89) to maximum Mana\n{ Suffix Modifier \"of the Pupil"),
            "", "hello", "Rarity: Rare\nItem Class: Rings", "Item Class: ", "Item Class: X\nRarity: Y\nZ\n--------\n--------\n", RING.replace("--------\n{ Prefix", "--------\n--------\n{ broken\n{ Prefix"),
            "Item Class: Stackable Currency\nRarity: Currency\nChaos Orb\n--------\nStack Size: 12/20\n", "Item Class: Boots\nRarity: Normal\nLaced Boots\n--------\nItem Level: 82\n",
            "Item Class: Waystones\nRarity: Rare\nBlighted Passage\nWaystone (Tier 15)\n--------\nItem Level: 80\n--------\nMonsters deal 22% of Damage as Extra Chaos\n",
            "Item Class: Boots\nRarity: Magic\nVirile Laced Boots of Magma\n--------\nQuality: +12% (augmented)\n--------\nItem Level: 82\n--------\n+30 to maximum Life\n+38% to Fire Resistance\n(a note)\nGreater Forgemark\n",
            RING.replace("\n", "\r\n"), RING.replace("127(", "١٢٧("), "\n\u00a0" + PLAIN, RING.replace("(Tier: 1)", "(Rank: 1)"), RING.replace("\"Virile\" (Tier: 1)", "\"Unheard\""),
            PLAIN.replace("+127 to maximum Life", "+300 to maximum Life\n+5 to Nothing At All"), PLAIN.replace("+6 to Intelligence", "+6 to Intelligence\n+6 to Intelligence\n+6 to Intelligence\n+6 to Intelligence"),
            RING + "{ Prefix Modifier }\n{ Prefix Modifier }\nDesecrated Prefix\n+5 to Strength\n", "Item Class: Rings\nYou cannot use this item. Its stats will be ignored\nRarity: Rare\nDoom Loop\nSapphire Ring\n"]


WISHES = (("Sapphire Ring", "life, 2 res, rarity"), ("Sapphire Ring", "max life 120, fire and cold res 40, chaos res t2, int"), ("Laced Boots", "35% ms\nhp t1\ntriple res t3"),
          ("Laced Boots", "I want movement speed t1 and life and fire resistance and cold resistance"), ("Crimson Amulet", "+3 minion levels, spirit 50"), ("Tattered Robe", "all res"), ("Wooden Club", "% phys t1, attack speed, crit multi"),
          *(("Sapphire Ring", t) for t in ("2 res", "2x res", "res x2", "res", "4 res", "5 res", "triple res", "2 res 40", "es", "damage", "fire res t3, any res t3", "fire res, 2 res", "2 res t99", "life, blorp, fire res", "life, fire res", "", " , ;",
                                           "any res, fire res, cold res, light res", "life, life", "all res", "life t0", "life t99999999999999999999", "LIFE T1", "İnt", "fire res 40 and any res", "3 res, 2 res", "res x2 t2, fire res", "life 9999", "life 120-139", "٣ res")),
          ("Tattered Robe", "es"), ("Ruby", "all res"), ("Ruby", "2 res"), ("Laced Boots", "all res 30"), ("Laced Boots", "life t1, fire res t2, cold res t3, chaos res t3, ms"))
CLUB = ("Akoyan Club", "One Hand Maces", "Critical Hit Chance: 5.00%", "Physical Damage: 302-538", "Quality: +20%", "Item Level: 82", "Requires: Level 78, 163 Str", "Gain 5% of Damage as Extra Damage of all Elements",
        "Generate 1 Glory when you kill an enemy", "(110-154)% increased Physical Damage P1", "15% reduced Attack Speed", "Adds (26-39) to (44-66) Physical Damage P1", "(15-19)% increased Physical Damage P8", "+(16-20) to Accuracy Rating",
        "+4 to Level of all Melee Skills S1", "(14-16)% increased Attack Speed S1", "Gain (28-35) Mana per enemy killed S2")         # as crafting simulators show it
PICTURES = (("Akoyan Club", "own", *CLUB), ("Akoyan Club", "", *CLUB), *(("Akoyan Club", "", l) for l in ("(135—154)% increased Physical Damage", "[170–179]% increased Physical Damage", "( 26 - 28 )% increased Attack Speed", "+(451-550) to Accuracy Rating")),
            ("Sapphire Ring", "own", "Sapphire Ring", "Item Level: 81", "+27% to Cold Resistance", "+127 to maximum Life", "+38% to Fire Resistance"), ("Sapphire Ring", "", "+127 to maximum Life T1", "+38% to Fire Resistance [S2]"),
            ("Sapphire Ring", "", "+127 (120-139) to maximum Life", "+38(36-40)% to Fire Resistance"), ("Sapphire Ring", "", "+27% to Cold Resistance", "+127 to maximum Life", "+43% to Cold Resistance"),
            ("Sapphire Ring", "", "Doom Loop", "Sapphire Ring", "Item Level: 81", "P1 +l27 to maximum Life", "S2 +38 % to Fire Resistance", "+6 to lntelligence", "Corrupted"),
            ("Sapphire Ring", "", "DOOM LOOP", "SAPPHIRE RING", "ITEM LEVEL: 81", "P1 +L27 TO MAXIMUM LIFE", "S2 +38 % TO FIRE RESISTANCE", "+6 TO LNTELLIGENCE", "CORRUPTED"), ("Sapphire Ring", "own"), ("Sapphire Ring", "", "", "x", "+5"),
            ("Sapphire Ring", "", "+22% to Chaos Resistance", "17% increased Rarity of Items found", "+99 to something else", "5% increased nothing"))
LINES = ("", " ", "+45 to maximum Life", "−5% to Fire Resistance", "Adds 5(3-8) to 12(10–15) Physical Damage", "+1.5(1-2) x", "5(-3-4)", "5(3-)", "5(3-4", "++5", "+-5", "1.2.3", "5.", ".5", "٣٤(١-٢)% x", "5  \t x\u00a0y ", "İ 5 K", "\x1c7\x1c", "P1: +l27 to maximum Life",
         "• * [P2] S1 +5", "+38 % x [T1]", "5 (1-2) x (3 – 4)", "1O% x 2O", "|5 l5 5I% I", "xyz abc [1.5-2.5]", "abc def (1-2) 3-4", "T12", "T123 x", "a—b–c’d", "5(1-2)(3-4)", "日5本", "5%  %", "1,234", "-5(−3-−4)", "+#5", "# + # +#")
RANGES = ("+127(120-139) to maximum Life", "+127 (120-139) to maximum Life", "Adds (26-39) to 50 Physical Damage", "(110-154)% increased", "(110-154) % increased", "+(16-20) to x", "-(3-5)% y", "−(3−5)% y", "[1.5 – 2.5]% z", "(1-2)(3-4) a", "(1-2)", "(1-2) 3",
          "5% (1-2) b", "5 (1-2)c", "x(1-2)c", "a (1-2)-(3-4)% b", "(0.5-1)% of (100-200) x (7-7) y", "Level (1-2", "(1000000-3000001) x", "9.(1-2)% x", "")
NUMBERS = ("0", "1", "-1", "0.1", "1.25", "2.675", "100000", "999999", "1000000", "1234567", "123456.5", "0.0001", "0.00001234", "12.34567", "99.99995", "9.999995", "0.99999951", "33.333333", "1e15", "0.05", "0.15", "0.25", "0.35", "6.65", "8.45", "-2.25", "1e-7", "100000.5")


def asked(seed, many):
    """All inputs. many: how often each random kind is asked; the fixed ones come once."""
    x, d = Inputs(seed), random.Random(seed + 1)
    parse = [("parse", t) for t in known()]
    parse += [("parse", x.item(d.choice([b for b in KINDS if FACTS["affixes"]["groups"][FACTS["affixes"]["bases"][b][0]][0] == cls]), plain)) for cls in dict.fromkeys(g[0] for g in FACTS["affixes"]["groups"]) for plain in (False, True)]
    parse += [("parse", x.broken(x.item(d.choice(KINDS), d.random() < .5))) for _ in range(3 * many)]
    parse += [("parse", x.item(d.choice(BASES), d.random() < .5, d.choice(("Rare", "Magic", "Unique")))) for _ in range(many)]
    wishes = [("wish", b, t, "82") for b, t in WISHES] + [("wish", "Sapphire Ring", "life, fire res", "10")]
    wishes += [("wish", d.choice(KINDS), x.wish(), d.choice(("100", "82", "60", "10"))) for _ in range(15 * many)]
    wishes += [("suggest", d.choice(KINDS), d.choice(x.WORDS)[:d.randint(1, 20)], d.choice(("3", "5", "12"))) for _ in range(5 * many)]
    lines = [("lines", *p) for p in PICTURES]
    for _ in range(6 * many):
        base = d.choice(KINDS)
        lines.append(("lines", base, d.choice(("", "own")), *x.lines(base)))
    for _ in range(2 * many):
        base = d.choice(KINDS)
        lines.append(("lines", base, d.choice(("", "own")), *x.lines(base, True)))
    lines += [("base", t) for t in ("Superior Sapphire Ring", "Virile Sapphire Ring of Magma", "Doom Loop", "SAPPHIRE RING", "Saphire Rng", "sapphire rings", "Ruby", "Rubi", "a Ruby b", "", "Superior", "SUPERIOR  LACED BOOTS", "Time-Lost Ruby")]
    for _ in range(3 * many):
        lines.append(("base", *(x.misread(b) for b in ("Doom Loop", d.choice(("", "Superior ", "Virile ")) + d.choice(BASES) + d.choice(("", " of Magma"))))))
        lines.append(("base", x.misread(d.choice(BASES))))
    lines += [("kind", *x.lines(d.choice(KINDS))) for _ in range(many)]
    small = [("line", t) for t in LINES] + [("range", t) for t in RANGES] + [("number", t) for t in NUMBERS] + [("pool", b) for b in KINDS] + [("whole pool", "Sapphire Ring")]
    small += [("line", x.misread(d.choice(x.lines(d.choice(KINDS))))) for _ in range(3 * many)]
    ring, plain, bow = known()[:3]
    small += [("same", a, b) for a, b in ((ring, ring), (ring, plain), (ring, bow), (bow, ring), (known()[22], ring), (ring, known()[22]), (known()[22], known()[22]), (known()[3], ring))]
    small += [("from item", ring, "Emerald Ring"), ("from item", ring, "Ruby"), ("from item", known()[7], "Sapphire Ring"), ("from item", known()[12], "Laced Boots")]
    small += [("from item", x.item(b, d.random() < .3), d.choice((b, d.choice(KINDS)))) for b in (d.choice(KINDS) for _ in range(2 * many))]
    for _ in range(2 * many):
        p = pool(d.choice(KINDS))
        lad = d.choice(list(p.ladders.values()))
        small.append(("words", p.base, lad.key, x.wish(), d.choice(("0", "0", "1", "4")), d.choice(("100", "30"))))
        small.append(("met", p.base, lad.key, str(d.randint(1, 9))))
    small.append(("met", "Sapphire Ring", " & ".join(pool("Sapphire Ring").resistance(e).key for e in I.ELEMENTS), "3"))
    for _ in range(many):
        words = [[w, 300 * (n % 3) + d.randint(0, 20), 40 * (n // 3) + d.randint(0, 12), 300 * (n % 3) + d.randint(40, 330), 40 * (n // 3) + d.randint(20, 34)] for n, w in enumerate(d.sample(x.WORDS, 7))]
        small.append(("rows", json.dumps(words)))
    return {"parse": parse, "wishes": wishes, "lines": lines, "small": small}


def cases(questions):
    out, broke = [], []
    for q in questions:
        try:
            out.append([list(q), *(list(map(str, r)) for r in answer(*q))])
        except (ValueError, IndexError, AttributeError) as e:       # the reference itself falls over this
            broke.append((q, f"{type(e).__name__}: {e}"))
    return out, broke


def write(path, rows):
    path.write_text("[" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows) + "]\n", encoding="utf-8", newline="\n")


def letters():
    """The runs of characters after the ASCII ones that Python takes for part of a word."""
    word, runs, start = re.compile(r"\w"), [], None
    for c in range(128, 0x110001):
        ok = c < 0x110000 and not 0xD800 <= c <= 0xDFFF and bool(word.match(chr(c)))
        if ok and start is None:
            start = c
        elif not ok and start is not None:
            runs += [start, c - 1]
            start = None
    rows = "\n".join("    " + ", ".join(f"0x{x:x}" for x in runs[i:i + 16]) + "," for i in range(0, len(runs), 16))
    (HERE / "letters.blood").write_text("namespace items.re\n\n/// What Python takes for a letter, digit or number (`\\w`) after the ASCII ones: first and last of each run, Unicode 16.0.\n"
                                        f"/// Written by `cases.py letters`; do not edit by hand.\npriv const LETTERS: [u32; {len(runs)}] = [\n{rows}\n]\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    if sys.argv[1:2] == ["letters"]:
        letters()
    elif sys.argv[1:2] == ["sweep"]:
        got = asked(int(sys.argv[4]), int(sys.argv[3]))
        rows, broke = cases([q for part in got.values() for q in part])
        write(Path(sys.argv[2]), rows)
        print(len(rows), "cases;", len(broke), "that Python itself cannot answer")
        for q, e in broke[:12]:
            print("  ", ascii(q)[:300], "->", e)
    else:
        size = 0
        for name, part in asked(7, 8).items():
            rows, broke = cases(part)
            write(HERE / "cases" / f"{name}.json", rows)
            size += (HERE / "cases" / f"{name}.json").stat().st_size
            print(name, len(rows), "cases", *(f"\n   Python cannot answer {ascii(q)[:200]}: {e}" for q, e in broke))
        print(size // 1024, "KB")
