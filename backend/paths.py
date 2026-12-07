"""
Where the backend finds its files.

Two kinds of files, kept apart so the desktop app works on every computer:
  - bundled, read-only: the model and the web pages (inside the app when it is
    packaged, next to this file when run from source)
  - the user's data, written while working: the database and uploaded photos.
    Run from source they stay in backend/ as before. The desktop app sets
    FEC_DATA_DIR to the user's own app-data folder (desktop.py), because the
    app's own folder may be read-only (Mac .app, Program Files) and is replaced
    by updates.
"""
import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent

# Bundled files: PyInstaller unpacks them to sys._MEIPASS
FROZEN = getattr(sys, "frozen", False)
APP_DIR = Path(getattr(sys, "_MEIPASS", _HERE))
MODELS_DIR = APP_DIR / "storage" / "models"
# The exported web pages (frontend: npm run export). Inside the app they are
# bundled as web/; from source they are used straight from frontend/out when
# that exists (run `python desktop.py` to try the app without packaging it).
WEB_DIR = APP_DIR / "web" if FROZEN else _HERE.parent / "frontend" / "out"

# The user's data
DATA_DIR = Path(os.environ.get("FEC_DATA_DIR") or _HERE)
STORAGE_ROOT = DATA_DIR / "storage"
UPLOADS_DIR = STORAGE_ROOT / "uploads"
DB_FILE = DATA_DIR / "fec.db"
