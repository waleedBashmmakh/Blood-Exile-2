"""The picture that work_tests.blood has read: an item as a crafting page shows it, drawn with one of Windows' letters.
    python blood/app/cases_picture.py, from the folder of the program.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

LINES = (("Sapphire Ring", (255, 255, 119)), ("Item Level: 81", (127, 127, 127)), ("+127 to maximum Life", (136, 136, 255)), ("+38% to Fire Resistance", (136, 136, 255)),
         ("+22% to Chaos Resistance", (136, 136, 255)), ("17% increased Rarity of Items found", (136, 136, 255)))
im = Image.new("RGB", (460, 230), (8, 8, 8))
d, f = ImageDraw.Draw(im), ImageFont.truetype("C:/Windows/Fonts/georgia.ttf", 19)
for k, (words, color) in enumerate(LINES):
    d.text((230 - d.textlength(words, f) / 2, 14 + 34 * k), words, color, f)
im.quantize(32).save(Path(__file__).parent / "cases" / "picture.png", optimize=True)
