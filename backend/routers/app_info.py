"""
The app's own data on this computer: where it is kept, how much space each
batch's photos take, opening that folder, and (installed desktop app only)
uninstalling the app together with its data.
"""
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import get_db
from models import Batch
from paths import DATA_DIR, DB_FILE, FROZEN, STORAGE_ROOT, UPLOADS_DIR

router = APIRouter(prefix="/api/app", tags=["app"])

# The data folder's name (desktop.py user_data_dir), or the app's earlier name
# if that folder couldn't be renamed yet
DATA_FOLDER_NAMES = ("KatoScan", "FEC Combined")


def _folder_bytes(folder: Path) -> int:
    total = 0
    for root, _, files in os.walk(folder):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


@router.get("/storage")
def storage(db: Session = Depends(get_db)):
    """Where the data is and what it takes up, batch by batch."""
    rows = []
    for b in db.query(Batch).order_by(Batch.created_at.desc()).all():
        folder = UPLOADS_DIR / str(b.id)
        exists = folder.is_dir()
        rows.append({
            "id": b.id,
            "name": b.name,
            "status": b.status,
            "photos_deleted": bool(b.photos_deleted),
            "photos_folder": str(folder),
            "folder_exists": exists,
            "photos_bytes": _folder_bytes(folder) if exists else 0,
        })
    # Only the app's own files (run from source, DATA_DIR is the backend folder itself)
    total = _folder_bytes(STORAGE_ROOT) + (DB_FILE.stat().st_size if DB_FILE.exists() else 0)
    for extra in ("logs", "webview"):
        if (DATA_DIR / extra).is_dir():
            total += _folder_bytes(DATA_DIR / extra)
    return {
        "data_folder": str(DATA_DIR),
        "photos_folder": str(UPLOADS_DIR),
        "total_bytes": total,
        "photos_bytes": sum(r["photos_bytes"] for r in rows),
        "batches": rows,
        "platform": sys.platform,
        "can_uninstall": FROZEN,
    }


class OpenFolder(BaseModel):
    batch_id: int | None = None   # that batch's photos folder (or the photos folder if it is gone)
    photos: bool = False          # the folder that holds every batch's photos


def _reveal(folder: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(folder))  # noqa: S606 - opens File Explorer
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(folder)])
    else:
        subprocess.Popen(["xdg-open", str(folder)])


@router.post("/open-folder")
def open_folder(body: OpenFolder):
    """Show the app's data in File Explorer / Finder."""
    target = DATA_DIR
    if body.photos or body.batch_id is not None:
        UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        target = UPLOADS_DIR
        if body.batch_id is not None and (UPLOADS_DIR / str(body.batch_id)).is_dir():
            target = UPLOADS_DIR / str(body.batch_id)
    try:
        _reveal(target)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not open {target}: {e}")
    return {"opened": str(target)}


# ── uninstall (installed desktop app) ─────────────────────────────────────────

def _quit_soon() -> None:
    """Close the app a moment after answering, so the page gets the reply."""
    threading.Timer(1.5, lambda: os._exit(0)).start()


def _run_detached(args: list[str]) -> None:
    """Start a helper that outlives the app. It runs from the temp folder, so it
    doesn't hold on to the app's own folder while deleting it."""
    common = dict(close_fds=True, cwd=tempfile.gettempdir(),
                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if sys.platform == "win32":
        # a hidden console: no black windows flashing up while it works
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(args, creationflags=flags, **common)
    else:
        subprocess.Popen(args, start_new_session=True, **common)


def _uninstall_windows(data: Path) -> str:
    """A small script waits for the app to close, deletes the data folder, then
    runs the installer's own uninstaller silently (removes the app, Start menu
    and desktop shortcuts, and its entry in Settings > Apps)."""
    app_dir = Path(sys.executable).resolve().parent
    uninstaller = next(iter(sorted(app_dir.glob("unins*.exe"))), None)
    pid = os.getpid()
    lines = [
        "@echo off",
        "chcp 65001 >nul",
        ":wait",
        f'tasklist /FI "PID eq {pid}" 2>nul | find "{pid}" >nul',
        "if not errorlevel 1 (ping -n 2 127.0.0.1 >nul & goto wait)",
        "ping -n 3 127.0.0.1 >nul",
        # the app window's browser parts can take a few seconds to let go of the folder
        f'for /L %%i in (1,1,30) do if exist "{data}" (rmdir /s /q "{data}" & ping -n 2 127.0.0.1 >nul)',
    ]
    if uninstaller:
        lines.append(f'"{uninstaller}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART')
        removes = "installed"
    else:  # the unzipped copy (no installer): remove its folder
        lines.append(f'for /L %%i in (1,1,10) do if exist "{app_dir}" (rmdir /s /q "{app_dir}" & ping -n 2 127.0.0.1 >nul)')
        removes = "folder"
    lines.append('del "%~f0"')
    script = Path(tempfile.gettempdir()) / f"katoscan-uninstall-{pid}.cmd"
    # write_bytes, not write_text: on Windows write_text turns each "\r\n" into
    # "\r\r\n", and cmd started from the (console-less) app then runs nothing
    script.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))
    _run_detached(["cmd.exe", "/c", str(script)])
    return removes


def _uninstall_mac(data: Path) -> str:
    """Moves the app to the Trash, then (once it has closed) deletes the data folder."""
    exe = Path(sys.executable).resolve()
    bundle = None
    for parent in exe.parents:          # the outermost .app (the universal app holds one per chip)
        if parent.suffix == ".app":
            bundle = parent
    removes = "none"
    if bundle is not None and not str(bundle).startswith("/Volumes/"):   # not when opened from the dmg
        try:
            from Foundation import NSFileManager, NSURL  # pyobjc, part of the Mac app window
            ok = NSFileManager.defaultManager().trashItemAtURL_resultingItemURL_error_(
                NSURL.fileURLWithPath_(str(bundle)), None, None)[0]
            removes = "trash" if ok else "none"
        except Exception as e:
            print(f"[uninstall] could not move the app to the Trash: {e}")
    pid = os.getpid()
    script = f'while kill -0 {pid} 2>/dev/null; do sleep 0.5; done; sleep 1; rm -rf "{data}"'
    if removes == "none" and bundle is not None and not str(bundle).startswith("/Volumes/"):
        script += f'; rm -rf "{bundle}"'
        removes = "deleted"
    _run_detached(["/bin/sh", "-c", script])
    return removes


@router.post("/uninstall")
def uninstall():
    """Remove the app and everything it stored on this computer. Cannot be undone."""
    if not FROZEN:
        raise HTTPException(status_code=400, detail="Uninstalling works in the installed app only.")
    data = DATA_DIR.resolve()
    if data.name not in DATA_FOLDER_NAMES:   # never delete a folder that isn't the app's own
        raise HTTPException(status_code=400, detail=f"Unexpected data folder: {data}")
    print(f"[uninstall] removing the app and {data}")
    if sys.platform == "win32":
        removes = _uninstall_windows(data)
    elif sys.platform == "darwin":
        removes = _uninstall_mac(data)
    else:
        raise HTTPException(status_code=400, detail="Uninstalling isn't supported on this system.")
    _quit_soon()
    return {"removes": removes}
