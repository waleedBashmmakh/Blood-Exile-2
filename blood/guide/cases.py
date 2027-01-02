"""Asks the Python version what it answers, so that the tests in Blood can compare: cases/guide.json.

    python cases.py
"""
import contextlib
import hashlib
import io
import json
import random
import sys
import tempfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
import guide

G = guide.Guide()
dice = random.Random(3)


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


# A session as the game writes it: {t} stands for what is in front of every line.
T = '2027/01/02 09:38:31 2448323687 2caa061b '
SESSION = [
    f'{T}[DEBUG Client 1] Generating level 1 area "G1_1" with seed 77\r\n{T}[INFO Client 1] [SCENE] Set Source [The Riverbank]\r\n',
    f'{T}[DEBUG Client 1] Generating level 2 area "G1_town" with seed 1\n{T}[INFO Client 1] [SCENE] Set Source [(null)]\n{T}[INFO Client 1] [WINDOW] Lost focus\n',
    f'{T}[INFO Client 1] #Somebody: The Bodach has been slain.\n{T}[INFO Client 1] : 5 Items identified\n{T}[INFO Client 1] [WINDOW] Gained focus\n',
    f'{T}[INFO Client 1] : The Devourer has been slain.\n{T}[INFO Client 1] : Beira of the Rotten Pack has been slain.  \n',
    f'{T}[INFO Client 1] [SCENE] Set Source [ Atlas ]\n{T}[INFO Client 1] : Nobody has been sl',
    f'ain.\n{T}[INFO Client 1] [SCENE] Set Source [half] and more\n{T}[INFO Client 1] : has been slain.\n{T}[INFO Client 1] :  has been slain.\n',
    f'{T}[DEBUG Client 1] Generating level 3 area "G1_2"\n{T}[DEBUG Client 1] Generating level 3 area "G1_2" with seed 5\n\n\n',
    f'{T}[DEBUG Client 1] Generating level x area "G1_3" with seed 5\n{T}[DEBUG Client 1] Generating level 4 area "" with seed 5\n',
    f'{T}[INFO Client 1] [SCENE] Set Source []\n{T}[INFO Client 1] : Müllerin “Ö” has been slain.\n',
    "",
    f'{T}[DEBUG Client 1] Generating level 65 area "HideoutDivine" with seed 1\n{T}[INFO Client 1] [SCENE] Set Source [Apex of Divinity Hideout]\n{T}[INFO Client 1] [SCENE] Set Source [(unknown)]\n',
]


def told(p, changed):
    return {"changed": changed, "at": p.at, "code": p.code, "level": p.level, "seed": p.seed, "scene": p.scene, "focus": p.focus, "slain": sorted(p.slain), "seen": list(p.seen)}


def reading(folder, tail):
    """Every step of the log: what is added to it (or stands in a new one), and what Python makes of it."""
    log, out = Path(folder, "log.txt"), []
    log.write_bytes(b"")
    p = guide.Place(log, tail)
    for text in SESSION:
        with open(log, "ab") as f:
            f.write(text.encode())
        out.append({"anew": False, "text": text, **told(p, p.read()), "says": sha(say(lambda: guide.report(G, p)))})
    text = f'{T}[DEBUG Client 2] Generating level 1 area "G1_1" with seed 7\n'
    log.write_bytes(text.encode())
    out.append({"anew": True, "text": text, **told(p, p.read()), "says": sha(say(lambda: guide.report(G, p)))})
    return {"tail": tail, "steps": out}


def say(what):
    got = io.StringIO()
    with contextlib.redirect_stdout(got):
        what()
    return got.getvalue()


def asked(log, *args):
    with mock.patch.object(guide, "log_path", lambda: log):
        code = []
        text = say(lambda: code.append(guide.main(list(args))))
    return {"args": list(args), "log": log.name if log else "", "code": code[0], "lines": text.count("\n"), "sha": sha(text)}


WORDS = ["head of the king", "bodach", "ritual", "bodach caer", "bodach zzz", "   ", "clearfell encampment", "Clearfell  Encampment", "forest", "tower", "node", "no fixed map", "act 1", "hideout", "the", "a", "e",
         "passive", "ÉTÉ", "crux", "effigy", "breach", "map", "unique map", "endgame", "area level 65", "citadel", "RitualPinnacleKey", "ritenameless", "desert", "swamp", "·", "’", "kill the", "boss", "[", "trial", "act 2 town", "abyss",
         "iron", "1", "65", "tangled torso", "call of the shadows", "RiteOfTheNamelessFragment"]


def main():
    areas = list(G.areas)
    some = dice.sample(areas, 120) + ["G1_1", "G1_town", "G1_12", "G2_town", "HideoutDivine", "nowhere", ""]
    with tempfile.TemporaryDirectory() as d:
        log = Path(d, "now.txt")
        here = f'{T}[DEBUG Client 1] Generating level 1 area "G1_1" with seed 77\n{T}[DEBUG Client 1] Generating level 2 area "G1_2" with seed 7\n{T}[INFO Client 1] : Beira of the Rotten Pack has been slain.\n'
        log.write_text(here, encoding="utf-8", newline="\n")
        empty = Path(d, "empty.txt")
        empty.write_text("nothing\n")
        answers = [asked(log), asked(None), asked(empty), asked(None, "atlas"), asked(log, "atlas", "ritual"), asked(None, "maps")]
        answers += [asked(None, "atlas", w) for w in WORDS] + [asked(None, "maps", *w.split()) for w in WORDS]
        answers += [asked(log, "find", *w.split(" ")) for w in WORDS] + [asked(None, "find", *w.split(" ")) for w in WORDS]
        answers += [asked(None, a, b) for a, b in zip(some, dice.sample(some, len(some)))] + [asked(None, "G1_1", b) for b in areas if b.startswith("G")][:80]
        # every area at once: one letter more or less anywhere changes the sum
        every = []
        for code in areas:
            p = guide.Place(None)
            p.code = code
            every.append(say(lambda: guide.report(G, p)))
        ahead = []
        for code in areas:
            p = guide.Place(None)
            p.code, p.seen = code, [code, *dice.sample(areas, 3)]
            ahead.append({"code": code, "seen": p.seen, "sha": sha(say(lambda: guide.report(G, p, 12)))} if len(G.steps(code)) > 1 else None)
        states = [json.dumps([q["name"], q["act"], s["order"], s["text"], s["msg"], s["pin"], s["areas"], s["need"], s["not"], s["item"]], ensure_ascii=False, separators=(",", ":")) for q in G.quests.values() for s in q["states"]]
        got = {"log": here, "patch": G.all["patch"], "areas": len(areas), "answers": answers, "every": [sha(x)[:8] for x in every], "ahead": [x for x in ahead if x][:90], "states": {"count": len(states), "sha": sha("\n".join(states))},
               "readings": [reading(d, 4_000_000), reading(d, 300)]}
    (HERE / "cases").mkdir(exist_ok=True)
    text = json.dumps(got, ensure_ascii=False, separators=(",", ":"))
    (HERE / "cases" / "guide.json").write_text(text, encoding="utf-8", newline="\n")
    print("guide.json", len(text.encode()), "bytes,", len(answers), "answers")


if __name__ == "__main__":
    main()
