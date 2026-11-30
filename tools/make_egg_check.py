"""
Build model_review/lab_egg_check.html: a one-click page to decide what each
doubtful egg in the lab photos is (trichuris / Ascaris / hookworm / not an egg).

Doubtful = an egg that the trichuris-only model or the model trained without
lab photos (combined3_best.pt) calls trichuris (>= 25%), or calls hookworm while
it has no label at all. The lab labels (lab_ascaris/labels, all "Ascaris")
taught the combined model to call such eggs Ascaris or background.

Also writes model_review/lab_egg_candidates.json (every egg's photo, box and
current label), which apply_egg_check.py uses with the downloaded answers.

Run from backend/ with the backend's Python:  python ..\tools\make_egg_check.py
"""
import base64, csv, json, sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
import cv2, torch
from torchvision.ops import box_iou
from ultralytics import YOLO
from ml import detector as d

DL = Path.home() / "Downloads"
LAB = DL / "lab_ascaris"
PHOTOS = BACKEND / "storage" / "uploads" / "21"          # the 432 lab photos, full size, rotation applied
OUT = Path(__file__).resolve().parents[1] / "model_review"
TRI = YOLO(str(BACKEND / "storage" / "models" / "trichuris.pt"))
NOLAB = YOLO(str(DL / "combined3_best.pt"))

rows = list(csv.DictReader(open(LAB / "split.csv")))
review = json.load(open(DL / "lab_review.json"))
eggs = []
for i in range(0, len(rows), 8):
    chunk = rows[i:i + 8]
    ims = d.load_images([str(PHOTOS / r["filename"]) for r in chunk])
    rt = TRI(ims, imgsz=960, conf=0.25, verbose=False)
    rn = NOLAB(ims, imgsz=960, conf=0.25, verbose=False)
    for r, im, a, b in zip(chunk, ims, rt, rn):
        h, w = im.shape[:2]
        name = r["filename"]
        lines = [l.split() for l in (LAB / "labels" / (Path(name).stem + ".txt")).read_text().split("\n") if l.strip()]
        removed = set(review.get("remove_boxes", {}).get(name, []))
        kept = [(n, l) for n, l in enumerate(lines, 1) if n not in removed]   # n = 1-based line number
        g = torch.tensor([[(float(x) - float(bw) / 2) * w, (float(y) - float(bh) / 2) * h,
                           (float(x) + float(bw) / 2) * w, (float(y) + float(bh) / 2) * h]
                          for _, (_, x, y, bw, bh) in kept]).reshape(-1, 4)
        cands = []   # (box, kind, conf, model)
        for res, who in ((a, "trichuris-only model"), (b, "model without lab photos")):
            for k in range(len(res.boxes)):
                nm = res.names[int(res.boxes.cls[k])].lower()
                kind = "trichuris" if "trichur" in nm else "hookworm" if "hookworm" in nm else None
                if kind:
                    cands.append((res.boxes.xyxy[k].float().cpu(), kind, float(res.boxes.conf[k]), who))
        merged = []   # one entry per egg: box of the strongest call, all calls listed
        for bx, kind, c, who in sorted(cands, key=lambda t: -t[2]):
            for e in merged:
                if float(box_iou(bx[None], e["xyxy"][None])[0, 0]) >= 0.5:
                    e["calls"].append(f"{who}: {kind} {c:.0%}")
                    break
            else:
                merged.append({"xyxy": bx, "kind": kind, "conf": c, "calls": [f"{who}: {kind} {c:.0%}"]})
        for e in merged:
            line = None
            if len(g):
                iou = box_iou(e["xyxy"][None], g)[0]
                j = int(iou.argmax())
                if float(iou[j]) >= 0.5:
                    line = kept[j][0]
            if e["kind"] == "hookworm" and line is not None:
                continue   # labelled Ascaris and only called hookworm: the review already decided these
            x1, y1, x2, y2 = e["xyxy"].tolist()
            # close-up, plus a wider view for context
            pics = []
            for pad, size in ((0.9, 420), (3.5, 260)):
                p = int(max(x2 - x1, y2 - y1) * pad)
                cx1, cy1, cx2, cy2 = max(0, int(x1) - p), max(0, int(y1) - p), min(w, int(x2) + p), min(h, int(y2) + p)
                crop = im[cy1:cy2, cx1:cx2].copy()
                t = max(2, int(max(crop.shape[:2]) / 220))
                cv2.rectangle(crop, (int(x1) - cx1, int(y1) - cy1), (int(x2) - cx1, int(y2) - cy1), (40, 40, 230), t)
                s = size / max(crop.shape[:2])
                crop = cv2.resize(crop, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
                pics.append(base64.b64encode(cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 82])[1]).decode())
            eggs.append({
                "id": f"{Path(name).stem}#{len([q for q in eggs if q['file'] == name]) + 1}",
                "file": name, "split": r["split"],
                "box": [round(x1 / w, 6), round(y1 / h, 6), round(x2 / w, 6), round(y2 / h, 6)],   # normalized x1 y1 x2 y2
                "label_line": line,        # 1-based line in lab_ascaris/labels/<photo>.txt, None = no label
                "calls": e["calls"],
                "close": pics[0], "wide": pics[1],
            })
    print(f"{min(i + 8, len(rows))}/{len(rows)} photos, {len(eggs)} eggs", flush=True)

OUT.mkdir(exist_ok=True)
(OUT / "lab_egg_candidates.json").write_text(json.dumps(
    [{k: v for k, v in e.items() if k not in ("close", "wide")} for e in eggs], indent=1), encoding="utf-8")
data = json.dumps([{"id": e["id"], "file": e["file"], "split": e["split"],
                    "labelled": e["label_line"] is not None, "calls": e["calls"],
                    "close": e["close"], "wide": e["wide"]} for e in eggs])
page = (Path(__file__).with_name("egg_check_template.html").read_text(encoding="utf-8")
        .replace("__EGGS__", data).replace("__COUNT__", str(len(eggs))))
(OUT / "lab_egg_check.html").write_text(page, encoding="utf-8")
print("written", OUT / "lab_egg_check.html", f"({(OUT / 'lab_egg_check.html').stat().st_size / 1e6:.1f} MB)")
