"""What an item costs: what people ask for it on the official trade site, and how the price of an exchange item moved.

No login and no account: the public search of pathofexile.com, asked only when the player wants a price, and never
faster than the site itself allows (it says so with every answer). Nothing is bought or written to anybody.
"""
import json
import re
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import requests

import itemtext
import prices
from itemtext import key, numbers

SITE = "https://www.pathofexile.com/api/trade2/"
CATEGORY = {     # what the trade site calls the class
    "Helmets": "armour.helmet", "Body Armours": "armour.chest", "Gloves": "armour.gloves", "Boots": "armour.boots", "Quivers": "armour.quiver",
    "Tower Shields": "armour.towershield", "Targes": "armour.targe", "Crest Shields": "armour.crestshield", "Bucklers": "armour.buckler", "Foci": "armour.focus",
    "Amulets": "accessory.amulet", "Rings": "accessory.ring", "Belts": "accessory.belt", "Jewels": "jewel", "Life Flasks": "flask.life", "Mana Flasks": "flask.mana",
    "Charms": "flask.charm", "Waystones": "map.waystone", "Tablet": "map.tablet", "One Hand Swords": "weapon.onesword",
    "Two Hand Swords": "weapon.twosword", "One Hand Axes": "weapon.oneaxe", "Two Hand Axes": "weapon.twoaxe", "One Hand Maces": "weapon.onemace",
    "Two Hand Maces": "weapon.twomace", "Spears": "weapon.spear", "Daggers": "weapon.dagger", "Claws": "weapon.claw", "Flails": "weapon.flail",
    "Quarterstaves": "weapon.warstaff", "Staves": "weapon.staff", "Wands": "weapon.wand", "Sceptres": "weapon.sceptre", "Bows": "weapon.bow",
    "Crossbows": "weapon.crossbow", "Traps": "weapon.trap", "Talismans": "weapon.talisman"}
MONEY = {"exalted": "Exalted Orb", "divine": "Divine Orb", "chaos": "Chaos Orb", "regal": "Regal Orb", "annul": "Orb of Annulment", "alch": "Orb of Alchemy", "vaal": "Vaal Orb",
         "aug": "Orb of Augmentation", "transmute": "Orb of Transmutation", "mirror": "Mirror of Kalandra", "chance": "Orb of Chance"}
WHOLE = ("#% increased attack speed", "# to accuracy rating")       # on armour these count for the whole character, not for the piece
CLOSE = (.9, .8, 1.0, 0)        # how near an offer has to come to the numbers of the item; 0: any number


class Pause(Exception):
    """The site asks to wait. seconds: how long."""

    def __init__(self, seconds):
        super().__init__(f"The trade site wants a pause: again in {max(1, round(seconds))} s.")
        self.seconds = seconds


@dataclass(eq=False)
class Filter:
    """One thing an offer has to have."""
    label: str
    ids: tuple                  # of the trade site; for a value of the item itself, its name there
    value: float = None
    on: bool = True
    own: bool = False           # a value of the item itself, such as its damage per second


@dataclass(eq=False)
class Offer:
    amount: float
    money: str                  # Exalted Orb …
    when: float                 # seconds since 1970
    level: int
    lines: list
    exalted: float = None       # the price in Exalted Orbs
    corrupted: bool = False
    seller: str = ""
    message: str = ""           # what the site proposes to write to the seller


@dataclass(eq=False)
class Check:
    """One look at the price of something."""
    kind: str                   # exchange, unique, gear
    name: str
    base: str = ""
    item: object = None
    filters: list = field(default_factory=list)
    close: float = CLOSE[0]
    offers: list = field(default_factory=list)
    total: int = -1             # how many there are on the trade site, -1: not asked
    ids: list = field(default_factory=list)
    question: str = ""          # the site's name for the search
    unit: str = ""              # of the history: divine or exalted
    history: list = field(default_factory=list)     # [(day, price in that unit, traded in Divine Orbs)]
    busy: bool = False
    note: str = ""
    text: str = ""              # the copied text, to look again later

    @property
    def key(self):
        return self.name if self.kind != "gear" else f"{self.name}|{self.base}|{self.item.level if self.item else 0}|" + "|".join(sorted(f.label for f in self.filters if f.on))[:200]

    def worth(self):
        """What it is likely to go for, in Exalted Orbs: the middle of the cheapest few, without the very first bait."""
        p = sorted(o.exalted for o in self.offers if o.exalted is not None)
        return p[min(len(p) - 1, 2)] if p else None


# ---------- the trade site ----------
class Site:
    def __init__(self):
        self.lock, self.free, self.said = threading.Lock(), defaultdict(float), requests.Session()
        self.said.headers.update(prices.HEADERS)

    def _ask(self, what, method, path, **more):
        """what: search or fetch; each has limits of its own."""
        with self.lock:
            wait = self.free[what] - time.monotonic()
            if wait > 4:
                raise Pause(wait)
            if wait > 0:
                time.sleep(wait)
            r = self.said.request(method, SITE + path, timeout=15, allow_redirects=False, **more)
            self._limits(what, r)
            if r.status_code == 429:
                raise Pause(self.free[what] - time.monotonic())
            if r.status_code == 400:
                try:
                    raise ValueError(r.json()["error"]["message"])
                except (ValueError, KeyError, TypeError) as e:
                    raise ValueError(f"The trade site did not accept that: {e}") from None
            r.raise_for_status()
            return r.json()

    def _limits(self, what, r):
        """The site says how often it may be asked, and how often it was: slow down before it has to say no."""
        now, wait = time.monotonic(), 0.0
        for rule in (r.headers.get("X-Rate-Limit-Rules") or "").split(","):
            rule = rule.strip()
            limits, states = (r.headers.get(f"X-Rate-Limit-{rule}{x}") or "" for x in ("", "-State"))
            for limit, state in zip(limits.split(","), states.split(",")):
                try:
                    (most, period, _), (used, _, shut) = (tuple(int(n) for n in x.split(":")) for x in (limit, state))
                except ValueError:
                    continue
                if shut:
                    wait = max(wait, shut)
                elif used >= most - 1:
                    wait = max(wait, period if period <= 60 else period / 4)
        if r.status_code == 429:
            wait = max(wait, float(r.headers.get("Retry-After") or 60))
        self.free[what] = now + wait

    def search(self, league, ask):
        d = self._ask("search", "POST", f"search/poe2/{quote(league)}", json=ask)
        return d["id"], d.get("result") or [], d.get("total", 0)

    def offers(self, question, ids):
        d = self._ask("fetch", "GET", "fetch/" + ",".join(ids), params={"query": question, "realm": "poe2"})
        return [o for o in map(offer, d.get("result") or []) if o]


def offer(d):
    """One listing of the site, or None if it has no price."""
    if not d or not (d.get("listing") or {}).get("price"):
        return None
    listing, item = d["listing"], d.get("item") or {}
    price = listing["price"]
    lines = [plain(m["description"] if isinstance(m, dict) else m) for k in ("enchantMods", "implicitMods", "fracturedMods", "explicitMods", "desecratedMods", "craftedMods") for m in item.get(k) or []]
    try:
        when = datetime.strptime(listing["indexed"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except (KeyError, ValueError):
        when = 0.0
    return Offer(float(price["amount"]), MONEY.get(price["currency"], price["currency"]), when, item.get("ilvl") or 0, lines, corrupted=bool(item.get("corrupted")),
                 seller=str((listing.get("account") or {}).get("name") or ""), message=str(listing.get("whisper") or ""))


def plain(text):
    return re.sub(r"\[(?:[^\]|]*\|)?([^\]]*)\]", r"\1", text)


# ---------- what to ask ----------
def same(text):
    """A sentence of the trade site as itemtext.key would write it."""
    return re.sub(r"\s+", " ", re.sub(r"\d+(?:\.\d+)?", "#", text.replace("+#", "#"))).strip().lower()


class Asker:
    """Turns an item into a question."""

    def __init__(self, facts):
        self.ids = {g: defaultdict(list) for g in facts["trade"]}
        self.exchange = facts["trade"]["static"]
        for g, of in facts["trade"].items():
            for text, i in of.items():
                self.ids[g][same(text)].append(i)
        self.facts = facts

    def check(self, item, text, known):
        """known: name -> whether it is traded on the exchange. Returns a Check, or None when there is nothing to ask."""
        for name in (item.name, item.base):
            if known(name):
                return Check("exchange", name, item=item, text=text)
        if item.rarity == "Unique" and not item.unidentified:
            return Check("unique", item.name, item.base, item, self._rolls(item), text=text)
        if not item.base:
            return None
        name = item.base if item.rarity in ("Normal", "") else item.name
        return Check("gear", name, item.base, item, self._filters(item, text), text=text)

    def _find(self, group, line, local):
        k = key(line)
        return tuple(self.ids[group].get(f"{k} (local)", ()) if local else ()) or tuple(self.ids[group].get(k, ()))

    def _rolls(self, item):
        """A unique is itself; its numbers can be switched on."""
        out = []
        for a in item.affixes or [itemtext.Affix(l, "") for l in item.others]:
            for line in a.text.split("\n"):
                ids = self._find("explicit", line, False)
                v = numbers(line)
                if ids and v:
                    out.append(Filter(line, tuple(f"explicit.{i}" for i in ids), sum(map(abs, v)) / len(v), False))
        return out[:8]

    def _filters(self, item, text):
        armour = CATEGORY.get(item.cls, "").startswith("armour.")
        local = armour or CATEGORY.get(item.cls, "").startswith("weapon.")
        out, taken = [], set()
        sums = self._sums(item)
        for name, pseudo, label in (("life", "# total maximum life", "Life in all"), ("elemental", "#% total elemental resistance", "Elemental resistance in all"), ("chaos", "#% total to chaos resistance", "Chaos resistance in all")):
            ids = self.ids["pseudo"].get(pseudo)
            if sums.get(name) and ids and item.cls != "Jewels":
                out.append(Filter(f"{label}: {sums[name]:g}" + ("" if name == "life" else "%"), tuple(f"pseudo.{i}" for i in ids), sums[name]))
                taken.add(name)
        out += self._own(item, text)
        rows = item.affixes or ([itemtext.Affix(l, "") for l in item.others] if item.base not in self.facts["affixes"]["bases"] else [])
        good = sorted(rows, key=lambda a: a.mod.tier if a.mod and a.mod.tier else 50)
        for a in good:
            for line in a.text.split("\n"):
                k = key(line)
                if "life" in taken and k == "# to maximum life" or re.fullmatch(r"#% to .+ resistances?", k) and ("chaos" in taken if "chaos" in k else "elemental" in taken):
                    continue
                ids, v = self._find("explicit", line, local and not (armour and k in WHOLE)), numbers(line)
                if ids:
                    # the best few count; the others are there to be switched on
                    strong = bool(a.mod) and a.mod.tier and a.mod.tier <= 4 and sum(f.on for f in out) < 4
                    out.append(Filter(line, tuple(f"explicit.{i}" for i in ids), sum(map(abs, v)) / len(v) if v else None, bool(strong)))
        if out and not any(f.on for f in out):
            out[0].on = True
        return out[:12]

    @staticmethod
    def _sums(item):
        """Life and resistances over all lines, with the implicit."""
        out = defaultdict(float)
        for line in [l for a in item.affixes for l in a.text.split("\n")] + item.others:
            k, v = key(line), numbers(line)
            if v and k == "# to maximum life":
                out["life"] += v[0]
            m = re.fullmatch(r"#% to (.+) resistances?", k)
            if v and m:
                for kind in ("fire", "cold", "lightning"):
                    if kind in m[1] or "all elemental" in m[1]:
                        out["elemental"] += v[0]
                if "chaos" in m[1]:
                    out["chaos"] += v[0]
        return out

    @staticmethod
    def _own(item, text):
        """Damage per second of a weapon, defences of armour."""
        out = []

        def value(name):
            m = re.search(rf"^{name}: ([^\n]*)", text, re.M)
            return m[1] if m else ""
        speed = re.search(r"[\d.]+", value("Attacks per Second"))
        if speed:
            def middle(s):
                return sum((float(a) + float(b)) / 2 for a, b in re.findall(r"(\d+)-(\d+)", s))
            phys = middle(value("Physical Damage")) * float(speed[0])
            other = sum(middle(value(f"{e} Damage")) for e in ("Elemental", "Fire", "Cold", "Lightning")) * float(speed[0])
            for n, v, label in (("pdps", phys, "Physical damage per second"), ("edps", other, "Elemental damage per second")):
                if v >= 10:
                    out.append(Filter(f"{label}: {v:.0f}", (n,), v, v >= .4 * (phys + other), True))
        for n, name in (("ar", "Armour"), ("ev", "Evasion Rating"), ("es", "Energy Shield")):
            m = re.search(r"\d+", value(name))
            if m and int(m[0]) >= 20:
                out.append(Filter(f"{name}: {m[0]}", (n,), float(m[0]), False, True))
        return out


def ask(check):
    """The question to the site for a check."""
    it, query = check.item, {"status": {"option": "available"}, "filters": {}}
    if check.kind == "unique":
        query["name"], query["type"] = check.name, check.base
    elif it.cls in CATEGORY:
        kind = {"category": {"option": CATEGORY[it.cls]}}
        if it.rarity in ("Normal", ""):
            query["type"], kind["ilvl"], kind["rarity"] = it.base, {"min": it.level}, {"option": "normal"}
        else:
            kind["rarity"] = {"option": "nonunique"}
        query["filters"]["type_filters"] = {"filters": kind}
    else:
        query["type"] = it.base
        level = re.search(r"^Level: (\d+)", check.text, re.M)
        if "Gem" in it.cls and level:
            query["filters"]["misc_filters"] = {"filters": {"gem_level": {"min": int(level[1])}}}
    tier = re.search(r"\(Tier (\d+)\)", it.base) if it and it.cls == "Waystones" else None
    if tier:
        query["filters"]["map_filters"] = {"filters": {"map_tier": {"min": int(tier[1]), "max": int(tier[1])}}}
    if it and it.locked == "Corrupted" or check.kind == "gear":
        query["filters"].setdefault("misc_filters", {"filters": {}})["filters"]["corrupted"] = {"option": "true" if it.locked == "Corrupted" else "false"}

    def least(f):
        return {"value": {"min": round(f.value * check.close, 1)}} if f.value and check.close else {}
    plain_, any_ = [], []
    for f in check.filters:
        if f.own:
            if f.on:
                query["filters"].setdefault("equipment_filters", {"filters": {}})["filters"][f.ids[0]] = least(f).get("value", {"min": 1})
        elif len(f.ids) == 1:
            plain_.append({"id": f.ids[0], "disabled": not f.on, **least(f)})
        elif f.on:                      # the site knows the same sentence under several numbers
            any_.append({"type": "count", "value": {"min": 1}, "filters": [{"id": i, **least(f)} for i in f.ids]})
    query["stats"] = [{"type": "and", "filters": plain_}] + any_
    return {"query": query, "sort": {"price": "asc"}}


def page(league, check, ids):
    """The same question on the site itself, for the browser. ids: name -> the site's name of an exchange item."""
    at = "https://www.pathofexile.com/trade2/"
    if check.kind == "exchange" and check.name in ids:
        want = {"exchange": {"status": {"option": "online"}, "have": ["exalted" if check.name != "Exalted Orb" else "divine"], "want": [ids[check.name]]}}
        return f"{at}exchange/poe2/{quote(league)}?q={quote(json.dumps(want, separators=(',', ':')))}"
    if check.question:
        return f"{at}search/poe2/{quote(league)}/{check.question}"
    search = ask(check) if check.item else {"query": {"status": {"option": "available"}, "term": check.name}}
    return f"{at}search/poe2/{quote(league)}?q={quote(json.dumps(search, separators=(',', ':')))}"


def look(site, check, league, rates, divine):
    """Asks the site for the cheapest offers. rates: how many of a unit make one Divine Orb; divine: name -> price in Divine Orbs."""
    if not check.question or not check.ids:
        check.question, check.ids, check.total = site.search(league, ask(check))
        check.offers = []
    more = check.ids[len(check.offers):len(check.offers) + 10]
    if more:
        got = site.offers(check.question, more)
        for o in got:
            d = 1.0 if o.money == "Divine Orb" else divine.get(o.money)
            o.exalted = o.amount if o.money == "Exalted Orb" else None if d is None else o.amount * d * rates["exalted"]
        check.offers += got
        if len(got) < len(more):        # sold in the meantime: they would be asked for again
            check.ids = check.ids[:len(check.offers) - len(got)] + [None] * len(got) + check.ids[len(check.offers) - len(got) + len(more):]
    return check


# ---------- the player's own list ----------
class Shelf:
    """What the player looked at: starred things stay, the others make room for newer ones."""
    RECENT = 30

    def __init__(self, path):
        self.path = Path(path)
        try:
            self.rows = [r for r in json.loads(self.path.read_text(encoding="utf-8")) if isinstance(r, dict) and r.get("key")]
        except (OSError, ValueError):
            self.rows = []

    def save(self):
        self.path.write_text(json.dumps(self.rows, ensure_ascii=False), encoding="utf-8")

    def find(self, key):
        return next((r for r in self.rows if r["key"] == key), None)

    def note(self, check, exalted=None):
        """Remembers a look, and the price that was found."""
        row = self.find(check.key)
        if not row:
            row = {"key": check.key, "kind": check.kind, "name": check.name, "base": check.base, "text": check.text, "star": False, "log": []}
        else:
            self.rows.remove(row)
        self.rows.insert(0, row)
        row["seen"] = time.time()
        if exalted is not None:
            if row["log"] and time.time() - row["log"][-1][0] < 3600:
                row["log"].pop()                # looked at twice within the hour: one price is enough
            row["log"] = (row["log"] + [[time.time(), round(exalted, 3)]])[-60:]
        plain_ = [r for r in self.rows if not r["star"]]
        for r in plain_[self.RECENT:]:
            self.rows.remove(r)
        self.save()
        return row

    def star(self, key):
        row = self.find(key)
        if row:
            row["star"] = not row["star"]
            self.save()

    def shown(self):
        return sorted(self.rows, key=lambda r: (not r["star"], -r.get("seen", 0)))


def change(log):
    """How a price noted by looking moved since the first look of the last 7 days, in percent, or None."""
    new = [r for r in log if r[0] > time.time() - 7 * 86400]
    return (new[-1][1] / new[0][1] - 1) * 100 if len(new) > 1 and new[0][1] else None
