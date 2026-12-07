"""
Convert the egg model (backend/storage/models/combined.pt) to ONNX
(combined.onnx next to it), which is what the dashboard runs.

Needs Ultralytics + PyTorch, which the dashboard itself no longer does, so run
it from a separate environment:
    py -3.12 -m venv export_venv
    export_venv\\Scripts\\pip install ultralytics==8.4.60 onnx onnxslim onnxruntime
    export_venv\\Scripts\\python tools\\export_onnx.py [path\\to\\model.pt]

Then check the result with tools/compare_onnx.py before using it.
The export allows any photo size and batch size (dynamic=True), so the
dashboard can feed 640 px and 960 px photos at their own shapes, exactly as
Ultralytics does with the .pt model.
"""
import shutil
import sys
from pathlib import Path

from ultralytics import YOLO

MODELS = Path(__file__).resolve().parent.parent / "backend" / "storage" / "models"
src = Path(sys.argv[1]) if len(sys.argv) > 1 else MODELS / "combined.pt"
model = YOLO(str(src))
print("classes:", model.names)
out = Path(model.export(format="onnx", dynamic=True, simplify=True, imgsz=960, batch=1))
dst = MODELS / "combined.onnx"
if out.resolve() != dst.resolve():
    shutil.move(str(out), dst)
print("written", dst, f"({dst.stat().st_size / 1e6:.1f} MB)")
