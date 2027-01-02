# How the overlay is made, and how to work on it

Blood Exile 2 is written in the language Blood (https://blood-lang.org), version 0.0.28, for Windows 10 and 11, x86-64.
`../README.md` says what it does, how to build it and how to make a release. This file is for whoever changes it.

## Set up

- `powershell -ExecutionPolicy Bypass -File tools/get_blood.ps1` in the folder above fetches the language and clang, once.
- In Git Bash: `cd blood && source env.sh`, then `blood check`, `blood test items`, `blood test -k "a few words"`,
  `blood build app.main -o x.exe` (the program itself; give it `--check ../data` to see that it can read its data).
- Learn the language before you write: `blood guide list`, `blood guide language|std|ownership|effects|ffi|traps|testing`,
  `blood map --sig 'std.*<word>*'`, `blood pkg search <word>`. It is young: what you remember of it is probably wrong,
  look it up. The sources of `std` and of all packages, with examples (`docs/`, `pkg/`, `std/`, `skills/blood/`), are in
  Blood's own repository; read a copy of it in a temp folder.
- Read `TIPS.md` first. When something cost you more than ten minutes, add one line there.

## Parts

Each part is a package in its own folder. `app` puts them together; none of the others knows `app`.

| Folder | What it is |
|---|---|
| `items` | Copied item text, modifier pools, wishes in plain words |
| `craft` | The crafting adviser's odds, costs and words |
| `trade` | Exchange prices, offers, uniques, the player's list; `update` and `settle` bring a newer version |
| `book` | The cheat sheet's pages, rows and search, the game's log, the stash history |
| `guide` | Direction from the game's files: areas, objectives, ways, the Atlas and the Ritual chain |
| `eyes` | What is in a picture of the game: stash, map, crystals, item, panels. Pictures in, facts out, no Windows |
| `win` | Everything asked of Windows: screen picture, game window, shortcuts, clipboard, tray, text reader |
| `temple` | The temple planner, a web page in an unseen WebView2, and its proposal drawn |
| `app` | The windows and the program |
| `pictures` | A tool, not part of the program: makes the small pictures in `../data` |
| `fixtures` | No package: what the tests of several parts read |

In `app`, `main` is the loop where everything meets, `msg` all that can happen, `watch` the thread that looks at the
screen, `work` the two threads that ask the internet and work out crafts, `start` the start and its messages. A window is
two files: what it knows and what a click does (`cost`), and how it looks (`cost_view`). `look` has the colours, letters and
buttons they share. The crafting adviser is `bench`, the frame on its item in the game `frame`, and the look at it after a
click `follow`. `side` lets a package of its own add windows; the program does not need one.

Small programs to look at something without the game, each explained at its top: `app.gallery`, `app.sample`,
`app.hud_sample`, `app.sheet_sample` and `app.trial` draw windows into a picture (`--headless-render`), `guide.say` is the
guide for the command line, `craft.simulator` rolls items to check the adviser's promises, `eyes.times` measures the looks,
`temple.trial` runs the planner on pictures, `trade.live` asks the two sites once, and `win.trial` tries on the desktop what
no test may touch.

## What has to stay true

- **No click is a bad click.** A click never hides, closes, moves or empties a window, unless it is on the button for that,
  and no key reaches the game by accident. Every window has click tests (`app/clicks_tests.blood` and others): a new button
  gets one.
- Windows do not go away by themselves. Nothing appears that the player did not ask for.
- Black, white and blood red. Signs rather than words.
- It never reads the game's memory and never opens its process. It presses the game's own key for copying an item in the
  two cases that the README names, and nothing else. No questions to the internet but those named there. If one of these
  changes, the README's part "Safety" changes with it.
- Data files are in `../data`, one copy. Code gets the folder as an argument: no absolute paths, no passwords or keys.
- Nothing that runs while the player plays may cost noticeable time or memory. Measure what matters.
- Blood before C. What Windows offers is called directly (`win/os.blood`).
- The program needs nothing but Windows: `tools/build.ps1` refuses one that wants the Visual C++ package.
- Short plain comments that say why. No placeholders, no faked results, no test that is skipped without saying so.

## Tests

`blood test` runs all, `blood test eyes win` two parts. They show no window, press no key and ask no site.

**Stored answers.** `<part>/cases/*.json` hold questions and the right answers: items and how they are read, crafts and the
way proposed, pages, looks at made-up pictures. They were written by the version before this one, a program in Python
that was the model for every number and every word. That is what "as in Python", `cases.py` and names like `sheet.py` in
comments mean. Its last release is 1.6.0 (`git show v1.6.0:sheet.py`), and its newest form is in the last commit that still
has it: `git log --diff-filter=D -1 --format=%h^ -- blood/items/cases.py`. It is not the model any more. So:

- A test fails and you did not mean to change anything: the code is wrong, not the answer.
- You changed something on purpose: work out the right answer yourself, from the game or by hand, and write it into the
  file. Say in the commit why it is different now. Never copy what the program says without having checked it.
- Something new: write a test in Blood beside the code with the answer in it. Add to `cases/*.json` only where a file of
  many questions of one kind is there already.
- After a patch `tools/update_sheet.mjs` and the others renew `../data`. Answers that name odds or items may change with
  them. Check some of each kind by eye, and renew those that only follow the data.

**Screen pictures.** Four pictures of a real stash belong to the tests of `eyes` and `win`. They stay on the PC of whoever
took them (`fixtures/*.png` is ignored by git). Without them those tests say what they leave out: `blood test --show-output`.

**This PC or another.** Tests with `@tag("pc")` ask Windows' text reader or WebView2, which not every PC has. GitHub runs
them too, but they do not stop a release there. `--skip-tag pc` leaves them out.

A test that takes long gets `@timeout(ms: …)`; `env.sh` raises the limit for all to three minutes.

## The player's PC

The player may be playing on the PC you work on.

- Never start, stop or change the overlay that runs, or the game. Never write into its settings,
  `%LOCALAPPDATA%\poe2-overlay-blood` (copy a file out if you need real data; do not print personal content).
- No windows, sounds, key presses, mouse moves or clipboard changes on the live desktop. Use fakes and pictures. What can
  only be tried live gets a small program, or a line in your report that says so.
- Ask the internet only to read, a handful of questions, never in a loop, with nothing personal in them.
- Long commands at low priority (`nice -n 15`). Built programs and temp files do not belong into the project folder.

## Newer versions

`trade/update.blood` finds and fetches `app.zip` of the latest release, tests it in a folder of its own beside the running
one, and `trade/settle.blood` puts it in place at the next start; if the new one cannot read its data, the old one stays.
Because a program in use cannot be written over, this goes in turns, written down at the top of `settle.blood`.

`app.zip` also carries two small files for versions up to 1.6.0, which expect a program in Python: their updater
starts the one, and that starts ours. `tools/build.ps1` writes them. They can go when nobody has such a version any more.

`app/takeover.blood` brings along the settings of those versions, once.

## The toolchain

`tools/get_blood.ps1` names the versions of Blood and clang and the checksums of their downloads; `env.sh` and
`.github/actions/blood/action.yml` name the folders. Change all three together. Then run `blood pkg lock` if the packages
changed (`package.lock` has their checksums), all tests, and `tools/build.ps1`.
