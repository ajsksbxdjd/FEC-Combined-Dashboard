"""
Draw the app icon (an egg under a microscope-slide blue) and save it as
backend/assets/icon.png, icon.ico (Windows) and icon.icns (Mac).

    backend\\venv\\Scripts\\python tools\\make_icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent.parent / "backend" / "assets"
OUT.mkdir(parents=True, exist_ok=True)
S = 1024

img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((40, 40, S - 40, S - 40), radius=220, fill=(30, 64, 175, 255))       # blue tile
d.ellipse((150, 150, S - 150, S - 150), fill=(59, 130, 246, 255))                          # lit field of view

egg = Image.new("RGBA", (S, S), (0, 0, 0, 0))
e = ImageDraw.Draw(egg)
e.ellipse((300, 250, 724, 774), fill=(254, 243, 199, 255), outline=(120, 53, 15, 255), width=26)  # shell
for x, y in ((430, 420), (560, 470), (470, 570), (590, 600), (520, 380)):                 # inner cells
    e.ellipse((x - 46, y - 46, x + 46, y + 46), fill=(217, 119, 6, 220))
egg = egg.rotate(-28, resample=Image.BICUBIC, center=(S / 2, S / 2))
shadow = egg.split()[3].filter(ImageFilter.GaussianBlur(18)).point(lambda a: a * 0.35)
img.paste((0, 0, 0, 255), (14, 18), shadow)
img.alpha_composite(egg)

img.save(OUT / "icon.png")
img.save(OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.save(OUT / "icon.icns")
print("written", *(p.name for p in sorted(OUT.iterdir())))
