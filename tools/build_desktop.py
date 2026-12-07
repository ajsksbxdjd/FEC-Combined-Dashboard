"""
Build the FEC Combined desktop app for THIS computer's system.

    backend\\venv\\Scripts\\python tools\\build_desktop.py        (Windows)
    backend/venv/bin/python tools/build_desktop.py             (Mac)

Needs: backend/venv with requirements-desktop.txt, Node (npm) for the web
pages, and backend/storage/models/combined.onnx (tools/export_onnx.py).
Steps: export the web pages (frontend/out), package with PyInstaller
(backend/fec_desktop.spec), run the packaged app's self-test, then zip it:
    Windows  backend/dist/FEC-Combined-Windows.zip   (the folder with FEC Combined.exe)
    Mac      backend/dist/FEC Combined.app           (made universal + .dmg by the GitHub build)
"""
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND, FRONTEND = ROOT / "backend", ROOT / "frontend"
NPM = "npm.cmd" if sys.platform == "win32" else "npm"


def run(cmd, cwd):
    print(">", " ".join(map(str, cmd)), flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)


if not (FRONTEND / "node_modules").exists():
    run([NPM, "ci"], FRONTEND)
run([NPM, "run", "export"], FRONTEND)
run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "fec_desktop.spec"], BACKEND)

dist = BACKEND / "dist"
if sys.platform == "darwin":
    exe = dist / "FEC Combined.app" / "Contents" / "MacOS" / "FEC Combined"
else:
    exe = dist / "FEC Combined" / "FEC Combined.exe"
test_data = BACKEND / "build" / "selftest-data"
shutil.rmtree(test_data, ignore_errors=True)
result = subprocess.run([str(exe), "--selftest"], env={**__import__("os").environ, "FEC_DATA_DIR": str(test_data)})
log = (test_data / "logs" / "app.log").read_text(encoding="utf-8", errors="replace")
print(log[-1500:])
if result.returncode != 0 or "SELFTEST OK" not in log:
    sys.exit("Self-test of the packaged app FAILED (log above)")

if sys.platform == "win32":
    archive = shutil.make_archive(str(dist / "FEC-Combined-Windows"), "zip", dist, "FEC Combined")
    print("built", archive)
else:
    print("built", dist / "FEC Combined.app", platform.machine())
