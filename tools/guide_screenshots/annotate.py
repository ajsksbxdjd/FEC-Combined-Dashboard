"""Draw red outlines, numbered markers and arrows on the guide screenshots.

Rectangles are in CSS pixels of the shot (from raw/*.json, or written here);
the PNGs are 1.5x. Output: frontend/public/guide/*.jpg
"""
import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

RAW = Path(__file__).parent / "raw"
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
RED = (220, 38, 38)
S = 1.5
FONT = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 26)


def targets(name):
    return json.loads((RAW / f"{name}.json").read_text())["targets"]


def box(d, r, pad=6, width=5):
    x0, y0 = r["x"] * S - pad, r["y"] * S - pad
    x1, y1 = (r["x"] + r["w"]) * S + pad, (r["y"] + r["h"]) * S + pad
    d.rounded_rectangle([x0, y0, x1, y1], radius=12, outline=RED, width=width)
    return x0, y0, x1, y1


def badge(d, n, cx, cy, rad=20):
    d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=RED, outline="white", width=3)
    d.text((cx, cy + 1), str(n), fill="white", font=FONT, anchor="mm")


def arrow(d, start, end, width=9, head=30):
    (x0, y0), (x1, y1) = start, end
    ang = math.atan2(y1 - y0, x1 - x0)
    # stop the shaft at the head's base so the tip stays sharp
    bx, by = x1 - head * 0.8 * math.cos(ang), y1 - head * 0.8 * math.sin(ang)
    d.line([(x0, y0), (bx, by)], fill=RED, width=width)
    left = (x1 - head * math.cos(ang - 0.45), y1 - head * math.sin(ang - 0.45))
    right = (x1 - head * math.cos(ang + 0.45), y1 - head * math.sin(ang + 0.45))
    d.polygon([(x1, y1), left, right], fill=RED)


def save(img, name, width=1200):
    img = img.convert("RGB")
    if img.width > width:
        img = img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
    img.save(OUT / f"{name}.jpg", quality=84, optimize=True)
    print(name, img.size, (OUT / f"{name}.jpg").stat().st_size // 1024, "KB")


def open_raw(name):
    img = Image.open(RAW / f"{name}.png").convert("RGB")
    return img, ImageDraw.Draw(img)


# 1. Start an analysis: label, multiplier, photos, start
img, d = open_raw("1-upload")
t = targets("1-upload")
for i, r in enumerate(t):
    x0, y0, x1, y1 = box(d, r)
    badge(d, i + 1, x1 - 4, y0 + 2)
img2 = Image.new("RGB", (img.width, img.height + 80), (248, 250, 252)); img2.paste(img, (0, 0))
d2 = ImageDraw.Draw(img2)
arrow(d2, ((t[3]["x"] + t[3]["w"] * 0.75) * S, img.height + 60), ((t[3]["x"] + t[3]["w"] * 0.6) * S, (t[3]["y"] + t[3]["h"]) * S + 10))
save(img2, "1-start", width=600)

# 2. Counting (nothing to click: ring the progress)
img, d = open_raw("2-progress")
r = targets("2-progress")[0]
box(d, {"x": r["x"] - 40, "y": r["y"] - 120, "w": r["w"] + 80, "h": r["h"] + 150}, pad=0)
save(img, "2-counting", width=900)

# 3. Final: the green bar
img, d = open_raw("3-final")
r = targets("3-final")[0]
x0, y0, x1, y1 = box(d, r, pad=-2)
save(img, "3-final")

# 4. Review: photo list, the amber box, Confirm / Remove, Mark reviewed, Add box
img, d = open_raw("4-review")
t = targets("4-review")
lst = dict(t[0]); lst["h"] = min(lst["h"], 420)
x0, y0, x1, y1 = box(d, lst); badge(d, 1, x1 - 6, y0 + 4)
x0, y0, x1, y1 = box(d, t[1], pad=10); badge(d, 2, x1 + 4, y0 - 4)
arrow(d, (x1 + 170, y1 + 150), (x1 + 14, y1 + 6))
c, rm = t[2], t[3]
x0, y0, x1, y1 = box(d, {"x": c["x"], "y": min(c["y"], rm["y"]), "w": rm["x"] + rm["w"] - c["x"], "h": max(c["h"], rm["h"])})
badge(d, 3, x0 + 4, y0 - 4)
mark_rev = {"x": 1328 / S, "y": 104 / S, "w": 163 / S, "h": 44 / S}
add_box = {"x": 1740 / S, "y": 104 / S, "w": 132 / S, "h": 44 / S}
x0, y0, x1, y1 = box(d, mark_rev); badge(d, 4, x0 + 2, y1)
x0, y0, x1, y1 = box(d, add_box); badge(d, 5, x0 + 2, y1)
save(img, "4-review")

# 5. Download: Excel / CSV (toolbar from the final shot)
img, d = open_raw("3-final")
img = img.crop((1040, 100, 1900, 236)); d = ImageDraw.Draw(img)
excel = {"x": (1451 - 1040) / S, "y": (146 - 100) / S, "w": 110 / S, "h": 42 / S}
csv = {"x": (1586 - 1040) / S, "y": (146 - 100) / S, "w": 75 / S, "h": 42 / S}
x0, y0, x1, y1 = box(d, excel, pad=5); badge(d, 1, x0 - 2, y0 + 2, rad=18)
x0, y0, x1, y1 = box(d, csv, pad=5); badge(d, 2, x1 + 2, y0 + 2, rad=18)
save(img, "5-download", width=860)

# 6. Finish: the button, then the question
img, d = open_raw("3-final")
img = img.crop((1040, 100, 1900, 236)); d = ImageDraw.Draw(img)
fin = {"x": (1687 - 1040) / S, "y": (145 - 100) / S, "w": 172 / S, "h": 44 / S}
x0, y0, x1, y1 = box(d, fin, pad=5)
tall = Image.new("RGB", (img.width, img.height + 70), (248, 250, 252)); tall.paste(img, (0, 0))
img, d = tall, ImageDraw.Draw(tall)
arrow(d, (x0 - 120, img.height - 8), (x0 + 30, y1 + 8))
save(img, "6-finish-button", width=860)

img, d = open_raw("6-finish-dialog")
t = targets("6-finish-dialog")
x0, y0, x1, y1 = box(d, t[0]); badge(d, 1, x1 - 2, y0 + 2)
x0, y0, x1, y1 = box(d, t[1]); badge(d, 2, x1 - 2, y0 + 2)
save(img, "6-finish-question", width=700)
