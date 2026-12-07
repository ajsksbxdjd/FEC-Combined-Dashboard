"""
Check that the ONNX detector (backend/ml/detector.py) finds the same boxes as
the old Ultralytics + PyTorch detector, and counts the same eggs by the
dashboard's rules (scoring.is_accepted at 0.70).

    export_venv\\Scripts\\python tools\\compare_onnx.py OLD_DETECTOR.py FOLDER [FOLDER ...]

OLD_DETECTOR.py: the Ultralytics version of backend/ml/detector.py, e.g.
    git show 9733593:backend/ml/detector.py > old_detector.py
(it loads storage/models/combined.pt). Each FOLDER is a folder of photos.
Run with the environment from tools/export_onnx.py (it has both runtimes).
"""
import importlib.util
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.stdout.reconfigure(encoding="utf-8")
BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND))

import scoring  # noqa: E402
from ml import detector as new  # noqa: E402

spec = importlib.util.spec_from_file_location("old_detector", sys.argv[1])
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)
old.MODELS_DIR = BACKEND / "storage" / "models"
old.MODEL_FILE = old.MODELS_DIR / "combined.pt"


def status(d):
    o = SimpleNamespace(source="yolo", is_deleted=False, is_duplicate=False, is_confirmed=False, **d)
    if scoring.is_accepted(o, scoring.DEFAULT_THRESHOLD):
        return "counted"
    return "review" if scoring.needs_review(o, scoring.DEFAULT_THRESHOLD) else "none"


def run(det, paths):
    t = time.perf_counter()
    res = []
    for i in range(0, len(paths), 8):
        res += det.predict_images(det.load_images(paths[i:i + 8]))
    return res, time.perf_counter() - t


def tally(res):
    c = {}
    for ds in res:
        for d in ds:
            k = f"{d['egg_type']} {status(d)}"
            c[k] = c.get(k, 0) + 1
    return dict(sorted(c.items()))


old.get_model(); new.get_model()
worst = {"confidence": 0.0, "conf_960": 0.0, "box": 0.0}
for folder in sys.argv[2:]:
    paths = sorted(str(p) for p in Path(folder).iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    r_old, t_old = run(old, paths)
    r_new, t_new = run(new, paths)
    diff_photos = []
    for p, a, b in zip(paths, r_old, r_new):
        same = len(a) == len(b) and all(x["egg_type"] == y["egg_type"] and status(x) == status(y) for x, y in zip(a, b))
        if not same:
            diff_photos.append(Path(p).name)
            continue
        for x, y in zip(a, b):
            worst["confidence"] = max(worst["confidence"], abs(x["confidence"] - y["confidence"]))
            worst["conf_960"] = max(worst["conf_960"], abs((x.get("conf_960") or 0) - (y.get("conf_960") or 0)))
            worst["box"] = max(worst["box"], max(abs(x[k] - y[k]) for k in ("x_center", "y_center", "width", "height")))
    print(f"\n{folder}: {len(paths)} photos | PyTorch {t_old:.0f}s, ONNX {t_new:.0f}s")
    print(f"  PyTorch: {tally(r_old)}")
    print(f"  ONNX:    {tally(r_new)}")
    print(f"  photos whose boxes differ (count, type or counted/review): {len(diff_photos)} {diff_photos[:10]}")
print(f"\nlargest difference on matching boxes: confidence {worst['confidence']:.5f}, "
      f"960 score {worst['conf_960']:.5f}, box position {worst['box']:.6f} (fraction of photo)")
