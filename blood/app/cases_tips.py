"""What the crafting adviser says at the bottom for everything the mouse can be on, by the Python version, for
bench_clicks_tests.blood:  PYTHONUTF8=1 QT_QPA_PLATFORM=offscreen python blood/app/cases_tips.py, from the folder of the
program. With a folder as its first word it draws the windows there instead, to lay them beside those of sample.blood.
"""
import json
import os
import sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", ".."), os.path.join(HERE, "..", "..", "tests")]
import test_craft as T
import crafting, craft_view, board, itemtext, prices
from PySide6.QtWidgets import QApplication
qt = QApplication([])
P = json.load(open(os.path.join(HERE, "..", "fixtures", "craft_prices.json"), encoding="utf-8"))
RING = T.RING
MISSED = '{ Prefix Modifier "Beryl" (Tier: 12) — Mana }\n+12(10-14) to maximum Mana\n'
HIT = '{ Suffix Modifier "of the Yeti" (Tier: 4) — Elemental, Cold, Resistance }\n+28(26-30)% to Cold Resistance\n'
book = prices.Book("Test", 1.0, {n: v / 380 for n, v in P.items()}, {"divine": 1.0, "exalted": 380.0, "chaos": 15.0})


def unit(ex):
    r = book.rates
    small = ex < .95 * r["exalted"]
    v, u = prices.readable(ex / r["exalted"], "exalted" if small else "divine", r)
    return f"{prices.show(v)} " + {"divine": "div", "exalted": "ex", "chaos": "c"}[u]
icons = board.Icons()
worth = lambda n: P.get(n)
ad = crafting.Adviser(T.FACTS)


def think(w, wishes=""):
    if wishes:
        w.field.setText(wishes); w._enter()
    plan = ad.plan(w.item, w.goals, worth, 1, 5, budget=w.budget * 380)
    w.show_plan(plan); w.job.whole = True


def take(w, item, same=False):
    if same and w.job.item:
        w.job.note(item, w.wished(), lambda n: P.get(n, 0))
        w.show_item(item, w.goals, keep=True); w.busy = True
    else:
        w.show_item(item, [])


def make(what, s, high):
    w = craft_view.CraftWindow(T.FACTS, ad)
    w.icons = icons
    w.price, w.total, w.worth = (lambda n, times=1: None if n not in P else unit(P[n] * times)), unit, lambda n: P.get(n, 0) / 380
    w.style(s, (0, 0, 2560, high))
    if what == "typed": w.field.setText("sapphire r")
    if what in ("empty", "typed"): return w
    if what in ("several", "all"):
        w.several = True
        for base, text in (("Laced Boots", "ms t3, life t4, 2 res t4"), ("Wooden Club", "% phys t4, flat phys t3"), ("Sapphire Ring", "life t3, fire res t3, cold res t3")):
            if w.item: w.add_job()
            w.show_item(T.white(base), []); think(w, text)
        w.add_job(); w.show_item(T.white("Heavy Belt"), [])
        if what == "all": w.all = True
        else: w.job = w.jobs[1]
        w.fit(); return w
    staff = what in ("staff", "staffmore", "tight", "least", "looking")
    text = RING + HIT if what in ("done", "stale") else RING + MISSED if what == "missed" else RING
    take(w, T.white("Wrapped Quarterstaff") if staff else itemtext.parse(RING, T.FACTS))
    if what == "plain": return w
    if what == "offers": w.field.setText("life t2, res"); return w
    w.budget = {"budget": 25.0, "fits": 100.0, "poor": 5.0, "odd": 2.5, "tight": 25.0, "looking": 25.0, "least": .5}.get(what, 0.0)
    easy = what in ("done", "hit", "missed", "stale")
    think(w, "% phys t2, flat phys t3, crit chance t3, attack speed t3" if staff else "life t2, fire res t3, cold res t5" if easy else "life t1, fire res t2, chaos res t4")
    if text != RING:
        take(w, itemtext.parse(text, T.FACTS), True)
        if what == "stale": return w
        think(w)
    w.more = what in ("more", "staffmore")
    if what in ("near", "half", "failed"):
        kept = w.goals[:2]
        odds = crafting.Odds(.01, what, 50, 900, .3, .5, ["Chaos Res"], (.4, .3, ["Chaos Res"], kept) if what != "failed" else (), w.result.odds.risks if what != "failed" else ())
        w.show_plan(crafting.replace(w.result, odds=odds))
    if what == "waits": w.busy = True
    if what == "looking": w.show_plan(crafting.replace(w.result, within=[], looked=False))
    w.fit(); return w


if len(sys.argv) > 1:
    for n in sys.argv[2:] or "empty typed plain offers goal more budget near half failed waits missed done stale staff staffmore tight least looking several all".split():
        w = make(n, 1.0, 1600)
        w.show()
        w.grab().save(os.path.join(sys.argv[1], f"{n}.png"))
else:
    tips = {}
    for n in ("more", "missed", "near", "tight", "several", "all", "done"):
        w = make(n, 1.0, 1600)
        w.show()
        w.grab()
        tips[n] = sorted({z[2] for z in w.zones if z[2]})
    with open(os.path.join(HERE, "cases", "tips.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(tips, f, ensure_ascii=False, indent=0)
