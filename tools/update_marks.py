"""Cuts the few marks that crystals.py looks for on the game's screen and stores them in data/marks.npz.

    python tools/update_marks.py player.dds world.png

player.dds   the sheet with the icons of the game's own map (art/2dart/minimap/player.dds in the game's files), 14 in a
             row, 64 pixels each, in the order of the table MinimapIcons
world.png    a picture of the game, 2560 x 1440, with the world map open
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

READY, TAKEN = 37, 993          # IncursionArchitectUpgrade: the beacon still has its crystal; IncursionEncounterComplete

sheet, world = Image.open(sys.argv[1]).convert("RGBA"), np.asarray(Image.open(sys.argv[2]).convert("L"))
icons = [np.asarray(sheet.crop((i % 14 * 64, i // 14 * 64, i % 14 * 64 + 64, i // 14 * 64 + 64))) for i in (READY, TAKEN)]
# both ends of the golden plaque in the middle of the upper edge; the title between them changes
mid = world.shape[1] // 2
ends = [world[8:64, mid - 185:mid - 110], world[8:64, mid + 110:mid + 185]]
np.savez_compressed(Path(__file__).parent.parent / "data" / "marks.npz", beacon=np.stack(icons), plaque=np.stack(ends))
