"""
Build Downloads/lab_dataset_v2.zip: the 432 lab Kato-Katz photos with corrected
labels, for step 5b of combined3_fromG_v2_colab.ipynb.

Starts from lab_ascaris/ (every box Ascaris, class 1) and lab_review.json (10
boxes removed), then applies, in order:

1. egg_check_answers.json from lab_egg_check.html (the 202 doubtful eggs):

  answer        egg had an Ascaris label      egg had no label
  trichuris     relabelled trichuris          trichuris box added
  ascaris       kept as Ascaris               Ascaris box added
  hookworm      relabelled hookworm           hookworm box added
  not_egg       label removed                 nothing
  unsure        label removed, egg blanked    egg blanked

2. photo_check_answers.json from lab_ascaris/photo_check.html, if it exists:
   for every photo changed there, its boxes are replaced by the ones saved on
   that page (same five kinds; "not an egg" boxes are dropped).

"Blanked" = painted over (OpenCV inpainting) in TRAINING photos, so the model
is taught neither "egg" nor "background" there. In held-out photos the egg is
left as it is and listed in unsure.json; the notebook ignores any prediction on
it when scoring.

Labels are written with the 3-class model's ids: 0 trichuris, 1 hookworm_egg,
2 ascaris_egg (CLASS_NAMES in the notebook).

Run with the backend's Python:  python tools\\build_lab_dataset_v2.py
"""
import csv
import json
import zipfile
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

DL = Path.home() / "Downloads"
LAB = DL / "lab_ascaris"
REVIEW = DL / "lab_review.json"
ANSWERS = DL / "egg_check_answers.json"
PHOTO_ANSWERS = DL / "photo_check_answers.json"
CANDIDATES = Path(__file__).resolve().parents[1] / "model_review" / "lab_egg_candidates.json"
OUT_ZIP = DL / "lab_dataset_v2.zip"

CLASS_ID = {"trichuris": 0, "hookworm": 1, "ascaris": 2}
OLD_ASCARIS = 1                       # Ascaris id in lab_ascaris/labels
BLANK_GROW = 0.15                     # blank a little beyond the box so no egg edge is left


def to_xyxy(line):
    _, cx, cy, w, h = line.split()
    cx, cy, w, h = map(float, (cx, cy, w, h))
    return [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]


def clamp_box(b):
    return [round(min(max(v, 0.0), 1.0), 6) for v in b]


def split_rows():
    return list(csv.DictReader(open(LAB / "split.csv")))


def egg_check_labels():
    """photo -> list of {"kind": trichuris|ascaris|hookworm|unsure, "box": [x1, y1, x2, y2] normalized},
    after the review and the egg check (step 1 above)."""
    review = json.load(open(REVIEW))
    answers = json.load(open(ANSWERS))["answers"]
    cands = json.load(open(CANDIDATES))
    missing = [c["id"] for c in cands if c["id"] not in answers]
    assert not missing, f"{len(missing)} eggs not answered, e.g. {missing[:3]}"
    by_file = {}
    for c in cands:
        by_file.setdefault(c["file"], []).append(c)

    out = {}
    for r in split_rows():
        name = r["filename"]
        lines = [l for l in (LAB / "labels" / f"{Path(name).stem}.txt").read_text().split("\n") if l.strip()]
        assert all(int(l.split()[0]) == OLD_ASCARIS for l in lines), name
        removed = set(review.get("remove_boxes", {}).get(name, []))
        kind_of_line = {n: (None if n in removed else "ascaris") for n in range(1, len(lines) + 1)}
        extra = []
        for c in by_file.get(name, []):
            a, n = answers[c["id"]], c["label_line"]
            kind = None if a == "not_egg" else a
            if n is not None:
                kind_of_line[n] = kind
            elif kind:
                extra.append({"kind": kind, "box": clamp_box(c["box"])})
        boxes = [{"kind": k, "box": clamp_box(to_xyxy(lines[n - 1]))} for n, k in sorted(kind_of_line.items()) if k]
        out[name] = boxes + extra
    return out


def final_labels():
    """egg_check_labels() with the photo check's changes on top (step 2 above)."""
    labels = egg_check_labels()
    changed = 0
    if PHOTO_ANSWERS.exists():
        photos = json.load(open(PHOTO_ANSWERS))["photos"]
        for name, p in photos.items():
            if name in labels and p.get("boxes") is not None:
                labels[name] = [{"kind": b["kind"], "box": clamp_box(b["box"])}
                                for b in p["boxes"] if b["kind"] in (*CLASS_ID, "unsure")]
                changed += 1
    return labels, changed


def main():
    labels, changed = final_labels()
    rows = split_rows()
    stats = Counter()
    unsure_test = {}
    with zipfile.ZipFile(OUT_ZIP, "w", zipfile.ZIP_STORED) as z:
        for r in rows:
            name, split = r["filename"], r["split"]
            boxes = labels[name]
            out = []
            for b in boxes:
                if b["kind"] in CLASS_ID:
                    x1, y1, x2, y2 = b["box"]
                    out.append(f"{CLASS_ID[b['kind']]} {(x1 + x2) / 2:.6f} {(y1 + y2) / 2:.6f} {x2 - x1:.6f} {y2 - y1:.6f}")
                stats[f"{split} {b['kind']}"] += 1
            blank = [b["box"] for b in boxes if b["kind"] == "unsure"]
            img_bytes = (LAB / "images" / name).read_bytes()
            if blank and split == "train":
                im = cv2.imdecode(np.frombuffer(img_bytes, np.uint8), cv2.IMREAD_COLOR)
                h, w = im.shape[:2]
                mask = np.zeros((h, w), np.uint8)
                for x1, y1, x2, y2 in blank:
                    gx, gy = (x2 - x1) * BLANK_GROW, (y2 - y1) * BLANK_GROW
                    cv2.rectangle(mask, (int((x1 - gx) * w), int((y1 - gy) * h)),
                                  (int((x2 + gx) * w), int((y2 + gy) * h)), 255, -1)
                im = cv2.inpaint(im, mask, 7, cv2.INPAINT_TELEA)
                img_bytes = cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()
                stats["training photos with eggs blanked"] += 1
            elif blank:
                unsure_test[name] = blank
            z.writestr(f"images/{name}", img_bytes)
            z.writestr(f"labels/{Path(name).stem}.txt", "\n".join(out))
        z.writestr("split.csv", (LAB / "split.csv").read_text())
        z.writestr("unsure.json", json.dumps(unsure_test, indent=1))
        z.writestr("README.txt", __doc__.strip() + f"\n\nPhotos changed in the photo check: {changed}\nCounts:\n" +
                   "\n".join(f"  {k}: {v}" for k, v in sorted(stats.items())) + "\n")
    print(f"photos changed in the photo check: {changed}")
    for k, v in sorted(stats.items()):
        print(f"  {k}: {v}")
    print(f"held-out photos with unsure eggs (ignored when scoring): {len(unsure_test)}")
    print(f"written {OUT_ZIP} ({OUT_ZIP.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
