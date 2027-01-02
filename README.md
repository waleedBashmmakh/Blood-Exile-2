# Blood Exile 2

Live prices for Path of Exile 2 over the game, on your currency stash tabs and for single items, a crafting adviser that leads you step by step, your temple runs at a glance, and proposals for the rooms of the Vaal temple. It works by looking at the screen and at the game's log. It is one small program, written in the language [Blood](https://blood-lang.org).

**[Download Blood-Exile-2.zip](../../releases/latest/download/Blood-Exile-2.zip)**, unpack it and start **Blood Exile 2** in the new folder. Do not use the green "Code" button for that: it gives you the source code, which does not run by itself.

## What it does

**Cheat sheet.** Press Ctrl+Alt+G. A narrow window opens at the left edge, beside the stash if that is open, and shows what helps right where you are: in a map its boss, the Waystone modifiers that kill you and what you may meet; before a boss only that boss, with how to fight it, its key and its drops with prices; in a trial its modifiers, the worst first; at home the bosses you have keys for, search texts for the stash to copy, and the campaign bonuses you still lack; with a stash tab open the items of that tab by price. When you walk on, this first page follows. Anything else you read stays, and a small button says where you are now. The window stays open until you close it (✕, Esc or the same keys) and keeps its size and place.

Six tabs hold the rest: Now, Endgame, Mechanics, Trials, Craft and Character. Every topic is two clicks away. Click a row, a picture or a chip and it opens where it stands, with all the game says about it, how its price moved in seven days, how many you have in the stash, and a button that copies its name. Click the mark of a Waystone modifier to say how it feels to your character: Danger, Careful, Fine or Good. The search texts for the stash follow your marks.

Ctrl+Alt+F opens it ready to type. The search looks through everything at once, about 5,700 entries: items, bosses, modifiers, mechanics, gems and every term of the game. What you typed stays until you clear it. You can click and scroll in the sheet while the game keeps the keyboard; only a click into the search field takes it. "Use the cheat sheet" in the tray menu, under "Cheat sheet", turns it off, and its shortcuts with it.

**Prices.** Point at an item and press Ctrl+C. Gear and uniques show what people ask for one like it on the official trade site: the green signs are what an offer must have, and a click switches each on or off. Currency and everything else from the Currency Exchange shows its price, a chart of the days before, the change in 7 days and how much was traded. A click on an offer opens it where it stands, with all its modifiers; the ones your item has too are ticked. The wheel goes on to dearer offers. "Trade site ↗" opens the same search on the official trade website in your browser. The window stays until you close it, with ✕ or Ctrl+Alt+P; it never goes by itself. Only while another program covers the game does it step aside. ‹ leads back to the item before.

"My items" (Ctrl+Alt+P) is your own list: what you starred and what you looked up lately, with today's price and how it moved, and a search over all exchange items and uniques. "Item prices" in the tray menu has a switch for it. Alt+E and Ctrl+E, the keys of other price apps such as PoE Overlay II, are left to them: our window does not open then.

Do you use another app for prices? Turn off "Show item prices" in the tray menu, under "Item prices". The window goes, Ctrl+Alt+P and what you copy are left to the other app, and nothing is asked of the trade site. The crafting adviser stays and opens with Alt+C only, because other price apps copy items with Ctrl+Alt+C as well. The numbers on the stash slots have their own switch, Ctrl+Alt+H.

**Crafting adviser.** Point at an item and press Alt+C (or Ctrl+Alt+C). A line at the top always says what to do next. Say what you want on it: write it ("life, 2 res, 35% movement speed"), click it, or show a picture of an item you like (the camera button, Ctrl+V, or drop a file). What the picture shows appears as small signs: take away what you don't need with ×, make it weaker or stronger with a click on the tier; weak modifiers are read too, but left out until you click them.

The adviser then shows in pictures what to use now, how likely it is to work, what to do when it misses, the way after that, and everything you need on average with today's prices. After each step keep the mouse on the item for a moment: the adviser looks at it again by itself (or press Alt+C). The window says what the step brought, whether you wanted it and what you spent so far, and the advice changes with it. "Other ways and cheaper wishes" unfolds more than one way: the cheapest, one with fewer clicks, one that keeps the item you have, other good things to use now, and what it would cost to want a little less. Point at any picture to read more. Up to six wishes work. Ctrl+Alt+A shows and hides it.

Above the item, and in the window, stands a verdict on this very item: the chance that it still gets everything you want, the chance that it becomes something worth at least half of that, or that it has failed because a new base would do as well. When the whole goal gets out of reach, "Closest it can get" names what this item can still become, and a click goes for that. "If you use" says beforehand what an Orb of Annulment, a Chaos Orb or a Vaal Orb puts at risk now. Worth means what it costs on average to craft one that far, not an offer from the trade site. "My budget" says what a sum is enough for: click one, or write "60 div" into the text line. It then offers the versions of your item that cost no more than that on average, with weaker tiers or without a wish, and a click goes for one.

Pictures from crafting simulators, with ranges such as (110-154)% instead of numbers, can be read too.

The item itself gets a frame in your bag, stash tab or the crafting place of the Currency tab, with the next orb and its chance on the corner, and a green tick when it is finished. The frame goes when the item is moved or covered, and comes back when it is there again. "Frame on the item I craft" in the tray menu turns it off.

The two small sheets at the top switch between one item and several. With several, each Alt+C adds an item with its own wishes, way and frame, and "All" shows the next step of each and one list of what they need together.

The adviser works only in friendly places: your hideout, towns, the Well of Souls, the Vaal Ruins and the like. When you enter any other area it closes and gives back the memory its arithmetic took; your items and wishes are remembered.

It weighs orbs, omens, Essences, Alloys, Abyssal bones, Forgemarks, Bloodvials, Fluxes, the Fracturing Orb and new bases against each other for every state the item can be in, by the rules in the game's own texts. The game does not publish how often each modifier comes; those odds are what players measured (poe2db.tw), and the window says so where only estimates exist. Costs are averages: bad luck costs more. In simulated crafting the real averages were within about 15% of what it promised. It does not count catalysts with the Omen of Catalysing Exaltation, corrupting or sanctifying.

**Stash.** Open a special stash tab and every slot shows what the stack is worth. Point at a slot and the numbers under the game's own box make way, while a box beside the stash shows the price of one and what the item does. Empty slots get a blue frame and in blue the price of one, so you see what you do not own yet ("Mark items I don't own" in the tray menu turns it off). The bar under the tab shows the total, with buttons for Divine, Exalted and Chaos. The numbers change only when something in the tab changes, or when new prices arrive.

It knows these tabs: Currency, Essences, Delirium, Breach, Ritual, Expedition, Abyss, Fragments, Runes, Kalguuran Runes, Soul Cores, Idols and Ancient Augments. Ordinary grid tabs are not read.

**Size.** Drag the lower right corner of the cheat sheet, the prices or the crafting window to make it larger or smaller, or turn the wheel with Ctrl held. Each remembers its size; a double-click on the corner brings the usual one back. "Size of the windows" in the tray menu changes all three.

**Tracker.** Every tab you open is remembered: what is in it and what it is worth. The bar under the stash shows the total of all tabs next to that of the open one, and the round $ button beside the X of the stash opens and closes a list of what each tab is worth. Press Ctrl+Alt+S for the total, one list of all your items from every tab, what this session brought in, a chart over time and a list of what changed. The session gain counts items at today's prices, so a price that moves is not a gain. A new session starts after 6 hours without opening the stash, or with "New session".

The tracker updates a tab when you open it. It leaves out the guild stash, items without a price, and tabs that are not on the list above. Two tabs of the same kind look alike to it, so keep one of each kind. It files everything under the league picked in the tray menu.

**Crystals.** Open the Temple Console once, so that the app can read how many crystals you have; the counter appears from then on. A click on the icon by the clock shows whether it knows them, and has the switch for the counter. Each temple run uses 6 Energised Crystals. Atziri's Soul Core beside the minimap carries the number of runs you have, and the ring around it fills with every crystal for the next one. Without a run the core is dark; the ring turns green when you can hold no more crystals. The overlay reads the counter and the large button whenever the Temple Console is open: a run that is paid for and waits counts as one try until you enter the temple. In maps it watches the Vaal Beacons on the game's own map, small or large, and adds a crystal when the golden triangle you stood at turns grey. For that the small map must be on (Show Corner Map in the game's options). What the map cannot show is put right by the next look at the console: an extra crystal from a tablet, and in a party that everybody but the owner of the map gets one from only half of the beacons. Each character has crystals of its own, so after you picked a character a small question mark stands beside the number until you open the console once. The ring goes away while the world map or another large panel, the bag or a stash is open or the mouse is near; "Temple tries in the ring by the minimap" in the tray menu turns it off.

**Reliquary Vault.** In the Temple Console, point at an Ancient Reliquary Vault. The unique it holds appears at the top left with its picture and the price of a normal copy that is not corrupted. The last three stay in view, so you can compare. Windows' own text reader reads the box; it works offline.

**Missing bonuses.** Open the campaign map (U). Every passive point or permanent bonus you can still take gets a ring, and a list beside the map shows all the bonuses of that act. It knows them by the symbols the game draws: in colour while you can take them, grey and crossed out once they are yours. Bosses with a bonus all look the same, so when only some of them are done the list says how many are left; point at a ringed symbol to see its name. A few bonuses have no symbol of their own (Yama, Omniphobia, the tattoos, the fish, the Beast) and are listed for you to check.

**Streaming.** Click the icon by the clock and tick "I stream". Your viewers then see the overlay, and its letters are half as large again, so that they can be read in a stream of 720p too. Share your whole screen (in OBS a Display Capture, in Discord the entire screen): when only the game's window is shared, no program can show anything over it. "Streaming" in the tray menu has a switch for each of the two.

**What am I missing.** Ctrl+Alt+M lists the missing bonuses of all acts at once, for the character you played last. Passive points come from the log file the game writes (`logs/Client.txt`). That file does not mention buffs, so for those it uses the areas you never entered and what your campaign maps showed.

**Temple.** Open the Temple Console and the whole proposed path appears on the board as small circles, with the icon of each room and its number. Red circles are the cards to place now. Smaller white ones come later and depend on the cards you draw. The proposal stays the same while you place its cards. It is worked out again after a map changed the temple, or if you place something else. A run can rebuild Paths, and the game takes no new Path beside those: pick up a Path card once, and the proposal follows the tiles that light up. "Open planner" opens the full planner over the game, where you pick the strategy and enter your Atlas points once.

## Install and run

1. Download [`Blood-Exile-2.zip`](../../releases/latest/download/Blood-Exile-2.zip) from the [latest release](../../releases/latest). `app.zip` there is only for the update inside the app.
2. Unzip it to a folder of your own, for example in Documents. Nothing has to be installed.
3. Double-click **Blood Exile 2** in that folder (not inside the zip). The first time a window says that the app is running and shows the main keys.
4. Set the game to Windowed Fullscreen or Windowed, click into it and press Ctrl+Alt+G in your hideout.

The app has no window of its own. Its icon, a D in a red ring, sits by the clock; Windows may hide it behind the ^. Click it to see the keys and whether the game was found; right-click it for the league, the options and Quit.

**Nothing happens?** Look for that icon first. If an older version is still running, quit it and start again. If Windows shows a blue warning ("Windows protected your PC"), choose "More info", then "Run anyway": the program is not signed, and Windows warns about every new file of that kind. When the app cannot start, it says why and writes it to `error.txt` in its folder.

It needs 64-bit Windows 10 (version 2004) or 11, a processor with AVX2 (those the game asks for have it), and the game in windowed or borderless mode. The temple planner also uses Microsoft Edge WebView2, which Windows 11 has and Windows 10 gets with Edge. Everything else is in the folder: no Visual C++ package, no administrator rights.

To remove it, quit it and delete its folder. Your settings are in a folder of their own, named under "Safety".

| Keys (only while the game is in front) | |
|---|---|
| Ctrl+Alt+G | cheat sheet: what helps right here |
| Ctrl+Alt+F | cheat sheet, ready to type |
| Ctrl+C on an item | what it costs |
| Ctrl+Alt+P | prices: your own list and the search |
| Alt+C or Ctrl+Alt+C on an item | crafting adviser for that item; again after every step |
| Ctrl+Alt+A | show or hide the crafting adviser |
| Ctrl+Alt+U | next currency |
| Ctrl+Alt+H | show or hide the slot prices |
| Ctrl+Alt+T | temple planner |
| Ctrl+Alt+S | stash tracker |
| Ctrl+Alt+R | read the temple again from nothing (also the Refresh button) |
| Ctrl+Alt+M | missing passive points and buffs |

"One key for it" in the tray menu of the cheat sheet adds F1 to F11 as a second way to open it. Esc clears the search first, then closes the sheet. The small ? at its bottom lists all keys.

## How current it is

- Prices come from poe.ninja every 10 minutes, for the league you picked.
- The facts are read from the game's own files, version 1.0.1. The line at the bottom of the sheet says which version they are from, and turns light red when your game is newer.
- What the files do not say, such as where a boss key comes from, was checked against at least two player sources for 1.0 and 1.0.1. The list of supplies in the campaign has only one source.
- How to renew the facts after a patch is under "After a patch".

## What the marks mean

- A light red total with `≥`: some slots are covered, unreadable or have no price, so the real total is higher. Covered slots are counted once the tooltip is gone.
- `–` on a slot: poe.ninja has no price for it.
- The bar shows the league and the time of the prices. They are renewed every 10 minutes.

## Safety

- It takes a picture of the screen while the game is in front. Pictures stay in memory and are never saved or sent.
- It reads the game's log. It looks only at the lines about the game's version, areas, levels, passive points and when a character was picked, skips chat, and sends nothing of it anywhere. The guide for the command line ("Ask the game's files"), which only runs when you start it, also looks at the lines about the scene, the window's focus and who was slain. It finds the log by asking Windows where the running game was started from. In the game's options file it looks up one thing: whether the small map is on.
- The overlay is left out of screen shares and recordings. "Show the overlay to my viewers" in the tray menu, under "Streaming", changes that.
- It looks at what you copy only while the game is in front, and only keeps the text of an item. (Ctrl+C and Ctrl+Alt+C are the game's own keys for copying the item under the mouse.) With "Prices of what I copy" turned off it looks only while Ctrl and Alt are held down. Pictures you give the adviser are read on your PC by Windows' own text reader and not kept.
- It does not read the game's memory, open the game process, change game files, or click in the game. It presses a key in two cases only, and always the game's own key for copying the item under the mouse. When you press Alt+C, it presses Ctrl+C once. And after you clicked on the item you are crafting, with the crafting adviser open, it presses Ctrl+Alt+C, up to three times, to see what your orb brought; "Look at it again by itself after I click on it" turns that off. It never uses an orb, moves an item or clicks.
- It needs no login and no administrator rights, and opens no port.
- There is no telemetry: nothing about you, your stash or your use of the app is collected or sent.
- It contacts three places only: `poe.ninja` for prices and the pictures of items, the public trade search of `pathofexile.com` when you ask what an item costs (the item's modifiers are in the question, nothing about you; no login, and never faster than the site allows), and this GitHub repository to see if there is a newer version. The trade search is not an official interface for programs: Grinding Gear Games may change or close it. The temple planner has no internet access.
- As with any web request, those sites see your IP address.
- The list of items you looked up is in a file on your PC.
- The tracker keeps item names, amounts and values in a file on your PC, never pictures. "Keep stash history" in the tray menu turns it off.
- Settings, the stash history, the last prices and a short log of what the app did (`log.txt`, begun anew at every start) are in `%LOCALAPPDATA%\poe2-overlay-blood`. Delete that folder to reset. Versions up to 1.6.0 kept them in `%LOCALAPPDATA%\poe2-stash-overlay`: the first start takes them over and leaves the old folder as it is, so delete that one too if you want to begin anew.

Grinding Gear Games does not approve any third-party tool. This project is not affiliated with or endorsed by Grinding Gear Games or poe.ninja. Game names and pictures belong to Grinding Gear Games.

## Updates

Once a day the app asks this repository for its latest release. If there is a newer one, the tray menu shows "Update to … and restart"; nothing is installed until you click it. "Look for updates once a day" in the same menu turns the question off.

The download has to be exactly the file that GitHub names, and the new version must be able to read all its data before it takes the place of the old one. If anything is in the way, the old version stays and starts again. Where the folder cannot be written to, the menu opens the download page instead.

**From version 1.6.0 or older:** the same menu entry brings you here. Those versions were another program inside; the new one is `app\Blood Exile 2.exe`, your `Start.cmd` starts it from then on, and the old files are cleared away. Settings, prices and stash history are kept. If you would rather begin with a clean folder, download the package once more.

Up to version 1.3.0 this app was called PoE2 Stash Overlay. Copies older than that do not find the new address by themselves: download the package once more.

## Build and run from source

A copy run this way does not look for updates. It needs 64-bit Windows, the [Visual Studio Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/) with "Desktop development with C++", and [Node.js](https://nodejs.org) 22.15 or newer. In this folder:

    powershell -ExecutionPolicy Bypass -File tools\get_blood.ps1
    build.cmd
    Start.cmd

The first line fetches the language (Blood 0.0.28) and clang 23.1.7 from their own releases, 400 MB, checks them and puts them into `%LOCALAPPDATA%\Programs`. `build.cmd` makes the program in `%LOCALAPPDATA%\poe2-overlay-blood\program`, and `Start.cmd` starts it with the data of this folder. Run `build.cmd` again after a change, then quit the app and start it anew.

To check and test, in Git Bash:

    cd blood
    source env.sh
    blood check
    blood test
    node --test ../tests/temple_rules.test.mjs

Some tests read pictures of a real stash, which are not in this repository. Without them they say what they leave out (`blood test --show-output`). `blood/AGENTS.md` says how the parts fit together and how to work on them.

Older versions are the tags up to `v1.6.0`. Until then, and in a few commits after it, the program was written in Python; its last state is the commit before "Remove the Python version".

## Ask the game's files

A guide for the command line. It opens no window and looks at no picture: where you are comes from the log the game writes, everything else from the game's own tables. In Git Bash:

    cd blood
    source env.sh
    blood build guide.say.main -o "$LOCALAPPDATA/poe2-overlay-blood/program/guide.exe"
    guide() { "$LOCALAPPDATA/poe2-overlay-blood/program/guide.exe" ../data "$@"; }

    guide                            where you are, what the game says to do there, and the Ritual chain with the Head of the King
    guide G1_1 G2_town               the way from one area to another
    guide find head of the king
    guide atlas ritual               what the Atlas holds under a word
    guide maps forest                the maps of the Atlas, all or those with a word

The log does not say which quests are done, so what comes next is a guess from the areas you entered, and it says so.

## After a patch

Start the game once so that its log names the new version, then:

    cd tools
    npm install --prefix . --ignore-scripts pathofexile-dat
    node update_sheet.mjs "D:/SteamLibrary/steamapps/common/Path of Exile 2"
    node update_guide.mjs "D:/SteamLibrary/steamapps/common/Path of Exile 2"

It needs Node.js 22 or newer and takes about a minute for each. It reads the game's files, the public item lists of pathofexile.com and the measured odds on poe2db.tw, and writes `data/sheet.json.gz`. The advice is plain text in `data/guide.txt`; the first lines there explain how it is written. Run the tests afterwards: they notice pages that lost their data.

After a new league added items, the small pictures need to be renewed too. In Git Bash:

    cd blood
    source env.sh
    blood run pictures.main -- icons
    blood run pictures.main -- craft
    blood run pictures.main -- uniques

They come from poe.ninja and the game's own picture server, each once. `blood/pictures/main.blood` says what else can be renewed when a patch changes the lettering, the map symbols or the beacons.

## Make a release

Put the new number in `VERSION` and run `build.cmd` once (it writes the number into `blood/app/package.blood` as well), commit both, then push a tag with the same number:

    git tag v1.0.1
    git push origin v1.0.1

GitHub fetches Blood and clang, runs all tests, builds the package from the source, tells it which repository it came from, and publishes it. The same source always gives the same files, to the byte. Every push to `main` is checked, tested and built too, without publishing. To build the package on your own PC:

    powershell -ExecutionPolicy Bypass -File tools\build.ps1 -Repository owner/name

It puts `Blood-Exile-2.zip` and `app.zip` into `%LOCALAPPDATA%\poe2-overlay-blood\dist`.

## Files

| File | What it is |
|---|---|
| `Start.cmd`, `build.cmd` | Start the program from this source, and build it |
| `VERSION` | The number of this version |
| `blood/` | The program, in the language [Blood](https://blood-lang.org). `blood/AGENTS.md` is the way in for whoever works on it |
| `blood/app/` | The windows and what ties it together: tray, shortcuts, settings, start |
| `blood/eyes/` | Reads the picture of the game: the stash, the map, the crystals, the item under the mouse |
| `blood/win/` | The Windows calls: screen picture, game window, shortcuts, tray, text reader |
| `blood/book/` | The cheat sheet's pages and search, the game's log, the stash history |
| `blood/items/` | Reads copied items, pictures and wishes in plain words |
| `blood/craft/` | The crafting adviser: the odds, the cheapest way, and its words |
| `blood/trade/` | Prices of poe.ninja and the trade site, your list, uniques, and the update |
| `blood/temple/` | Runs the temple planner unseen and draws its proposal |
| `blood/guide/` | Direction from the game's own files, for the command line |
| `blood/pictures/` | Makes the small pictures in `data/`; not part of the program |
| `blood/fixtures/` | What several tests read |
| `temple/` | [a-temple-solver](https://github.com/HonorCodes/a-temple-solver) by HonorCodes, commit `2e22ff1`, with newer placement rules (listed at the top of its `README.md`), MPL-2.0 (`temple/LICENSE`) |
| `temple_bridge.js`, `temple_skin.css` | Pass the planner the screen picture, and give it the overlay's colours |
| `data/guide.txt` | The pages and the advice of the cheat sheet, as plain text |
| `data/sheet.json.gz` | The facts of the cheat sheet, made from the game's files |
| `data/direction.json.gz` | What the guide for the command line knows, made from the game's files |
| `data/core.png` | The picture of the temple runs: the game's own Atziri's Soul Core |
| `data/` | Also slot positions, the list of campaign bonuses, and small pictures of what it has to recognise |
| `tests/temple_rules.test.mjs` | Tests that the temple planner only proposes what the game accepts |
| `tools/get_blood.ps1`, `tools/build.ps1` | Fetch what it takes to build, and build the program and the package |
| `tools/package/` | The short read-me of the package |
| `tools/update_sheet.mjs`, `tools/gamedata.mjs` | Run after every patch: renews the facts of the cheat sheet |
| `tools/update_guide.mjs` | Run after every patch: renews `data/direction.json.gz` |
| `tools/update_layouts.mjs` | Run if a patch moves the stash slots |
| `tools/update_about.mjs` | Run if a patch changes what the items do |
| `tools/update_map.mjs` | Run if a patch changes the map symbols, then `blood run pictures.main -- map ../tools/map_icons` |
| `.github/` | Tests every push to `main`, and makes the release |
