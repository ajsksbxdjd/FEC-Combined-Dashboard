# PyInstaller recipe for the FEC Combined desktop app. Run through
# tools/build_desktop.py, which exports the web pages first:
#     backend\venv\Scripts\python tools\build_desktop.py
# Output: backend/dist/FEC Combined/ (Windows: FEC Combined.exe inside;
# Mac: also backend/dist/FEC Combined.app).
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

HERE = Path(SPECPATH)
WEB = HERE.parent / "frontend" / "out"
assert (WEB / "index.html").exists(), "Export the web pages first: cd frontend && npm run export"
MODEL = HERE / "storage" / "models" / "combined.onnx"
assert MODEL.exists(), "Model missing: run tools/export_onnx.py"
ICON = HERE / "assets" / ("icon.icns" if sys.platform == "darwin" else "icon.ico")

a = Analysis(
    [str(HERE / "desktop.py")],
    pathex=[str(HERE)],
    datas=[
        (str(MODEL), "storage/models"),
        (str(WEB), "web"),
    ],
    # uvicorn picks its event loop / protocol modules at run time
    hiddenimports=collect_submodules("uvicorn") + ["routers", "routers.batches", "routers.detections",
                                                   "routers.images", "routers.inference", "routers.overlaps",
                                                   "routers.reports"],
    excludes=["torch", "torchvision", "ultralytics", "tensorflow", "matplotlib", "pandas", "scipy",
              "tkinter", "IPython", "pytest", "PyQt5", "PyQt6", "PySide2", "PySide6"],
    noarchive=False,
)
# OpenCV's video library (~40 MB on Windows) is never used: photos only
a.binaries = [b for b in a.binaries if "opencv_videoio_ffmpeg" not in b[0]]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FEC Combined",
    console=False,          # no terminal window; output goes to the log file (desktop.py)
    icon=str(ICON),
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="FEC Combined", upx=False)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="FEC Combined.app",
        icon=str(ICON),
        bundle_identifier="org.fec.combined",
        info_plist={
            "CFBundleDisplayName": "FEC Combined",
            "CFBundleShortVersionString": "1.0.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
        },
    )
