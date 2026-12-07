"""
Egg detection: the combined YOLOv8n model run with ONNX Runtime.

The model is `storage/models/combined.onnx`, exported from `combined.pt`
(combined3_fromG_v2_outputs/best.pt) by tools/export_onnx.py. ONNX Runtime
replaces PyTorch + Ultralytics at run time: the desktop app is about a fifth
of the size, and it runs on Windows (x64 and ARM) and Macs (Apple Silicon and
Intel) without a GPU.

Every step Ultralytics does around the model is done here the same way
(Ultralytics 8.4.60, the version the dashboard's results were checked with):
  - photo reading: cv2.imdecode, EXIF rotation applied (ultralytics.utils.patches.imread)
  - resizing: LetterBox(auto=True): long side to imgsz, padded with grey 114
    only up to a multiple of 32 (data/augment.py)
  - BGR -> RGB, 0-1 floats
  - boxes: best class per box, kept if its score > conf, per-class NMS at
    IoU 0.7, at most 300 per photo (utils/nms.py), scaled back to the photo
    (utils/ops.py scale_boxes)
tools/compare_onnx.py checks that the boxes match the .pt model's.

Any YOLO model works here if its class names contain "hookworm" and/or
"trichur" ("ascaris" classes are recognised but never counted).
"""
import ast
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from paths import MODELS_DIR

MODEL_FILE = MODELS_DIR / "combined.onnx"

# ── Tunable parameters ────────────────────────────────────────────────────────
# BATCH_SIZE: images per chunk in routers/inference.py and live.py (one DB
#   commit + one progress update per chunk; the next chunk is decoded while this
#   one runs). Each decoded 12 MP photo is ~37 MB of RAM, so keep it modest.
BATCH_SIZE = 8

# MODEL_BATCH: images per forward pass (same-shape photos only, see _predict_at).
MODEL_BATCH = 4

# DECODE_WORKERS: threads decoding JPEGs. A 12 MP photo takes ~175 ms to decode
#   on one core, which used to be most of the inference time.
DECODE_WORKERS = max(1, min(8, (os.cpu_count() or 2) - 1))

# IMG_SIZE: first-pass resolution, as in FEC Analyser. 640 instead of the
#   model's 960 training resolution: the part 1 lab ZIP (216 photos) took 48 s
#   of model time at 960 and ~12 s at 640 + the 960 second opinion below, with
#   the same accuracy at the dashboard's rules (2026-11-29, first combined model).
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

COUNTED = ("hookworm", "trichuris")
NMS_IOU = 0.7            # Ultralytics' default NMS IoU
SAME_EGG_IOU = 0.5       # two boxes this overlapping = the same egg
MAX_DET = 300            # Ultralytics' default
MAX_NMS = 30000
MAX_WH = 7680            # class offset for per-class NMS (Ultralytics)
PAD_VALUE = 114

_session = None
_names: dict[int, str] = {}
_stride = 32
_decoder = ThreadPoolExecutor(DECODE_WORKERS, thread_name_prefix="decode")


def get_model():
    """The ONNX Runtime session, loaded once."""
    global _session, _names, _stride
    if _session is None:
        import onnxruntime as ort

        if not MODEL_FILE.exists():
            raise FileNotFoundError(
                f"Model not found at {MODEL_FILE}. Run tools/export_onnx.py, or place "
                f"{MODEL_FILE.name} in backend/storage/models/"
            )
        print(f"[detector] Loading {MODEL_FILE.name} with ONNX Runtime {ort.__version__}")
        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        session = ort.InferenceSession(str(MODEL_FILE), opts, providers=["CPUExecutionProvider"])
        meta = session.get_modelmeta().custom_metadata_map
        names = {int(k): v for k, v in ast.literal_eval(meta["names"]).items()}
        _class_species(names)  # raises if it counts neither egg type
        _stride = int(ast.literal_eval(meta.get("stride", "32")))
        _names = names
        _session = session
        print(
            f"[detector] Ready — {MODEL_FILE.name} {names}, device=cpu, "
            f"batch={BATCH_SIZE}, imgsz={IMG_SIZE}, threads={os.cpu_count()}"
        )
    return _session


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


# ── box helpers (numpy versions of torchvision.ops.box_iou / nms) ─────────────

def box_iou(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """IoU of every box in a (N, 4 xyxy) with every box in b (M, 4) -> (N, M)."""
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    lt = np.maximum(a[:, None, :2], b[None, :, :2])
    rb = np.minimum(a[:, None, 2:], b[None, :, 2:])
    wh = np.clip(rb - lt, 0, None)
    inter = wh[..., 0] * wh[..., 1]
    return inter / (area_a[:, None] + area_b[None, :] - inter)


def nms(boxes: np.ndarray, scores: np.ndarray, iou_thres: float) -> np.ndarray:
    """Greedy NMS like torchvision.ops.nms: indices kept, highest score first;
    a box is dropped when its IoU with a kept box is > iou_thres."""
    order = np.argsort(-scores, kind="stable")
    keep = []
    while order.size:
        i = order[0]
        keep.append(i)
        if order.size == 1:
            break
        iou = box_iou(boxes[i : i + 1], boxes[order[1:]])[0]
        order = order[1:][iou <= iou_thres]
    return np.array(keep, dtype=np.int64)


# ── pre / post-processing (as Ultralytics does it) ────────────────────────────

def _letterbox(im: np.ndarray, imgsz: int) -> np.ndarray:
    """LetterBox(new_shape=imgsz, auto=True, stride=32): Ultralytics' resize for a
    single photo or a batch of same-shape photos."""
    h, w = im.shape[:2]
    r = min(imgsz / h, imgsz / w)
    new_w, new_h = round(w * r), round(h * r)
    dw, dh = (imgsz - new_w) % _stride, (imgsz - new_h) % _stride
    dw, dh = dw / 2, dh / 2
    if (w, h) != (new_w, new_h):
        im = cv2.resize(im, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    top, bottom = round(dh - 0.1), round(dh + 0.1)
    left, right = round(dw - 0.1), round(dw + 0.1)
    return cv2.copyMakeBorder(im, top, bottom, left, right, cv2.BORDER_CONSTANT, value=(PAD_VALUE,) * 3)


def _model_nms(pred: np.ndarray, conf_thres: float):
    """Ultralytics non_max_suppression for one photo (agnostic=False, best class
    only). pred: (4 + nc, N) raw model output. Returns xyxy (K, 4), conf (K,), cls (K,)."""
    x = pred.T                                    # (N, 4 + nc)
    scores = x[:, 4:]
    cls = scores.argmax(1)
    conf = scores[np.arange(len(x)), cls]
    keep = conf > conf_thres
    x, conf, cls = x[keep], conf[keep], cls[keep]
    if not len(x):
        return np.zeros((0, 4), np.float32), np.zeros(0, np.float32), np.zeros(0, np.int64)
    xy, wh = x[:, :2], x[:, 2:4]
    boxes = np.concatenate([xy - wh / 2, xy + wh / 2], 1)
    if len(boxes) > MAX_NMS:
        top = np.argsort(-conf, kind="stable")[:MAX_NMS]
        boxes, conf, cls = boxes[top], conf[top], cls[top]
    i = nms(boxes + cls[:, None] * MAX_WH, conf, NMS_IOU)[:MAX_DET]
    return boxes[i], conf[i], cls[i]


def _scale_boxes(boxes: np.ndarray, net_shape: tuple, img_shape: tuple) -> np.ndarray:
    """Model-input box coordinates -> the photo's pixels (Ultralytics scale_boxes + clip)."""
    gain = min(net_shape[0] / img_shape[0], net_shape[1] / img_shape[1])
    pad_x = round((net_shape[1] - round(img_shape[1] * gain)) / 2 - 0.1)
    pad_y = round((net_shape[0] - round(img_shape[0] * gain)) / 2 - 0.1)
    boxes = boxes.copy()
    boxes[:, [0, 2]] -= pad_x
    boxes[:, [1, 3]] -= pad_y
    boxes /= gain
    boxes[:, [0, 2]] = boxes[:, [0, 2]].clip(0, img_shape[1])
    boxes[:, [1, 3]] = boxes[:, [1, 3]].clip(0, img_shape[0])
    return boxes


def _parse_boxes(xyxy: np.ndarray, conf: np.ndarray, cls: np.ndarray, img_w: int, img_h: int) -> list[dict]:
    """
    Turn one photo's boxes (per class, after the model's NMS) into detection dicts.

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
    kind_of = _class_species(_names)
    kinds_all = [kind_of.get(int(c)) for c in cls]
    use = np.array([k in (*COUNTED, "ascaris") for k in kinds_all], dtype=bool)
    xyxy, conf = xyxy[use].astype(np.float32), conf[use].astype(np.float32)
    kinds = [k for k, u in zip(kinds_all, use) if u]
    mask = {k: np.array([x == k for x in kinds], dtype=bool) for k in ("ascaris", *COUNTED)}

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
        x1, y1, x2, y2 = (float(v) for v in xyxy[k])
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
    return dets


# ── public API ────────────────────────────────────────────────────────────────

def _decode(path: str):
    # Same as Ultralytics' imread for a path input: EXIF rotation applied.
    im = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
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

    Only images with the SAME shape share a forward pass, so every image's
    result is identical to predicting it alone (Ultralytics pads a mixed-shape
    batch to a square, and that changes confidences; the lab ZIP mixes 4096x3072
    JPGs, 4032x3024 / 5712x4284 HEICs and both orientations).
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
    session = get_model()
    input_name = session.get_inputs()[0].name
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
        boxed = np.stack([_letterbox(images[i], imgsz) for i in group])   # (B, H, W, 3) BGR
        x = np.ascontiguousarray(boxed[..., ::-1].transpose(0, 3, 1, 2)).astype(np.float32) / 255
        preds = session.run(None, {input_name: x})[0]                     # (B, 4 + nc, N)
        net_shape = x.shape[2:]
        for i, pred in zip(group, preds):
            h, w = images[i].shape[:2]
            xyxy, c, cls = _model_nms(pred, conf)
            out[i] = _parse_boxes(_scale_boxes(xyxy, net_shape, (h, w)), c, cls, w, h)
    return out


def _best_match(det: dict, others: list[dict], w: int, h: int) -> float:
    """Highest confidence among `others` boxes of the same egg type on the same
    egg (IoU >= SAME_EGG_IOU), else 0."""
    others = [o for o in others if o["egg_type"] == det["egg_type"]]
    if not others:
        return 0.0
    xyxy = lambda d: [(d["x_center"] - d["width"] / 2) * w, (d["y_center"] - d["height"] / 2) * h,
                      (d["x_center"] + d["width"] / 2) * w, (d["y_center"] + d["height"] / 2) * h]
    iou = box_iou(np.array([xyxy(det)], np.float32), np.array([xyxy(o) for o in others], np.float32))[0]
    same = [o["confidence"] for o, v in zip(others, iou.tolist()) if v >= SAME_EGG_IOU]
    return max(same, default=0.0)


def run_batch_inference(image_paths: list[str]) -> list[list[dict]]:
    """Decode + predict a list of image paths. Returns one list of detection
    dicts per input image (same order)."""
    return predict_images(load_images(image_paths))


def run_inference(image_path: str) -> list[dict]:
    """Single-image wrapper kept for compatibility."""
    return run_batch_inference([image_path])[0]
