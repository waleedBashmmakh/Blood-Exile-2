# The overlay in Blood: how we work here

We are rewriting the Python overlay in the folder above (`..`) in the language Blood (https://blood-lang.org), 0.0.28,
on Windows 11 x86-64. The Python version keeps running for the player until this one can do all it does.
**The Python source is the specification.** Its behaviour, numbers and texts stay the same unless your task says otherwise.

## Set up

- In Git Bash: `cd blood && source env.sh`, then `blood check`, `blood test items`, `blood build app.main -o x.exe`.
- Learn the language before you write: `blood guide list`, `blood guide language|std|ownership|effects|ffi|traps|testing`,
  `blood map --sig 'std.*<word>*'`, `blood pkg search <word>`. The language is weeks old: what you remember of it is
  probably wrong, look it up. The sources of `std` and all packages, with examples (`docs/`, `pkg/`,
  `std/`, `skills/blood/`), are in Blood's own repository; read a copy of it in a temp folder.
- Read `TIPS.md` first. When something cost you more than ten minutes, add one line there for the others
  (append with `>>`, never rewrite the file).

## Parts

Each part is a package in its own folder, and each has one owner. **Change only files in your own folder** (and lines
added to `TIPS.md`). `workspace.blood` and the other folders are not yours; if you need something there, write it in
your final report. You may edit your own `package.blood` (deps, ffi, caps).

| Folder | From the Python files | What it is |
|---|---|---|
| `items` | `itemtext.py` | Copied item text, modifier pools, wishes |
| `craft` | `crafting.py` | The crafting adviser's odds, costs and words |
| `trade` | `market.py`, `prices.py`, `uniques.py`, `update.py` | Offers, exchange prices, the player's list |
| `book` | `sheet.py`, `history.py`, `tracker.py` | Cheat sheet data and search, the game log, the stash tracker |
| `guide` | `guide.py` | Direction from the game's files: areas, objectives, ways, the Atlas and the Ritual chain; `guide/say` is its command line |
| `eyes` | `reader.py`, `spot.py`, `crystals.py`, `mapreader.py`, the logic of `watcher.py` | Reading pictures of the game |
| `win` | `screen.py`, the Windows parts of `overlay.py`, `mapreader.py`, `craft` picture reading | Capture, shortcuts, clipboard, tray, OCR, log-on-top questions to Windows |
| `app` | `overlay.py`, `board.py`, `price_view.py`, `craft_view.py`, `sheet_view.py`, `tracker_view.py` | The windows and what ties it together |

**Keep the names.** A public function, struct or field has the same name and meaning as in the Python file
(`market.Check.worth` is `trade.Check.worth`), in the package's namespace. Others write against your part from the
Python source alone. Where Blood needs another shape (a result, an owned value), say so in a `///` line.
Publish the types and signatures first, with the bodies after, because other parts wait for them.

## Quality

- Exactly the same answers as Python. Prove it: a small Python script in your folder (`cases.py`) runs the reference on many
  real inputs and writes the answers to `<part>/cases/*.json` (under 300 KB together); tests in Blood read them and compare.
  Take inputs from `../tests/`. Port the behaviour the Python tests check for your part as well.
- Data files stay in `../data` (one copy). Code gets the folder as an argument; no absolute paths in code.
- Fast: nothing that runs while the player plays may cost noticeable time or memory. Measure what matters and report it.
- Prefer Blood over C. A C file is all right only where Blood's FFI cannot do it, and then as small as possible.
- Short plain comments that say why, in the style of the Python files. No placeholders, no fake results, no skipped tests.
  If something cannot be done, say so in the report instead of papering over it.

## The player's PC

The player is playing on this PC while we work.

- Never start, stop or change the running Python overlay or the game. Never write to `%LOCALAPPDATA%\poe2-stash-overlay`
  (copy a file from there to a temp folder if you need real data; do not print personal content).
- No windows, sounds, key presses, mouse moves or clipboard changes on the live desktop. Test those with fakes, off
  screen or without showing. If something can only be tried live, write a small program for it, do not run it, and say so.
- Web requests only to read: a handful to the trade site or poe.ninja, never in a loop. No personal data in requests, a
  generic User-Agent, no logins, no uploads.
- Keep single commands under about a minute and at low priority; do not use more than four cores for long.
- No git commands that change anything: no add, commit, push, stash, checkout. No installs. Temp files go to your temp
  folder, not into the project. Built programs do not belong in the project folder either.

## Your report

At the end, in at most 40 lines: what works and how it was proven (tests passed, cases compared), the public signatures
others need, what is missing or different from Python, speed and memory where it matters, and compiler or library
problems you hit.
