"""
Write Downloads/lab_ascaris/photo_check.html: every lab photo with its current
labels (after the egg check) drawn on, to confirm each photo or fix it: change
an egg's type, remove a box, or draw an egg nobody labelled.

The page loads the photos from lab_ascaris/images/ next to it, so keep it in
that folder (send the whole folder if someone else does the check).
Answers download as photo_check_answers.json; build_lab_dataset_v2.py applies
them.

Run:  python tools\\make_photo_check.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_lab_dataset_v2 import LAB, egg_check_labels, split_rows  # noqa: E402

labels = egg_check_labels()
photos = [{"name": r["filename"], "split": r["split"], "boxes": labels[r["filename"]]} for r in split_rows()]
page = (Path(__file__).with_name("photo_check_template.html").read_text(encoding="utf-8")
        .replace("__PHOTOS__", json.dumps(photos, separators=(",", ":")))
        .replace("__COUNT__", str(len(photos))))
out = LAB / "photo_check.html"
out.write_text(page, encoding="utf-8")
print("written", out, f"({out.stat().st_size / 1e3:.0f} KB), {len(photos)} photos,",
      sum(len(p["boxes"]) for p in photos), "boxes")
