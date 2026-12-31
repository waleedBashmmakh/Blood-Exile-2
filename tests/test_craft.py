"""The crafting adviser. Run:  python -m unittest discover tests

No window is shown, nothing outside is asked, and Qt has a clipboard of its own.
"""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
HERE = Path(__file__).parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import crafting
import history
import itemtext
import prices
import sheet
from craft_simulator import PRICES, Bench

FACTS = sheet.facts()
RING = """Item Class: Rings
Rarity: Rare
Doom Loop
Sapphire Ring
--------
Requirements:
Level: 65
--------
Item Level: 81
--------
{ Implicit Modifier — Elemental, Cold, Resistance }
+27(20-30)% to Cold Resistance
--------
{ Prefix Modifier "Virile" (Tier: 1) — Life }
+127(120-139) to maximum Life
{ Suffix Modifier "of Magma" (Tier: 2) — Elemental, Fire, Resistance }
+38(36-40)% to Fire Resistance
{ Suffix Modifier "of the Pupil" (Tier: 8) — Attribute }
+6(5-8) to Intelligence
"""
PLAIN = """Item Class: Rings
Rarity: Rare
Doom Loop
Sapphire Ring
--------
Requires: Level 65
--------
Item Level: 81
--------
+27% to Cold Resistance (implicit)
--------
+127 to maximum Life
+38% to Fire Resistance
+6 to Intelligence
"""


GOAL_CLUB = """Akoyan Club
One Hand Maces
Critical Hit Chance: 5.00%
Physical Damage: 302-538
Quality: +20%
Item Level: 82
Requires: Level 78, 163 Str
Gain 5% of Damage as Extra Damage of all Elements
Generate 1 Glory when you kill an enemy
(110-154)% increased Physical Damage P1
15% reduced Attack Speed
Adds (26-39) to (44-66) Physical Damage P1
(15-19)% increased Physical Damage P8
+(16-20) to Accuracy Rating
+4 to Level of all Melee Skills S1
(14-16)% increased Attack Speed S1
Gain (28-35) Mana per enemy killed S2""".splitlines()          # as crafting simulators show it: ranges instead of numbers


def pool(base):
    return itemtext.Pool(FACTS, base)


def want(base, text, level=82):
    p = pool(base)
    goals, lost = itemtext.wish(text, p, level)
    return [crafting.tiny(g, p) for g in goals], lost


def white(base, level=82):
    return itemtext.Item(pool(base).cls, "Normal", base, base, level)


class Reading(unittest.TestCase):
    def test_the_games_own_words(self):
        it = itemtext.parse(RING, FACTS)
        self.assertEqual((it.base, it.rarity, it.level, it.guess), ("Sapphire Ring", "Rare", 81, False))
        self.assertEqual([(a.side, a.mod.tier) for a in it.affixes], [("prefix", 1), ("suffix", 2), ("suffix", 8)])
        self.assertEqual(it.others, ["+27% to Cold Resistance"])

    def test_without_tiers(self):
        it = itemtext.parse(PLAIN, FACTS)
        self.assertTrue(it.guess)
        self.assertEqual(sorted((a.side, a.mod.tier) for a in it.affixes), [("prefix", 1), ("suffix", 2), ("suffix", 8)])

    def test_what_is_special(self):
        it = itemtext.parse(RING.replace("{ Suffix Modifier \"of Magma", "{ Fractured Suffix Modifier \"of Magma").replace("{ Prefix Modifier \"Virile", "{ Crafted Prefix Modifier \"Virile")
                            + "{ Desecrated Suffix Modifier \"of Ulaman\" (Tier: 1) }\n+15(13-17)% to Lightning and Chaos Resistances\n", FACTS)
        self.assertEqual([a.kind for a in it.affixes], ["crafted", "fractured", "", "desecrated"])
        self.assertTrue(it.affixes[0].crafted)
        self.assertEqual(it.affixes[3].mod.source, "abyss")
        self.assertEqual(itemtext.parse(RING + "--------\nCorrupted\n", FACTS).locked, "Corrupted")
        self.assertEqual(itemtext.parse(RING + "Desecrated Prefix\n", FACTS).affixes[-1].kind, "unrevealed")

    def test_announced_and_marked_lines(self):
        it = itemtext.parse(PLAIN.replace("(implicit)", "(implicit) (unscalable value)"), FACTS)
        self.assertEqual((len(it.affixes), it.others), (3, ["+27% to Cold Resistance"]))
        it = itemtext.parse(RING + "{ Desecrated Prefix Modifier }\nUnrevealed Desecrated Prefix\n{ Rune Modifier }\n+9 to Dexterity\n", FACTS)
        self.assertEqual([a.kind for a in it.affixes], ["", "", "", "unrevealed"])
        self.assertIn("+9 to Dexterity", it.others)

    def test_odd_texts_are_harmless(self):
        for text in ("", "hello", "Rarity: Rare\nItem Class: Rings", "Item Class: ", "Item Class: X\nRarity: Y\nZ\n--------\n--------\n", RING.replace("--------\n{ Prefix", "--------\n--------\n{ broken\n{ Prefix")):
            itemtext.parse(text, FACTS)
        orb = itemtext.parse("Item Class: Stackable Currency\nRarity: Currency\nChaos Orb\n--------\nStack Size: 12/20\n", FACTS)
        self.assertEqual((orb.base, orb.affixes), ("Chaos Orb", []))

    def test_every_modifier_is_known_again(self):
        """Every modifier of every kind of base, written as the game would, is read back as itself."""
        a = FACTS["affixes"]
        for base in {g: b for b, (g, _) in a["bases"].items()}.values():
            p = pool(base)
            for lad in p.ladders.values():
                for m in lad.mods[:1] + lad.mods[-1:]:
                    lines = itemtext.ranged(m.parts).split(" and ") if len(m.parts) > 1 else [itemtext.ranged(m.parts)]
                    text = [t.replace("#", "{}").format(*[f"{x[0]:g}({x[0]:g}-{x[1]:g})" for x in r]) for t, r in m.parts] or lines
                    f = {"side": m.side, "tier": m.tier, "name": m.name, "lines": text, "kind": "", "crafted": False}
                    got = itemtext._named(p, f).mod
                    self.assertIsNotNone(got, (base, text))
                    self.assertEqual((got.side, p.ladder(got).key), (m.side, lad.key), (base, text))


class Wishes(unittest.TestCase):
    def test_as_players_write(self):
        for base, text, expected in (
                ("Sapphire Ring", "life, 2 res, rarity", ["Life T3+", "Any Res T3+", "Any Res T3+", "Rarity % T2+"]),
                ("Sapphire Ring", "max life 120, fire and cold res 40, chaos res t2, int", ["Life T1", "Fire Res T2+", "Cold Res T2+", "Chaos Res T2+", "Intelligence T3+"]),
                ("Laced Boots", "35% ms\nhp t1\ntriple res t3", ["Movement Speed T1", "Life T1", "Fire Res T3+", "Cold Res T3+", "Lightning Res T3+"]),
                ("Laced Boots", "I want movement speed t1 and life and fire resistance and cold resistance", ["Movement Speed T1", "Life T3+", "Fire Res T3+", "Cold Res T3+"]),
                ("Crimson Amulet", "+3 minion levels, spirit 50", ["Minion levels T1", "Spirit T1"]),
                ("Tattered Robe", "all res", ["Fire Res T3+", "Cold Res T3+", "Lightning Res T3+"]),
                ("Wooden Club", "% phys t1, attack speed, crit multi", ["Physical Damage % T1", "Attack Speed T3+", "Crit damage T3+"])):
            self.assertEqual(want(base, text), (expected, []), text)

    def test_how_many_resistances(self):
        for text, many in (("2 res", 2), ("2x res", 2), ("res x2", 2), ("res", 1), ("4 res", 3), ("5 res", 3), ("triple res", 3)):
            got, lost = want("Sapphire Ring", text)
            self.assertEqual((len(got), lost, {g.rsplit(" ", 1)[1] for g in got}), (many, [], {"T3+"}), text)
        self.assertEqual(want("Sapphire Ring", "2 res 40"), (["Any Res T2+", "Any Res T2+"], []))

    def test_doubtful_words_are_asked_about(self):
        for text in ("es", "damage"):
            self.assertEqual(want("Sapphire Ring", text), ([], [text]))
        self.assertEqual(want("Tattered Robe", "es")[0], ["Energy Shield T3+"])

    def test_the_implicit_of_the_base_is_no_wish(self):
        lines = ["Sapphire Ring", "Item Level: 81", "+27% to Cold Resistance", "+127 to maximum Life", "+38% to Fire Resistance"]
        own = [itemtext.key(t) for t in FACTS["craft"]["implicits"]["Sapphire Ring"]]
        goals, _ = itemtext.goals_from_lines(lines, pool("Sapphire Ring"), own)
        self.assertEqual([crafting.tiny(g, pool("Sapphire Ring")) for g in goals], ["Life T1", "Fire Res T2+"])

    def test_any_resistance_beside_a_named_one(self):
        self.assertEqual(want("Sapphire Ring", "fire res t3, any res t3"), (["Fire Res T3+", "Any Res T3+"], []))
        p = pool("Sapphire Ring")
        goals, _ = itemtext.wish("fire res t3, any res t3", p)
        self.assertEqual(len(goals[1].keys), 2)
        self.assertEqual(crafting.Maker(p, FACTS, 82, goals, PRICES.get).trouble, "")
        self.assertEqual(want("Sapphire Ring", "fire res, 2 res"), (["Fire Res T3+", "Cold Res T3+", "Lightning Res T3+"], []))
        self.assertEqual(want("Sapphire Ring", "2 res t99")[0], ["Any Res T8+", "Any Res T8+"])

    def test_no_more_than_the_item_level_allows(self):
        self.assertEqual(want("Sapphire Ring", "life, fire res", 10), (["Life T7+", "Fire Res T8+"], []))

    def test_pictures_with_tags_ranges_and_an_implicit(self):
        read = lambda *l: [crafting.tiny(g, pool("Sapphire Ring")) for g in itemtext.goals_from_lines(list(l), pool("Sapphire Ring"))[0]]
        self.assertEqual(read("+127 to maximum Life T1", "+38% to Fire Resistance [S2]"), ["Life T1", "Fire Res T2+"])
        self.assertEqual(read("+127 (120-139) to maximum Life", "+38(36-40)% to Fire Resistance"), ["Life T1", "Fire Res T2+"])
        self.assertEqual(read("+27% to Cold Resistance", "+127 to maximum Life", "+43% to Cold Resistance"), ["Life T1", "Cold Res T1"])
        self.assertEqual([itemtext.class_in([l], FACTS) for l in ("Superior Sapphire Ring", "Virile Sapphire Ring of Magma", "Doom Loop")], ["Sapphire Ring", "Sapphire Ring", None])

    def test_says_what_it_did_not_understand(self):
        self.assertEqual(want("Sapphire Ring", "life, blorp, fire res"), (["Life T3+", "Fire Res T3+"], ["blorp"]))

    def test_half_a_word_finds_something(self):
        for typed, first in (("fir", "Fire"), ("lif", "Life"), ("chao", "Chaos"), ("dext", "Dexterity")):
            found = itemtext.suggestions(typed, pool("Sapphire Ring"))
            self.assertTrue(found and any(first in l.text for _, l in found[:4]), typed)

    def test_from_another_item(self):
        goals, lost = itemtext.goals_from_item(itemtext.parse(RING, FACTS), pool("Emerald Ring"))
        self.assertEqual([crafting.tiny(g, pool("Emerald Ring")) for g in goals], ["Life T1", "Fire Res T2+", "Intelligence T8+"])

    def test_from_a_picture_with_misreadings(self):
        lines = ["Doom Loop", "Sapphire Ring", "Item Level: 81", "P1 +l27 to maximum Life", "S2 +38 % to Fire Resistance", "+6 to lntelligence", "Corrupted"]
        goals, lost = itemtext.goals_from_lines(lines, pool("Sapphire Ring"))
        self.assertEqual(([crafting.tiny(g, pool("Sapphire Ring")) for g in goals], lost), (["Life T1", "Fire Res T2+", "Intelligence T8+"], 0))
        self.assertEqual(itemtext.class_in(lines, FACTS), "Sapphire Ring")
        capitals = [l.upper() for l in lines]               # as the game writes them
        self.assertEqual(itemtext.class_in(capitals, FACTS), "Sapphire Ring")
        self.assertEqual(len(itemtext.goals_from_lines(capitals, pool("Sapphire Ring"))[0]), 3)

    def test_windows_reads_a_real_picture(self):
        try:
            from uniques import Eye
            if not Eye().engine:
                self.skipTest("Windows has no text reader here")
        except ImportError:
            self.skipTest("no text reader")
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont
        im = Image.new("RGB", (460, 230), (8, 8, 8))
        d, f = ImageDraw.Draw(im), ImageFont.truetype("C:/Windows/Fonts/georgia.ttf", 19)
        for k, (t, c) in enumerate((("Sapphire Ring", (255, 255, 119)), ("Item Level: 81", (127, 127, 127)), ("+127 to maximum Life", (136, 136, 255)), ("+38% to Fire Resistance", (136, 136, 255)),
                                    ("+22% to Chaos Resistance", (136, 136, 255)), ("17% increased Rarity of Items found", (136, 136, 255)))):
            d.text((230 - d.textlength(t, f) / 2, 14 + 34 * k), t, c, f)
        lines = itemtext.read_picture(np.array(im))
        goals, _ = itemtext.goals_from_lines(lines, pool("Sapphire Ring"))
        self.assertEqual([crafting.tiny(g, pool("Sapphire Ring")).split(" T")[0] for g in goals], ["Life", "Fire Res", "Chaos Res", "Rarity %"], lines)


class Ranges(unittest.TestCase):
    def test_a_picture_from_a_crafting_simulator(self):
        p = pool("Akoyan Club")
        goals, lost = itemtext.goals_from_lines(GOAL_CLUB, p, [itemtext.key("Generate # Glory when you kill an enemy")])
        self.assertEqual([(g.keys[0], g.tier) for g in goals],
                         [("p|#% increased physical damage|#% reduced attack speed", 1), ("p|adds # to # physical damage", 1), ("p|#% increased physical damage|# to accuracy rating", 8),
                          ("s|# to level of all melee skills", 1), ("s|#% increased attack speed", 5), ("s|gain # mana per enemy killed", 2)])
        self.assertEqual(lost, 1)                                                           # the rune

    def test_the_same_with_other_signs(self):
        p = pool("Akoyan Club")
        for line, tier in (("(135—154)% increased Physical Damage", 3), ("[170–179]% increased Physical Damage", 1), ("( 26 - 28 )% increased Attack Speed", 1), ("+(451-550) to Accuracy Rating", 1)):
            goals, _ = itemtext.goals_from_lines([line], p)
            self.assertEqual([g.tier for g in goals], [tier], line)

    def test_numbers_with_a_range_beside_them_stay_numbers(self):
        self.assertEqual(itemtext.unspan("+127(120-139) to maximum Life"), ("+127(120-139) to maximum Life", None))
        self.assertEqual(itemtext.unspan("+127 (120-139) to maximum Life")[1], None)
        self.assertEqual(itemtext.unspan("Adds (26-39) to 50 Physical Damage"), ("Adds 32.5 to 50 Physical Damage", [(26, 39), (50, 50)]))


class Ways(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adviser = crafting.Adviser(FACTS)

    def plan(self, item, text, quick=True):
        goals, lost = itemtext.wish(text, self.adviser.pool(item.base), item.level)
        self.assertEqual(lost, [])
        return self.adviser.plan(item, goals, PRICES.get, stop=lambda: quick)

    def test_a_way_from_nothing_to_five(self):
        p = self.plan(white("Laced Boots"), "ms t2, life t3, triple res t3")
        self.assertEqual(p.steps[0].kind, "transmute")
        self.assertEqual(sorted(i for i in range(5) if i not in p.there), list(range(5)))
        self.assertTrue(all(0 < s.chance <= 1 and s.title for s in p.steps))
        self.assertAlmostEqual(p.total, sum(PRICES[n] * k for n, k in p.needs) + p.bases * p.base_cost, delta=p.total * .01)
        self.assertGreater(p.bases, 1)

    def test_asking_for_less_never_costs_more(self):
        last = 0
        for text in ("life t4", "life t4, fire res t4", "life t3, fire res t4", "life t3, fire res t3, cold res t3", "life t2, fire res t2, cold res t2"):
            now = self.plan(white("Sapphire Ring"), text).total
            self.assertGreaterEqual(now, last * .99, text)
            last = now

    def test_knows_when_it_is_finished(self):
        p = self.plan(itemtext.parse(RING, FACTS), "life t1, fire res t2")
        self.assertTrue(p.done and not p.steps)

    def test_one_flux_can_be_enough(self):
        p = self.plan(itemtext.parse(RING, FACTS), "life t1, lightning res t2")
        self.assertEqual([s.items for s in p.steps], [("Crackling Flux",)])
        self.assertIn("+38% to Fire Resistance", p.steps[0].text)

    def test_the_item_changes_and_so_does_the_way(self):
        free = self.plan(itemtext.parse(RING, FACTS), "life t1, fire res t2, mana t6")
        self.assertIn(free.steps[0].kind, ("exalt", "bone"))
        full = RING + "".join(f'{{ {s} Modifier "x" (Tier: 9) }}\n{t}\n' for s, t in (("Prefix", "+12(10-14) to maximum Mana"), ("Prefix", "+35(33-60) to Accuracy Rating"), ("Suffix", "+6(5-8) to Dexterity")))
        p = self.plan(itemtext.parse(full, FACTS), "life t1, fire res t2, mana t6")
        self.assertNotIn(p.steps[0].kind, ("exalt", "regal"))              # there is no room

    def test_a_way_that_goes_in_circles_is_not_taken(self):
        """Its equations have no answer; the dear way that won because of that cost twice as much."""
        p = self.plan(white("Wooden Club"), "% phys t1, attack speed, crit multi")
        self.assertLess(p.total, 21000)
        self.assertGreater(p.total, 15000)

    def test_there_is_a_way_at_every_item_level(self):
        """Where no tier is strong enough for a Perfect orb only the best one can come, also of the elements for a Flux."""
        for level in (50, 58, 70):
            for base, text in (("Laced Boots", "fire res t8"), ("Heavy Belt", "cold res t8, life t8"), ("Iron Crown", "lightning res t7")):
                p = self.plan(white(base, level), text)
                self.assertEqual(p.trouble, "", (base, level))
                self.assertLess(p.total, 30, (base, level))

    def test_uses_are_what_the_player_clicks(self):
        p = self.plan(itemtext.parse(RING, FACTS), "life t2, fire res t3, cold res t5", quick=False)
        keep = dict(p.ways)["Keep this item"]
        self.assertTrue(.05 < keep.own < .95)               # it can go wrong, and then a new base is needed
        for way in (p, keep):
            self.assertTrue(.4 < way.clicks / sum(k for _, k in way.needs) < 1.001)     # an omen or a second Flux is no click of its own

    def test_nothing_impossible_is_advised(self):
        for note, text, said in (("too low", "life t1, +3 minion levels", "item level 75"), ("too many", "life, mana, es, spirit", "room for 3"), ("two of a kind", "strength t1, +15 to strength and dexterity", "never be on one item")):
            p = self.plan(white("Crimson Amulet", 74 if note == "too low" else 82), text)
            self.assertIn(said, p.trouble, note)
            self.assertEqual(p.steps, [])
        self.assertIn("corrupted", self.plan(itemtext.parse(RING + "--------\nCorrupted\n", FACTS), "life").trouble)

    def _uses(self, item, text):
        goals, _ = itemtext.wish(text, self.adviser.pool(item.base), item.level)
        m, node, *_ = self.adviser.look(item, goals, PRICES.get)
        lo, hi = m.pa.searchsorted([node, node + 1])
        return m, node, [(m.uses[m.pu[r]], m.outcomes(node, r)) for r in range(lo, hi)]

    def _made(self, base, *rows, level=82):
        """A rare with these modifiers: (sentence, tier, kind)."""
        p, it = self.adviser.pool(base), white(base, level)
        it.rarity, it.name = "Rare", "Test"
        for text, tier, kind in rows:
            m = next(l for l in p.ladders.values() if l.texts == (text,) and (l.mods or kind == "desecrated")).mods
            m = m[tier - 1] if m else next(l for l in p.ladders.values() if l.texts == (text,)).special[0]
            it.affixes.append(itemtext.Affix(text, m.side, m, [], kind if kind != "crafted" else "crafted", kind == "crafted"))
        return it

    def test_a_side_that_is_locked_whole(self):
        it = self._made("Sapphire Ring", ("+# to maximum Life", 5, "fractured"), ("+# to maximum Mana", 5, "fractured"), ("+# to Accuracy Rating", 5, "fractured"))
        p = self.plan(it, "fire res t2, cold res t2")
        self.assertTrue(p.steps and not p.trouble, p.trouble)

    def test_two_locked_wishes_both_stay(self):
        it = self._made("Sapphire Ring", ("+# to maximum Life", 1, "fractured"), ("+#% to Fire Resistance", 1, "fractured"), ("+# to Accuracy Rating", 5, ""), ("+# to Dexterity", 6, ""))
        m, node, uses = self._uses(it, "life t1, fire res t1, cold res t1")
        for use, outs in uses:
            self.assertNotIn(use.kind, ("mark", "fracture"))
            if use.kind == "annul" and len(use.items) == 1:
                self.assertEqual(sorted(round(p, 3) for p, _ in outs), [.5, .5])        # only the two others can go
                self.assertTrue(all(int(m.M[b]) == int(m.M[node]) for _, b in outs))

    def test_the_fracturing_orb(self):
        deep = next(l for l in self.adviser.pool("Sapphire Ring").ladders.values() if not l.mods and l.special[0].source == "abyss" and l.side == "suffix")
        it = self._made("Sapphire Ring", (deep.texts[0], 0, "desecrated"), ("+# to maximum Life", 1, ""), ("+#% to Cold Resistance", 6, ""), ("+# to Accuracy Rating", 5, ""), ("+# to maximum Mana", 9, ""))
        goals = [itemtext.Goal((deep.key,)), *itemtext.wish("life t1, chaos res t1, rarity t1", self.adviser.pool(it.base), it.level)[0]]
        m, node, *_ = self.adviser.look(it, goals, PRICES.get)
        lo, hi = m.pa.searchsorted([node, node + 1])
        outs = next((m.outcomes(node, r) for r in range(lo, hi) if m.uses[m.pu[r]].kind == "fracture"), None)
        self.assertIsNotNone(outs, "the whole costs more than the orb, so it has to be looked at")
        self.assertIn(.25, [round(p, 3) for p, _ in outs])              # life, one of four; the desecrated one cannot be locked
        self.assertLess(sum(p for p, b in outs if b == m.again), .3)    # a miss costs a place, not the item

    def test_more_in_the_way_than_can_be_followed(self):
        it = self._made("Sapphire Ring", ("+# to maximum Life", 6, ""), ("+# to maximum Mana", 9, ""), ("+#% to Fire Resistance", 6, ""), ("+#% to Cold Resistance", 6, ""), ("#% increased Mana Regeneration Rate", 5, "crafted"))
        m, node, uses = self._uses(it, "life t1, mana t1, fire res t1, cold res t1, mana regen t1")
        self.assertFalse({u.kind for u, _ in uses} & {"swap", "essence"})        # there is a crafted one already

    def test_a_locked_item_is_not_marked_or_locked_again(self):
        it = itemtext.parse(RING.replace("{ Suffix Modifier \"of the Pupil", "{ Fractured Suffix Modifier \"of the Pupil"), FACTS)
        goals, _ = itemtext.wish("life t1, fire res t2, mana t4", self.adviser.pool(it.base), it.level)
        m, node, *_ = self.adviser.look(it, goals, PRICES.get)
        lo, hi = m.pa.searchsorted([node, node + 1])
        kinds = {m.uses[u].kind for u in m.pu[lo:hi]}
        self.assertTrue(kinds)
        self.assertFalse(kinds & {"mark", "fracture"})

    def test_only_one_crafted_modifier(self):
        it = itemtext.parse(RING.replace("{ Prefix Modifier \"Virile", "{ Crafted Prefix Modifier \"Virile"), FACTS)
        goals, _ = itemtext.wish("life t1, fire res t2, chaos res t4", self.adviser.pool(it.base), it.level)
        m, node, *_ = self.adviser.look(it, goals, PRICES.get)
        lo, hi = m.pa.searchsorted([node, node + 1])
        self.assertFalse({m.uses[u].kind for u in m.pu[lo:hi]} & {"swap", "essence"})

    def test_a_crafted_wish_counts_even_when_others_are_rarer(self):
        it = itemtext.parse(RING.replace("{ Suffix Modifier \"of the Pupil", "{ Crafted Prefix Modifier \"Opalescent\" (Tier: 7) }\n+85(80-89) to maximum Mana\n{ Suffix Modifier \"of the Pupil"), FACTS)
        goals, _ = itemtext.wish("life t4, mana t7, mana regen t2, chaos res t3", self.adviser.pool(it.base), it.level)
        m, node, *_ = self.adviser.look(it, goals, PRICES.get)
        lo, hi = m.pa.searchsorted([node, node + 1])
        self.assertFalse({m.uses[u].kind for u in m.pu[lo:hi]} & {"swap", "essence"})

    def test_a_bloodvial_is_on_the_list(self):
        pl = self.adviser.pool("Sapphire Ring")
        blood = next(l for l in pl.ladders.values() if not l.mods and l.special[0].source == "blood" and PRICES.get(l.special[0].vial))
        it = itemtext.parse(RING, FACTS)
        p = self.adviser.plan(it, [itemtext.Goal((blood.key,))], PRICES.get, 1, stop=lambda: True)
        self.assertGreater(dict(p.needs)[blood.special[0].vial], .5)
        self.assertTrue(p.steps[0].count >= 1)

    def test_waits_for_the_well_and_the_bench(self):
        self.assertEqual(self.plan(itemtext.parse(RING + "Desecrated Prefix\n", FACTS), "life t1").steps[0].kind, "reveal")

    def test_there_is_more_than_one_way(self):
        p = self.plan(itemtext.parse(RING, FACTS), "life t1, fire res t2, cold res t3, chaos res t3", quick=False)
        ways = dict(p.ways)
        self.assertIn("Fewer clicks", ways)
        self.assertLess(ways["Fewer clicks"].clicks, p.clicks)
        self.assertGreaterEqual(ways["Fewer clicks"].total, p.total * .98)
        self.assertTrue(p.other)
        self.assertTrue(all(more > -1e-6 and steps for more, steps in p.other))
        self.assertTrue(p.cheaper and all(cost < p.total for _, cost, _ in p.cheaper))

    def test_works_without_prices(self):
        goals, _ = itemtext.wish("life t3, fire res t3", self.adviser.pool("Sapphire Ring"), 82)
        p = self.adviser.plan(white("Sapphire Ring"), goals, crafting.USUAL.get, stamp=1, stop=lambda: True)
        self.assertTrue(p.steps and not p.trouble)

    def test_every_kind_of_base(self):
        """A simple wish on each: nothing breaks, whatever the base can have."""
        for base in {g: b for b, (g, _) in FACTS["affixes"]["bases"].items()}.values():
            pl = self.adviser.pool(base)
            pick = [next(l for l in pl.ladders.values() if l.side == s and l.mods) for s in ("prefix", "suffix")]
            goals = [itemtext.Goal((l.key,), max(1, len(l.mods) - 1)) for l in pick]
            p = self.adviser.plan(white(base), goals, PRICES.get, stop=lambda: True)
            self.assertTrue(p.steps and not p.trouble, (base, p.trouble))


class Verdict(unittest.TestCase):
    """Whether an item has failed, can still get there, or is at least good for half the value."""
    BASE = "Akoyan Club"

    @classmethod
    def setUpClass(cls):
        p = pool(cls.BASE)
        cls.goals, _ = itemtext.goals_from_lines(GOAL_CLUB, p, [itemtext.key("Generate # Glory when you kill an enemy")])
        cls.goals = [cls.goals[i] for i in (0, 1, 3, 4)]
        cls.adviser = crafting.Adviser(FACTS)

        def affix(side, k, tier):
            return itemtext.Affix(k, side, next(m for m in p.ladders[k].mods if m.tier == tier))
        cls.flat, cls.melee = affix("prefix", "p|adds # to # physical damage", 1), affix("suffix", "s|# to level of all melee skills", 1)
        cls.junk = [affix("prefix", "p|# to accuracy rating", 8), affix("suffix", "s|gain # mana per enemy killed", 7)]

    def plan(self, rarity, *affixes, **more):
        seen = []
        item = itemtext.Item(pool(self.BASE).cls, rarity, "x", self.BASE, 82, affixes=list(affixes), **more)
        with mock.patch.object(self.adviser, "_cheaper", lambda *a: []):         # which takes longest and is tested elsewhere
            return self.adviser.plan(item, self.goals, PRICES.get, 1, 400.0, early=seen.append), seen

    def test_a_good_one(self):
        p, seen = self.plan("Rare", self.flat, self.melee)
        o = p.odds
        self.assertEqual(o.state, "goal")
        self.assertGreater(o.own, .3)
        self.assertGreater(o.half, o.own + .1)
        self.assertGreaterEqual(o.share, crafting.HALF)
        self.assertEqual(len(o.without), 1)
        self.assertTrue(400 < o.now < o.full)
        risks = {x.name: x for x in o.risks}                    # both of its modifiers are wished for: whatever goes, a wish goes
        self.assertEqual(set(risks), {"Orb of Annulment", "Chaos Orb", "Vaal Orb"})
        self.assertAlmostEqual(risks["Orb of Annulment"].lose, 1)
        self.assertLess(risks["Orb of Annulment"].after, o.now * .7)
        self.assertTrue(risks["Vaal Orb"].final and risks["Vaal Orb"].after <= o.now + 1)
        self.assertRegex(crafting.verdict(p)[0], r"^Goal \d+%  ·  half value ")
        first = next(i for i, q in enumerate(seen) if q.odds)
        self.assertFalse(any(q.ways or q.cheaper for q in seen[:first + 1]))         # it is the first thing said after the way itself

    def test_annulment_with_something_to_lose_and_something_not(self):
        p, _ = self.plan("Rare", self.flat, *self.junk)
        annul = next(x for x in p.odds.risks if x.name == "Orb of Annulment")
        self.assertAlmostEqual(annul.lose, 1 / 3, places=2)     # one of the three is a wish

    def test_as_close_as_it_can_get(self):
        """When the whole is out of reach the player is offered what this item can still become, and a click goes for it."""
        whole, seen = self.goals, []
        type(self).goals = whole[:3]
        self.addCleanup(setattr, type(self), "goals", whole)
        p, _ = self.plan("Rare", self.melee, *self.junk)
        for t in (p.odds.near,) if p.odds.near else ():
            seen.append(t)
            self.assertGreater(t[0] * t[1], p.odds.own)
            self.assertEqual(len(t[3]), 2)
            self.assertIn(self.goals[2], t[3])                  # what is on it already is never given up
        self.assertTrue(seen, vars(p.odds))

    def test_a_bad_one(self):
        p, _ = self.plan("Rare", *self.junk)
        self.assertEqual((p.odds.state, crafting.verdict(p)), ("failed", ("Failed: no better than a new base", -1)))

    def test_the_goal_is_gone_but_half_is_not(self):
        o = crafting.Odds(.01, "half", 100, 900, .4, .6, ["Life"])
        p = crafting.Plan(itemtext.Item("Rings", "Rare", "x", "Sapphire Ring", 82), self.goals, steps=[crafting.Step("exalt", "Exalted Orb")], odds=o)
        self.assertEqual(crafting.verdict(p), ("Goal failed  ·  half value 40%", -1))

    def test_what_a_budget_is_enough_for(self):
        """The nearest versions of the wish that fit, each no dearer than the sum."""
        item, seen = itemtext.Item(pool(self.BASE).cls, "Normal", "x", self.BASE, 82), []

        class Enough(Exception):
            pass

        def early(q):
            seen.append(q)
            if q.looked:
                raise Enough
        self.goals = self.goals[1:]                             # flat damage, melee levels, speed
        whole = self.adviser.plan(item, self.goals, PRICES.get, 1, 100.0).total
        with self.assertRaises(Enough):
            self.adviser.plan(item, self.goals, PRICES.get, 1, 100.0, early=early, budget=whole * .3)
        q = seen[-1]
        self.assertTrue(q.within)
        for cost, wishes, differs in q.within:
            self.assertLessEqual(cost, whole * .3 + .1)
            self.assertTrue(differs)
            again = self.adviser.plan(item, wishes, PRICES.get, 1, 100.0)
            self.assertAlmostEqual(again.total, cost, delta=cost * .02 + .1)        # and it is what the way itself costs then
        self.assertGreater(len(q.within[0][1]), 1)
        seen.clear()
        self.adviser.plan(item, self.goals, PRICES.get, 1, 100.0, early=seen.append, budget=whole * 2)
        self.assertFalse(any(x.within or x.looked for x in seen))                   # enough money: nothing to look for

    def test_sums_in_words(self):
        from craft_view import budget_of
        for text, n in (("50 div", 50), ("budget 50", 50), ("max 1.5 divines", 1.5), ("2,000 ex", 10), ("my budget: 1k div", 1000), ("life 50", None), ("50", None), ("2 res", None), ("35% ms", None)):
            self.assertEqual(budget_of(text, 200), n, text)

    def test_a_new_base_has_not_failed(self):
        p, _ = self.plan("Normal")
        self.assertEqual(p.odds.state, "new")
        self.assertRegex(crafting.verdict(p)[0], r"^1 in \d+ gets there$")

    def test_what_cannot_be_said(self):
        self.assertEqual(crafting.verdict(None), ("", 0))
        self.assertEqual(crafting.verdict(self.plan("Rare", self.flat, locked="Corrupted")[0]), ("", 0))


class InThePackage(unittest.TestCase):
    def test_the_process_finds_its_files(self):
        """The Python in the package does not look for modules beside the file it starts; -P does the same here."""
        import subprocess
        import threading
        import craft_worker
        real, got, done = subprocess.Popen, [], threading.Event()

        def answered(turn, plan, last):
            got.append(plan)
            if last:
                done.set()
        helper = craft_worker.Helper(answered)
        goals, _ = itemtext.wish("life t3", pool("Sapphire Ring"), 82)
        with mock.patch.object(craft_worker.subprocess, "Popen", lambda args, **k: real([args[0], "-P", *args[1:]], **k)):
            helper.ask(1, white("Sapphire Ring"), goals, PRICES, 0, crafting.BASE)
        self.addCleanup(helper.stop)
        self.assertTrue(done.wait(60))
        self.assertIsNotNone(got[-1])
        self.assertFalse(got[-1].trouble)
        self.assertTrue(got[-1].steps)


class Promises(unittest.TestCase):
    """What the adviser says it costs, against items really rolled one modifier at a time."""

    def check(self, base, text, level, most):
        said, real, sure, n = Bench(FACTS, base, text, level).compare(12, least=101)
        self.assertGreater(n, 100)
        self.assertLess(abs(said - real), real * most + 3 * sure, f"{base} [{text}]: promised {said:.0f}, really {real:.0f} ± {sure:.0f} ({n} items)")

    def test_ring(self):
        self.check("Sapphire Ring", "life t3, fire res t3, cold res t3", 82, .12)

    def test_belt_with_any_two(self):
        self.check("Heavy Belt", "life t3, 2 res t4", 82, .10)

    def test_club(self):
        self.check("Wooden Club", "% phys t4, flat phys t3", 82, .10)

    def test_the_best_tiers(self):
        self.check("Sapphire Ring", "life t2, fire res t2, cold res t2", 82, .16)

    def test_five_on_boots(self):
        self.check("Laced Boots", "ms t3, life t4, 2 res t4, chaos res t4", 78, .15)


def bag(screen, items):
    """A picture of the game with these items in the bag: (column, row, across, down, ground). Returns it and where they lie."""
    import numpy as np
    w, h = screen
    s, rgb, places = h / 1600, np.zeros((h, w, 3), np.uint8), []
    left, top, c = w - 962.2 * s, 873.3 * s, 78 * s
    rgb[:] = (12, 11, 10)
    dice = np.random.default_rng(3)
    for col, row, many, high, ground in items:
        x, y = left + col * c, top + row * c
        rgb[round(y):round(y + high * c), round(x):round(x + many * c)] = {"blue": (6, 6, 42), "red": (48, 2, 2)}[ground]
        a, b = many * c * .3, high * c * .42                    # something round and rough in the middle
        yy, xx = np.mgrid[round(y):round(y + high * c), round(x):round(x + many * c)]
        inside = ((xx - x - many * c / 2) / a) ** 2 + ((yy - y - high * c / 2) / b) ** 2 < 1
        rgb[yy[inside], xx[inside]] = dice.integers(60, 200, (inside.sum(), 1)) + dice.integers(0, 20, (inside.sum(), 3))
        places.append((x, y, many * c, high * c))
    for k in range(13):
        rgb[round(top):round(top + 5 * c), round(left + k * c)] = (52, 48, 44)
    for k in range(6):
        rgb[round(top + k * c), round(left):round(left + 12 * c)] = (52, 48, 44)
    return rgb, places


class Spot(unittest.TestCase):
    """The item under the mouse is found, whichever of its squares the mouse is on."""
    ITEMS = [(0, 0, 2, 1, "blue"), (2, 0, 1, 2, "blue"), (3, 0, 2, 4, "red"), (5, 0, 2, 3, "blue"), (7, 0, 2, 3, "blue"), (9, 0, 2, 2, "red"), (0, 1, 1, 1, "blue"), (0, 2, 2, 2, "blue"), (11, 4, 1, 1, "red")]

    def test_every_square_of_every_item(self):
        import spot
        for screen in ((1920, 1080), (2560, 1440), (3840, 2160), (1280, 720), (3440, 1440)):
            rgb, places = bag(screen, self.ITEMS)
            c = 78 * screen[1] / 1600
            for (_, _, many, high, _), (x, y, w, h) in zip(self.ITEMS, places):
                for a in range(many):
                    for b in range(high):
                        got = spot.find(rgb, (x + (a + .5) * c, y + (b + .4) * c), (many, high))
                        self.assertIsNotNone(got, (screen, many, high))
                        self.assertLess(max(abs(p - q) for p, q in zip(got, (x, y, w, h))), 4, (screen, (many, high), (a, b)))

    def test_no_frame_where_there_is_no_bag(self):
        import numpy as np
        import spot
        self.assertIsNone(spot.find(np.zeros((1080, 1920, 3), np.uint8), (1500, 700), (1, 1)))
        self.assertIsNone(spot.find(np.random.default_rng(1).integers(0, 60, (1080, 1920, 3), np.uint8), (1500, 700), (2, 2)))
        self.assertIsNone(spot.find(bag((1920, 1080), self.ITEMS)[0], (960, 300), (1, 1)))

    def test_the_place_for_crafting_in_the_currency_tab(self):
        import numpy as np
        import spot
        self.assertEqual(spot.find(np.zeros((1080, 1920, 3), np.uint8), (330, 450), (1, 1), [(291, 364, 81, 162)]), (291, 364, 81, 162))


class TheWindow(unittest.TestCase):
    """The adviser in the whole app, without the game, the screen, the shortcuts or the internet."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        import overlay
        cls.overlay = overlay
        cls.patches = [mock.patch.object(overlay, "STORE", Path(cls.dir.name)), mock.patch.object(overlay.Watcher, "start"), mock.patch.object(overlay.Watcher, "stop"),
                       mock.patch.object(overlay.HotKeys, "claim"), mock.patch.object(overlay.App, "refresh_prices"), mock.patch.object(overlay.App, "look_for_update"),
                       mock.patch.object(overlay.App, "refresh_uniques"), mock.patch.object(overlay.App, "_read_log"), mock.patch.object(history, "log_file", lambda: None),
                       mock.patch.object(overlay.screen, "cursor", lambda: (100, 100)), mock.patch.object(overlay.QDesktopServices, "openUrl")]
        for p in cls.patches:
            p.start()
        cls.qt = overlay.QApplication.instance() or overlay.QApplication([])
        cls.app = overlay.App(cls.qt)
        cls.app.cfg["league"] = "Test"
        cls.app.book = prices.Book("Test", 1.0, {n: v / 380 for n, v in PRICES.items()}, {"divine": 1.0, "exalted": 380.0, "chaos": 15.0})

    @classmethod
    def tearDownClass(cls):
        cls.app.steps.stop()
        cls.qt.clipboard().dataChanged.disconnect(cls.app.on_clipboard)        # the next test class has an app of its own
        for p in cls.patches:
            p.stop()

    def setUp(self):
        self.held = False
        p = mock.patch.object(self.overlay.screen, "held", lambda *keys: self.held and set(keys) <= {0x11, 0x12})
        p.start()
        self.addCleanup(p.stop)
        self.app.cfg["wishes"], self.app.cfg["ask_prices"] = {}, False
        self.app.on_game((0, 0, 1920, 1080))

    def tearDown(self):
        self.app.rest_adviser()
        self.app.craft_kept, self.app.cfg["craft_several"] = None, False

    def copy(self, text, held=False):
        self.held = held
        self.qt.clipboard().setText(text)
        self.qt.processEvents()
        self.held = False

    def wait(self, ready, seconds=40):
        end = time.time() + seconds
        while not ready() and time.time() < end:
            self.qt.processEvents()
            time.sleep(.005)
        self.assertTrue(ready(), "took too long")

    def test_only_its_own_keys_open_it(self):
        self.copy(PLAIN)
        self.assertFalse(self.app.craft_window and self.app.craft_window.isVisible())
        self.copy("my secret", held=True)
        self.assertFalse(self.app.craft_window and self.app.craft_window.isVisible())
        self.copy(RING, held=True)
        self.assertTrue(self.app.craft_window.isVisible())
        self.assertEqual(self.app.craft_window.item.base, "Sapphire Ring")

    def test_wish_craft_copy_again(self):
        self.copy(RING, held=True)
        w = self.app.craft_window
        w.field.setText("life t1, fire res t2, chaos res t4")
        w._enter()
        self.wait(lambda: w.result and w.result.steps)
        self.assertEqual(sorted(w.result.there), [0, 1])
        first = w.result.steps[0].kind
        self.assertIn(first, ("exalt", "bone", "swap", "chaos"))
        self.copy(PLAIN.replace("+6 to Intelligence\n", "+6 to Intelligence\n+17% to Chaos Resistance\n"), held=True)
        self.assertEqual(len(w.goals), 3)
        self.wait(lambda: w.result and w.result.done)
        saved = json.loads(Path(self.dir.name, "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(len(saved["wishes"]["Rings"]), 3)
        # another kind of item has its own wishes, and the ring's come back
        self.app.craft_base("Laced Boots")
        self.assertEqual(w.goals, [])
        self.copy(RING, held=True)
        self.assertEqual(len(w.goals), 3)

    def test_it_says_what_to_do_and_what_a_step_brought(self):
        self.app.hotkey("adviser")
        w = self.app.craft_window
        self.assertEqual(w.now()[0], 0)
        self.copy(RING, held=True)
        self.assertEqual(w.now()[0], 1)
        w.field.setText("life t2, fire res t3, cold res t5")
        w._enter()
        self.assertEqual(w.now(), (2, "Working out the best way …"))
        self.wait(lambda: w.job.whole)
        orb = w.result.steps[0].items[0]
        self.assertTrue(w.now()[1].startswith(f"Use {orb}") and "Alt+C again" in w.now()[1])
        self.copy(RING, held=True)                              # only looked at: nothing was done
        self.assertEqual(w.job.work, [])
        self.wait(lambda: w.job.whole)
        more = RING + '{ Prefix Modifier "Beryl" (Tier: 12) — Mana }\n+12(10-14) to maximum Mana\n'
        self.copy(more, held=True)
        self.assertEqual([(d.came, d.gone, d.good) for d in w.job.work], [(["+12 to maximum Mana"], [], 0)])
        self.assertAlmostEqual(w.job.work[0].cost, PRICES[orb], delta=.01)
        self.assertIn("not on your list", w.job.work[0].says())
        self.wait(lambda: w.job.whole)
        self.assertFalse(w.grab().isNull())
        self.copy(more + '{ Suffix Modifier "of the Yeti" (Tier: 4) — Elemental, Cold, Resistance }\n+28(26-30)% to Cold Resistance\n', held=True)
        self.assertEqual([d.good for d in w.job.work], [0, 1])
        self.wait(lambda: w.result and w.result.done)
        self.assertEqual(w.now()[0], 3)
        self.assertFalse(w.grab().isNull())
        self.copy(RING.replace("Doom Loop", "Grim Knot").replace("+127", "+130").replace("+38", "+37").replace("+6(", "+7("), held=True)     # another ring
        self.assertEqual(w.job.work, [])

    def test_the_other_ways_are_folded_away(self):
        self.copy(RING, held=True)
        w = self.app.craft_window
        w.field.setText("life t2, fire res t3, cold res t5")
        w._enter()
        self.wait(lambda: w.job.whole)
        w.grab()
        does = lambda: {z[1].split(":")[0] for z in w.zones}
        self.assertFalse(does() & {"way", "or", "less"})
        w._do("more")
        w.grab()
        self.assertIn("way", does())
        self.assertTrue(self.app.cfg["craft_more"])
        w._do("more")
        self.assertFalse(self.app.cfg["craft_more"])

    def test_alt_c_is_enough(self):
        with mock.patch.object(self.overlay.screen, "copy_item", side_effect=lambda: self.qt.clipboard().setText(RING)):
            self.app.hotkey("craft")
            self.qt.processEvents()
        self.assertTrue(self.app.craft_window.isVisible())
        with mock.patch.object(self.overlay.screen, "user") as user:
            k = self.overlay.HotKeys()
            k.craft(True)                                       # the game is not in front
            user.RegisterHotKey.assert_not_called()
            k.on = True
            k.craft(True)
            user.RegisterHotKey.assert_called_once_with(None, 13, 0x4001, ord("C"))

    def test_everything_can_be_clicked(self):
        self.copy(RING, held=True)
        w = self.app.craft_window
        w._do("same")
        self.wait(lambda: w.result and w.result.done)
        w.field.setText("fire res t2, cold res t3, mana t4, life t1")
        w._do("clear")
        w._enter()
        self.wait(lambda: w.job.whole)
        self.assertFalse(w.grab().isNull())
        for action in {z[1] for z in w.zones if z[1] and z[1].split(":")[0] in ("way", "or", "branch", "copy", "base")}:
            w._do(action)
            self.assertFalse(w.grab().isNull(), action)
        tier = w.goals[0].tier
        w._do("tier:0")
        self.assertEqual(w.goals[0].tier, tier + 1)
        w._do("tier:0", back=True)
        self.assertEqual(w.goals[0].tier, tier)
        w._do("drop:0")
        self.assertEqual(len(w.goals), 3)

    def test_typing_a_base_and_offers(self):
        w = self.app.open_adviser()
        w.field.setText("sapphire r")
        w.grab()
        self.assertIn("base:Sapphire Ring", [z[1] for z in w.zones])
        w._do("base:Sapphire Ring")
        w.field.setText("chaos")
        w.grab()
        w._do(next(z[1] for z in w.zones if z[1].startswith("add:")))
        self.assertEqual([crafting.tiny(g, w.pool()).split(" T")[0] for g in w.goals], ["Chaos Res"])

    def test_a_picture_gives_the_wishes(self):
        self.copy(RING, held=True)
        w = self.app.craft_window
        self.app.got_picture(["Sapphire Ring", "+127 to maximum Life", "+38% to Fire Resistance", "17% increased Rarity of Items found"])
        self.assertEqual((len(w.goals), len(w.spare)), (3, 0))
        self.app.got_picture([])
        self.assertTrue(w.say_bad)
        self.assertEqual(len(w.goals), 3)

    def test_a_picture_is_captured_and_trimmed(self):
        """The main modifiers are wished for, the filler stands by, and all can be taken away and back."""
        lines = ["Doom Loop", "Sapphire Ring", "+127 to maximum Life", "+38% to Fire Resistance", "+22% to Chaos Resistance", "+6 to Intelligence", "+12 to maximum Mana"]
        self.app.got_picture(lines)                         # no item yet: the picture says what it is
        w = self.app.craft_window or self.app.open_adviser()
        name = lambda goals: [crafting.tiny(g, w.pool()).split(" T")[0] for g in goals]
        self.assertEqual((w.item.base, name(w.goals), name(w.spare)), ("Sapphire Ring", ["Life", "Fire Res", "Chaos Res"], ["Intelligence", "Mana"]))
        w._do("drop:1")
        self.assertEqual((name(w.goals), name(w.spare)), (["Life", "Chaos Res"], ["Fire Res", "Intelligence", "Mana"]))
        w.grab()
        self.assertIn("back:0", [z[1] for z in w.zones])
        w._do("back:0")
        self.assertEqual((name(w.goals), name(w.spare)), (["Life", "Chaos Res", "Fire Res"], ["Intelligence", "Mana"]))
        self.app.got_picture(["Laced Boots", "35% increased Movement Speed", "+101 to maximum Life"])       # another kind of item
        self.assertEqual((w.item.base, name(w.goals)), ("Laced Boots", ["Movement Speed", "Life"]))
        self.app.craft_window.item = None
        self.app.got_picture(["35% increased Movement Speed", "+38% to Fire Resistance"])                   # no name on it
        self.assertEqual(w.item.cls, "Boots")

    def test_leaves_with_the_game_and_comes_back(self):
        p = mock.patch.object(self.overlay.screen, "game_seen", lambda: False)        # another program covers it
        p.start()
        self.addCleanup(p.stop)
        w = self.app.open_adviser()
        with mock.patch.object(w.__class__, "isActiveWindow", lambda s: False):
            self.app.on_game(None)
            self.app.leave_sheet()
            self.assertFalse(w.isVisible())
        self.app.on_game((0, 0, 1920, 1080))
        self.assertTrue(w.isVisible())
        self.app.toggle_adviser()
        self.assertFalse(w.isVisible())

    def test_only_in_friendly_places(self):
        """In a map it is off, holds nothing, and does not look at what is copied; at home it knows the item again."""
        self.copy(RING, held=True)
        w = self.app.craft_window
        w.field.setText("life t1, fire res t2")
        w._enter()
        self.wait(lambda: w.result)
        with mock.patch.object(self.app.place, "code", "MapMausoleum"), mock.patch.object(self.app.place, "read", lambda: True), mock.patch.object(self.app.tray, "showMessage") as said:
            self.app.follow_player()
            self.assertEqual((self.app.craft_window, self.app.adviser, self.app.helper.process), (None, None, None))
            with mock.patch.object(itemtext, "parse", side_effect=AssertionError("not here")):
                self.copy(PLAIN, held=True)
            self.app.toggle_adviser()
            self.app.got_picture(["Sapphire Ring", "+127 to maximum Life"])
            self.assertIsNone(self.app.craft_window)
            self.assertIn("hideout", said.call_args[0][1])
        for code in ("HideoutDivine", "G3_town", "Abyss_Hub", "IncursionHubEndgame", "SomeNewHideout"):
            with mock.patch.object(self.app.place, "code", code):
                self.assertTrue(self.app.may_craft(), code)
        for code in ("MapMausoleum", "G1_4", "Sanctum_1_Foyer_1", "MapHideoutCanal_Claimable", "SomethingNew"):
            with mock.patch.object(self.app.place, "code", code):
                self.assertFalse(self.app.may_craft(), code)
        self.app.toggle_adviser()
        w = self.app.craft_window
        self.assertEqual((w.item.base, len(w.goals)), ("Sapphire Ring", 2))
        self.wait(lambda: w.result)

    def test_the_frame_sits_on_the_item_and_leaves_with_it(self):
        import numpy as np
        picture, at = bag((1920, 1080), [(4, 1, 1, 1, "blue")])
        x, y, w, h = at[0]
        mouse = [(x + 20, y + 20)]
        with mock.patch.object(self.overlay.screen, "grab", lambda *r: picture), mock.patch.object(self.overlay.screen, "cursor", lambda: mouse[0]), \
                mock.patch.object(self.overlay.screen, "peek", lambda a, b, c, d: picture[round(b):round(b + d), round(a):round(a + c)]):
            self.copy(RING, held=True)
            f = self.app.craft_window.job.frame
            self.assertTrue(f.isVisible() and f.quiet)
            self.assertLess(abs(f.x() + f.item.x() - x) + abs(f.y() + f.item.y() - y), 5)
            win = self.app.craft_window
            win.field.setText("life t1, fire res t2, chaos res t4")
            win._enter()
            self.wait(lambda: win.result and win.result.steps)
            self.app.watch_frames()
            self.assertEqual((f.state, f.step.kind), ("go", win.result.steps[0].kind))
            mouse[0] = (30, 30)
            self.app.watch_frames()
            self.assertTrue(f.isVisible() and not f.quiet)
            self.assertFalse(f.grab().isNull())
            kept, picture = picture, np.zeros_like(picture)         # the bag is closed, or the item was moved
            self.app.watch_frames()
            self.assertFalse(f.isVisible())
            picture = kept
            self.app.watch_frames()
            self.assertTrue(f.isVisible())
            win.close()
            self.assertFalse(f.isVisible())

    def test_the_verdict_on_the_item_and_in_the_window(self):
        self.copy(RING, held=True)
        w = self.app.craft_window
        w.field.setText("life t1, fire res t2, chaos res t4")
        w._enter()
        self.wait(lambda: w.result and w.result.odds and w.result.odds.risks)
        frame = w.job.frame or self.overlay.craft_view.ItemFrame(w.icons)
        frame.put((400, 300, 60, 60), .9, (0, 0, 1920, 1080))
        frame.tell(w.result, w.goals)
        self.assertTrue(frame.verdict[0].startswith("Goal "))
        self.assertFalse(frame.grab().isNull() or w.grab().isNull())
        kept, gone = w.goals[:2], w.goals[2]
        for state, words in (("near", "Goal failed"), ("half", "Goal failed"), ("failed", "Failed")):
            odds = crafting.Odds(.01, state, 50, 900, .3, .5, ["Chaos Res"], (.4, .3, ["Chaos Res"], kept) if state != "failed" else ())
            q = crafting.replace(w.result, odds=odds)
            w.show_plan(q)
            frame.tell(q, w.goals)
            self.assertTrue(frame.verdict[0].startswith(words))
            self.assertFalse(frame.grab().isNull() or w.grab().isNull())
            self.assertEqual(bool([z for z in w.zones if z[1] == "near"]), state != "failed")
        self.assertIn("This one has failed", w.now()[1])
        self.assertEqual(frame.words, "")
        w.show_plan(crafting.replace(w.result, odds=crafting.replace(w.result.odds, state="near", near=(.4, .3, ["Chaos Res"], kept))))
        w._do("near")
        self.assertEqual((w.goals, w.spare[0]), (kept, gone))

    def test_it_follows_what_is_done_to_the_item(self):
        """A click on the item with an orb: it is copied once more by itself, and the way before stays until the new one is there."""
        self.copy(RING, held=True)
        app, w, screen = self.app, self.app.craft_window, self.overlay.screen
        w.field.setText("life t1, fire res t2, chaos res t4")
        w._enter()
        self.wait(lambda: w.job.whole)
        app.frame_job(w.job, ((0, 0, 1920, 1080), (400, 300, 60, 60), app.glance(__import__("numpy").zeros((60, 60, 3), "uint8") + 9)))
        after, copies = RING, []
        down, mouse = [False], [(430, 330)]

        def held(*keys):
            return keys == (1,) and down[0]

        def copy(names=False):
            copies.append(names)
            self.qt.clipboard().setText("")
            self.qt.clipboard().setText(after)
            return True

        def spend(seconds):
            end = time.time() + seconds
            while time.time() < end:
                app.mind_clicks()
                self.qt.processEvents()
                time.sleep(.01)
        with mock.patch.object(screen, "held", held), mock.patch.object(screen, "cursor", lambda: mouse[0]), mock.patch.object(screen, "copy_item", side_effect=copy):
            spend(.4)
            self.assertEqual(copies, [])                        # nobody clicked
            before = w.result
            down[0] = True
            spend(.05)
            down[0] = False
            spend(.4)
            self.assertEqual(copies, [True])
            self.assertTrue(w.result is before)                 # nothing had changed yet
            after = PLAIN.replace("+6 to Intelligence\n", "+6 to Intelligence\n+17% to Chaos Resistance\n")
            spend(.7)
            self.assertEqual(len(copies), 2)
            self.assertTrue(w.job.stale or w.result is not before)
            self.assertFalse(w.grab().isNull() or w.job.frame.grab().isNull())
            if w.job.stale:
                self.assertTrue(w.result is before)             # what was shown stays meanwhile
                self.assertIn("Checking", w.now()[1])
            self.wait(lambda: not w.job.stale and w.result)
            self.assertTrue(w.job.work and w.job.work[-1].came)
            spend(1.2)
            self.assertEqual(len(copies), 2)                    # the news is there, nothing more is asked
            mouse[0] = (900, 900)
            down[0] = True
            spend(.05)
            down[0] = False
            spend(.4)
            self.assertEqual(len(copies), 2)                    # a click elsewhere is none of its business
            app.cfg["craft_follow"] = False
            self.addCleanup(app.cfg.update, craft_follow=True)
            mouse[0], down[0] = (430, 330), True
            spend(.05)
            down[0] = False
            spend(.4)
            self.assertEqual(len(copies), 2)                    # switched off

    def test_the_frame_stays_while_something_lies_over_the_item(self):
        self.copy(RING, held=True)
        app, w, screen = self.app, self.app.craft_window, self.overlay.screen
        left, top, cols, rows, c = self.overlay.spot.grids(1920, 1080)[0]
        app.frame_job(w.job, ((0, 0, 1920, 1080), (round(left), round(top), round(c), round(c)), app.glance(__import__("numpy").zeros((60, 60, 3), "uint8") + 9)))
        seen, f = [True], w.job.frame
        with mock.patch.object(app, "in_place", lambda job: seen[0]), mock.patch.object(screen, "cursor", lambda: (5, 5)), mock.patch.object(app, "place_empty", lambda job: False):
            app.bag = True
            self.addCleanup(setattr, app, "bag", False)
            app.watch_frames()
            self.assertTrue(f.isVisible())
            seen[0] = False                                     # the box of another item covers it
            app.watch_frames()
            self.assertTrue(f.isVisible() and f.faint)
            app.bag = False                                     # the bag is closed
            app.watch_frames()
            self.assertFalse(f.isVisible())
            app.bag, seen[0] = True, True
            app.watch_frames()
            self.assertTrue(f.isVisible())
            seen[0], w.job.seen = False, time.monotonic() - app.PATIENCE - 1        # it is really gone
            app.watch_frames()
            self.assertFalse(f.isVisible())

    def test_an_empty_place(self):
        import numpy as np
        spot = self.overlay.spot
        picture, at = bag((2560, 1440), [(4, 1, 2, 3, "blue")])
        cut = lambda x, y, w, h: picture[round(y):round(y + h), round(x):round(x + w)]
        x, y, w, h = at[0]
        self.assertFalse(spot.empty(cut(x, y, w, h)))
        self.assertTrue(spot.empty(cut(x + 3 * w / 2, y, w, h)))
        box = np.zeros((200, 130, 3), np.uint8) + 6                             # the game's box about an item, with words
        box[20:180:14, 8:120] = 190
        self.assertFalse(spot.empty(box))

    def test_the_budget_in_the_window(self):
        self.copy(RING, held=True)
        w = self.app.craft_window
        self.addCleanup(self.app.cfg.update, budget=0.0)
        w.field.setText("life t1, fire res t2, chaos res t3, mana t4")
        w._enter()
        self.wait(lambda: w.result and w.result.steps)
        whole = w.result.total / w.divine()
        w.field.setText(f"{whole * .3:.2f} div")
        w._enter()
        self.assertAlmostEqual(self.app.cfg["budget"], whole * .3, delta=.01)
        self.wait(lambda: w.result and w.result.looked)
        self.assertTrue(w.result.within)
        self.assertFalse(w.grab().isNull())
        self.assertIn("within:0", [z[1] for z in w.zones])
        cost, wishes, _ = w.result.within[0]
        w._do("within:0")
        self.assertEqual([(g.keys, g.tier) for g in w.goals], [(g.keys, g.tier) for g in wishes])
        w._do("spend:0")
        self.assertEqual(self.app.cfg["budget"], 0)

    def test_the_calculation_can_break_off(self):
        """It runs in a process of its own: when that ends, the overlay says so and goes on."""
        self.copy(RING, held=True)
        w = self.app.craft_window
        w.field.setText("life t1, fire res t2, chaos res t3, mana t4")
        w._enter()
        self.app.helper.process.kill()
        self.wait(lambda: w.result)
        self.assertIn("broke off", w.result.trouble)
        self.app.advise()
        self.wait(lambda: w.result and w.result.steps)
        process = self.app.helper.process
        w.close()
        self.assertIsNotNone(process.poll())                # closed: nothing goes on, and its memory is free

    def test_several_items_each_with_its_own(self):
        boots = """Item Class: Boots
Rarity: Magic
Laced Boots
--------
Item Level: 82
--------
{ Suffix Modifier "of the Kiln" (Tier: 5) }
+23(21-25)% to Fire Resistance
"""
        self.copy(RING, held=True)
        w = self.app.craft_window
        w._do("several")
        w.field.setText("life t1, fire res t2")
        w._enter()
        self.wait(lambda: w.job.whole)
        self.assertTrue(w.result.done)
        self.copy(boots, held=True)
        self.assertEqual([j.item.base for j in w.jobs], ["Sapphire Ring", "Laced Boots"])
        w.field.setText("ms t3, life t4")
        w._enter()
        self.copy(RING.replace("Doom Loop", "Woe Band"), held=True)      # another ring, before the boots are worked out
        self.assertEqual(len(w.jobs), 3)
        w.goals[:] = []
        w.field.setText("life t1, cold res t2")
        w._enter()
        self.wait(lambda: all(j.whole for j in w.jobs))
        self.assertEqual([len(j.goals) for j in w.jobs], [2, 2, 2])
        self.assertTrue(all(j.result.steps or j.result.done for j in w.jobs))
        self.copy(RING.replace("+6(5-8) to Intelligence", "+7(5-8) to Intelligence"), held=True)           # the first ring again: no new tab
        self.assertEqual((len(w.jobs), w.jobs.index(w.job)), (3, 0))
        w._do("all")
        self.assertFalse(w.grab().isNull())
        self.assertIn("job:1", [z[1] for z in w.zones])
        self.assertTrue(any(z[1].startswith("copy:") for z in w.zones))                        # one list of what all need
        w._do("job:1")
        self.assertEqual(w.item.base, "Laced Boots")
        w._do("shut:1")
        self.assertEqual([j.item.base for j in w.jobs], ["Sapphire Ring", "Sapphire Ring"])
        w._do("several")
        self.assertEqual(len(w.jobs), 1)
        self.assertFalse(self.app.cfg["craft_several"])

    def test_another_base_of_the_same_kind(self):
        """Armour comes in kinds that have other modifiers: what does not fit is dropped, also from what was left out."""
        self.app.open_adviser()
        self.app.craft_base("Tattered Robe")
        w = self.app.craft_window
        w.field.setText("intelligence, life, energy shield")
        w._enter()
        w._do("drop:0")
        self.assertEqual(len(w.spare), 1)
        self.app.craft_base("Rusted Cuirass")
        self.assertFalse(w.grab().isNull())
        self.assertEqual(w.spare, [])

    def test_a_cancelled_picture_does_not_block(self):
        w = self.app.open_adviser()
        self.app.take_picture()
        self.copy(RING, held=True)
        self.assertEqual(w.item.base, "Sapphire Ring")
        self.app.read_picture(self.overlay.QImage())
        self.assertTrue(w.say_bad)
        w.close()
        self.assertEqual(self.app.want_picture, 0.0)

    def test_a_quick_tap_is_enough(self):
        self.held = True
        self.app.look_at_keys()
        self.copy(RING)                                     # the keys are up again when the copy arrives
        self.assertTrue(self.app.craft_window and self.app.craft_window.isVisible())

    def test_a_typing_mistake_keeps_the_plan(self):
        self.copy(RING, held=True)
        w = self.app.craft_window
        w.field.setText("life t1")
        w._enter()
        self.wait(lambda: w.result)
        w.field.setText("blorp")
        w._enter()
        self.assertTrue(w.result and w.say_bad)
        w.field.setText("life; mana")
        w._do("add:p|# to maximum mana")
        self.assertEqual(w.field.text(), "life")

    def test_fits_on_every_screen(self):
        wishes, _ = itemtext.wish("life t1, mana t3, fire res t2, cold res t3, chaos res t3", pool("Sapphire Ring"), 81)
        item = itemtext.parse(RING, FACTS)
        plan = crafting.Adviser(FACTS).plan(item, wishes, PRICES.get, 1, early=lambda p: None)
        self.assertTrue(plan.ways and plan.cheaper)                                         # the fullest window there is
        self.addCleanup(setattr, self.overlay.look, "large", False)
        for h, large in ((600, False), (720, False), (900, False), (1080, False), (1440, False), (2160, False), (720, True), (1080, True), (1440, True)):
            self.overlay.look.large = large                     # larger letters, for a stream
            self.app.on_game((0, 0, h * 16 // 9, h))
            with mock.patch.object(self.app.helper, "ask"):
                self.copy(RING, held=True)
                w = self.app.craft_window
                w.job.item, w.job.goals = item, wishes
                w.show_plan(plan)
                for typed in ("", "li", ""):
                    w.field.setText(typed)
                    self.assertLessEqual(w.y() + w.height(), h, (h, typed))
                    self.assertGreaterEqual(w.y(), 0)
                self.assertFalse(w.grab().isNull())
                self.app.rest_adviser()

    def test_without_prices_and_with_new_ones(self):
        kept, self.app.book = self.app.book, None
        try:
            self.copy(RING, held=True)
            w = self.app.craft_window
            w.field.setText("life t1, fire res t2, chaos res t4")
            w._enter()
            self.wait(lambda: w.job.whole)
            self.assertTrue(any("usual prices" in n for n in w.result.notes))
            self.assertTrue(all(self.app.cost_of(n) for n, _ in w.result.needs))
        finally:
            self.app.book = kept
        with mock.patch.object(self.app.tracker, "set_book"):
            self.app.got_book(prices.Book("Test", kept.when + 600, kept.divine, kept.rates))
        self.wait(lambda: w.job.whole and not any("usual prices" in n for n in w.result.notes))


if __name__ == "__main__":
    unittest.main()
