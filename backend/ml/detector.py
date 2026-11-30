import os
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

MODELS_DIR = Path(__file__).parent.parent / "storage" / "models"

# One combined model for both counted egg types:
#   combined.pt — "combined3_fromG_best.pt": YOLOv8n with 3 classes (trichuris,
#                 hookworm_egg, ascaris_egg), trained at 960 px, starting from
#                 model G (the hookworm + Ascaris model) with the lab photos added.
#                 It replaced the two-model setup (hookworm.pt at 640 + a 960
#                 second check, and trichuris.pt at 960) on 2026-11-29 (run the
#                 same way as the old hookworm model, see IMG_SIZE): on the
#                 held-out P1.5 test set and the 138 held-out lab photos it missed
#                 fewer hookworm eggs (4 vs 8), the same Trichuris eggs (6 vs 6), and
#                 put far fewer wrong boxes on the lab photos' Ascaris eggs
#                 (hookworm 0 vs 12, Trichuris 1 vs 44) (combined3_fromG_colab.ipynb).
# Any YOLO model works here if its class names contain "hookworm" and/or
# "trichur" ("ascaris" classes are recognised but never counted).
MODEL_FILE = MODELS_DIR / "combined.pt"


@lru_cache(maxsize=1)
def _cuda_available() -> bool:
    try:
        import torch
        return torch.cuda.is_available()
    except Exception:
        return False


# ── Tunable parameters ────────────────────────────────────────────────────────
# BATCH_SIZE: images per chunk in routers/inference.py (one DB commit + one
#   progress update per chunk; the next chunk is decoded while this one runs).
#   Each decoded 12 MP photo is ~37 MB of RAM, so keep it modest on CPU.
BATCH_SIZE = 16 if _cuda_available() else 8

# MODEL_BATCH: images per forward pass. Measured on the lab's 12 MP photos
#   (16-core laptop CPU): batch 1 = 100 ms/img, 4 = 48 ms/img, 16 = 58 ms/img.
MODEL_BATCH = 16 if _cuda_available() else 4

# DECODE_WORKERS: threads decoding JPEGs. A 12 MP photo takes ~175 ms to decode
#   on one core, which used to be most of the inference time.
DECODE_WORKERS = max(1, min(8, (os.cpu_count() or 2) - 1))

# IMG_SIZE: first-pass resolution, as in FEC Analyser. 640 instead of the
#   model's 960 training resolution: the part 1 lab ZIP (216 photos) took 48 s
#   of model time at 960 and ~12 s at 640 + the 960 second opinion below.
#   Accuracy at the dashboard's rules was the same (2026-11-29): P1.5 hookworm
#   test (590 photos, 385 eggs) 374 counted right / 15 wrong / 11 missed at
#   640+960 vs 375 / 22 / 10 at 960; held-out lab photos 0 hookworm and 0
#   trichuris counted (960: 1 trichuris). Trichuris counted on P1.5 (no labels
#   to check): 265 vs 271.
IMG_SIZE = 640

# SECOND_OPINION_SIZE: images with a hookworm / trichuris box are predicted
#   again at the model's training resolution, and each box records its score
#   there (`conf_960`). A box the model doesn't confirm at full detail goes to
#   review (scoring.SECOND_OPINION_MIN). Why: shrunk to 640, some debris looks
#   like an egg outline (IMG_3840's blob: 0.88 at 640, 0.09 at 960). Only
#   photos with a box get this pass, so it costs little (most photos have none).
#   None = skip the extra pass (faster; the rule then never triggers).
SECOND_OPINION_SIZE = 960
# ─────────────────────────────────────────────────────────────────────────────

_model = None
_decoder = ThreadPoolExecutor(DECODE_WORKERS, thread_name_prefix="decode")


def get_model():
    """The combined model, loaded once."""
    global _model
    if _model is None:
        try:
            import torch
            from ultralytics import YOLO
        except ImportError as e:
            raise RuntimeError(f"Missing dependency: {e}. Install ultralytics and torch.") from e

        if not MODEL_FILE.exists():
            raise FileNotFoundError(
                f"Model not found at {MODEL_FILE}. Place {MODEL_FILE.name} in backend/storage/models/"
            )

        gpu = _cuda_available()
        device = "cuda" if gpu else "cpu"
        print(f"[detector] Loading {MODEL_FILE.name} on {device}")

        model = YOLO(str(MODEL_FILE))
        model.to(device)
        _class_species(model.names)  # raises if it counts neither egg type

        if gpu:
            # Let cuDNN auto-tune kernel selection for the fixed input shape.
            # First batch is slightly slower while it benchmarks, then ~15% faster.
            torch.backends.cudnn.benchmark = True

        _model = model
        print(
            f"[detector] Ready — {MODEL_FILE.name} {model.names}, device={device}, "
            f"batch={BATCH_SIZE}, imgsz={IMG_SIZE}, half={gpu}"
        )
    return _model


def load_models() -> None:
    get_model()


def _class_species(names: dict) -> dict[int, str | None]:
    """
    Map each model class id to what the dashboard does with it:
      'hookworm' / 'trichuris' = counted egg types, 'ascaris' = known look-alike
      (never counted), None = ignored.
    A 1-class model whose class name is neither (e.g. 'egg') counts as hookworm.
    """
    out: dict[int, str | None] = {}
    for i, n in names.items():
        low = n.lower()
        if "hookworm" in low:
            out[i] = "hookworm"
        elif "trichur" in low or "whipworm" in low:
            out[i] = "trichuris"
        elif "ascaris" in low:
            out[i] = "ascaris"
        else:
            out[i] = None
    if len(names) == 1 and not any(out.values()):
        out = {i: "hookworm" for i in names}
    if not any(v in COUNTED for v in out.values()):
        raise RuntimeError(f"Model has no hookworm or trichuris class: {names}")
    return out


COUNTED = ("hookworm", "trichuris")
NMS_IOU = 0.7            # Ultralytics' default NMS IoU
SAME_EGG_IOU = 0.5       # two boxes this overlapping = the same egg


def _parse_results(results) -> list[list[dict]]:
    """
    Convert ultralytics Results (predicted with agnostic_nms=False, so every
    class keeps its own boxes) → list of detection dicts per image.

    Hookworm and trichuris boxes are counted; Ascaris boxes only take part
    (see 1 and 3); any other class is ignored entirely.

    1. Class-agnostic NMS over all boxes: one box per egg, the higher-scoring
       class wins. If the model scores an egg as more Ascaris than hookworm /
       trichuris, the counted box is dropped (not counted).
    2. A hookworm box and a trichuris box on the same egg (IoU >= SAME_EGG_IOU)
       that both survive NMS are one egg: only the higher-scoring one is kept,
       so an egg is never counted as both species.
    3. Each kept box records the model's Ascaris score (`ascaris_conf`) and its
       score as the OTHER counted species (`rival_conf`) for the same egg. A
       high one marks the egg as contested, which sends it to review instead
       of the auto-count (scoring.CONTESTED_ASCARIS / CONTESTED_RIVAL).
    """
    import torch
    from torchvision.ops import box_iou, nms

    all_detections: list[list[dict]] = []
    for result in results:
        img_h, img_w = result.orig_shape[0], result.orig_shape[1]  # (H, W)
        kind_of = _class_species(result.names)
        cls_all = result.boxes.cls.cpu().long()
        use = torch.tensor(
            [kind_of.get(int(c)) in (*COUNTED, "ascaris") for c in cls_all], dtype=torch.bool
        )
        xyxy = result.boxes.xyxy.float().cpu()[use]
        conf = result.boxes.conf.float().cpu()[use]
        cls = cls_all[use]
        kinds = [kind_of.get(int(c)) for c in cls]
        mask = {k: torch.tensor([x == k for x in kinds], dtype=torch.bool) for k in ("ascaris", *COUNTED)}

        def same_egg_max(k: int, kind: str) -> float | None:
            m = mask[kind]
            if not m.any():
                return None
            same = box_iou(xyxy[k : k + 1], xyxy[m])[0] >= SAME_EGG_IOU
            return float(conf[m][same].max()) if same.any() else None

        dets: list[dict] = []
        kept: list[tuple[int, str]] = []
        for k in nms(xyxy, conf, NMS_IOU).tolist():      # sorted by confidence, high → low
            kind = kinds[k]
            if kind not in COUNTED:
                continue  # e.g. an Ascaris egg: the model saw it, but it is not counted
            rival = "trichuris" if kind == "hookworm" else "hookworm"
            # Same egg already kept as the other species (higher score): skip
            if any(
                kk != kind and float(box_iou(xyxy[k : k + 1], xyxy[j : j + 1])[0, 0]) >= SAME_EGG_IOU
                for j, kk in kept
            ):
                continue
            kept.append((k, kind))
            x1, y1, x2, y2 = xyxy[k].tolist()
            dets.append({
                "egg_type":     kind,
                "x_center":     ((x1 + x2) / 2) / img_w,
                "y_center":     ((y1 + y2) / 2) / img_h,
                "width":        (x2 - x1) / img_w,
                "height":       (y2 - y1) / img_h,
                "confidence":   float(conf[k]),
                "ascaris_conf": same_egg_max(k, "ascaris"),
                "rival_conf":   same_egg_max(k, rival),
            })
        all_detections.append(dets)
    return all_detections


def _decode(path: str):
    # Same reader Ultralytics uses for a path input (EXIF rotation applied), so
    # detections are identical to passing the path — verified on the lab photos.
    from ultralytics.utils.patches import imread
    im = imread(path)
    if im is None:
        raise RuntimeError(f"could not read image {Path(path).name}")
    return im


def load_images(image_paths: list[str]) -> list:
    """Decode images in parallel threads (OpenCV releases the GIL while decoding)."""
    return list(_decoder.map(_decode, image_paths))


def predict_images(images: list) -> list[list[dict]]:
    """
    Run the model on decoded images, MODEL_BATCH per forward pass: every image
    at IMG_SIZE, then images with a box again at SECOND_OPINION_SIZE.
    Returns one list of detection dicts per image (same order).

    Only images with the SAME shape share a forward pass. Ultralytics pads a
    mixed-shape batch to a square but a single image (or a same-shape batch)
    only to the nearest stride, and that changes confidences. Grouping by
    shape makes every image's result identical to predicting it alone, which
    is how the model was evaluated. (The lab ZIP mixes 4096x3072 JPGs,
    4032x3024 / 5712x4284 HEICs and both orientations, so this matters.)
    """
    out = _predict_at(images, list(range(len(images))), IMG_SIZE, conf=0.25)

    if SECOND_OPINION_SIZE:
        if SECOND_OPINION_SIZE == IMG_SIZE:
            for dets in out.values():
                for d in dets:
                    d["conf_960"] = d["confidence"]
        else:
            need = [i for i, dets in out.items() if dets]
            second = _predict_at(images, need, SECOND_OPINION_SIZE, conf=0.05)
            for i in need:
                h, w = images[i].shape[:2]
                for d in out[i]:
                    d["conf_960"] = _best_match(d, second[i], w, h)

    return [out[i] for i in range(len(images))]


def _predict_at(images: list, idxs: list[int], imgsz: int, conf: float) -> dict[int, list[dict]]:
    """Predict images[idxs] at one resolution; images of the same shape share a forward pass."""
    model = get_model()
    gpu = _cuda_available()
    out: dict[int, list[dict]] = {}

    by_shape: dict[tuple, list[int]] = {}
    for idx in idxs:
        by_shape.setdefault(images[idx].shape, []).append(idx)
    groups = [
        same[i : i + MODEL_BATCH]
        for same in by_shape.values()
        for i in range(0, len(same), MODEL_BATCH)
    ]

    for group in groups:
        results = model(
            [images[i] for i in group],
            imgsz=imgsz,
            conf=conf,
            half=gpu,       # FP16 on GPU: ~2× faster, negligible accuracy loss
            # Per-class boxes; _parse_results does the cross-class NMS itself so it
            # can also read the Ascaris / other-species score of each egg.
            agnostic_nms=False,
            verbose=False,
            stream=False,   # False is faster for known-size chunks
        )
        for i, dets in zip(group, _parse_results(results)):
            out[i] = dets
    return out


def _best_match(det: dict, others: list[dict], w: int, h: int) -> float:
    """Highest confidence among `others` boxes of the same egg type on the same
    egg (IoU >= SAME_EGG_IOU), else 0."""
    import torch
    from torchvision.ops import box_iou

    others = [o for o in others if o["egg_type"] == det["egg_type"]]
    if not others:
        return 0.0
    xyxy = lambda d: [(d["x_center"] - d["width"] / 2) * w, (d["y_center"] - d["height"] / 2) * h,
                      (d["x_center"] + d["width"] / 2) * w, (d["y_center"] + d["height"] / 2) * h]
    iou = box_iou(torch.tensor([xyxy(det)]), torch.tensor([xyxy(o) for o in others]))[0]
    same = [o["confidence"] for o, v in zip(others, iou.tolist()) if v >= SAME_EGG_IOU]
    return max(same, default=0.0)


def run_batch_inference(image_paths: list[str]) -> list[list[dict]]:
    """Decode + predict a list of image paths. Returns one list of detection
    dicts per input image (same order)."""
    return predict_images(load_images(image_paths))


def run_inference(image_path: str) -> list[dict]:
    """Single-image wrapper kept for compatibility."""
    return run_batch_inference([image_path])[0]
