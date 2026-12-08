"""
KatoScan as a desktop app: starts the backend on this computer and shows
the dashboard in its own window. Nothing leaves the computer; no internet,
Python, Node or terminal needed.

    python desktop.py            run from source (after `npm run export` in frontend/
                                 and copying frontend/out to backend/web, see build_desktop.py)
    "KatoScan.exe" / .app    the packaged app (tools/build_desktop.py)
    ... --selftest               start, check the model and the pages, exit (used by the builds)

The user's batches (database + photos) live in their own app-data folder,
not in the app, so updating or moving the app keeps them:
    Windows  %LOCALAPPDATA%\\KatoScan
    Mac      ~/Library/Application Support/KatoScan
"""
import multiprocessing
import os
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

APP_NAME = "KatoScan"
OLD_APP_NAMES = ("FEC Combined",)   # the app's earlier name: its data folder is moved over once
PREFERRED_PORT = 8765
HOST = "127.0.0.1"   # this computer only: nothing is reachable from the network


def user_data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    data = base / APP_NAME
    if not data.exists():
        # Updating from "FEC Combined": keep the user's batches by renaming its folder
        for old_name in OLD_APP_NAMES:
            old = base / old_name
            if old.is_dir():
                try:
                    old.rename(data)
                except OSError:
                    return old   # still in use (the old app is open?): use it as it is this time
                break
    return data


def _setup_logging(data: Path) -> Path:
    """A windowed app has no console (sys.stdout is None), which breaks print()
    and uvicorn's logging. Send both to a log file instead; it also helps when
    someone reports a problem."""
    logs = data / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log_file = logs / "app.log"
    if log_file.exists() and log_file.stat().st_size > 5_000_000:
        log_file.replace(logs / "app.old.log")
    if sys.stdout is None or sys.stderr is None or getattr(sys, "frozen", False):
        f = open(log_file, "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = f
    import logging
    logging.basicConfig(level=logging.WARNING, stream=sys.stdout,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    print(f"\n=== {APP_NAME} started {time.strftime('%Y-%m-%d %H:%M:%S')} ===")
    return log_file


def _is_ours(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/health", timeout=1) as r:
            return b'"fec-combined"' in r.read()
    except Exception:
        return False


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((HOST, port))
            return True
        except OSError:
            return False


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


def _start_server(port: int):
    import uvicorn
    from main import app

    # access_log off: one line per request would fill the log file within a batch
    config = uvicorn.Config(app, host=HOST, port=port, log_level="info", log_config=None, access_log=False)
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, name="server", daemon=True).start()
    return server


def _wait_ready(port: int, timeout: float = 120) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if _is_ours(port):
            return True
        time.sleep(0.2)
    return False


LOADING_HTML = """<!doctype html><html><body style="margin:0;height:100vh;display:flex;align-items:center;
justify-content:center;font-family:system-ui,sans-serif;background:#f8fafc;color:#334155">
<div style="text-align:center"><div style="font-size:22px;font-weight:600">KatoScan</div>
<div style="margin-top:8px;font-size:14px;color:#64748b">Starting… loading the egg model</div></div></body></html>"""


class DesktopApi:
    """Called from the page (window.pywebview.api): a native "Save as" for reports,
    because the app's web view does not save browser downloads on every OS."""

    # Everything on this object without a leading "_" is offered to the page.
    # The window must stay private: pywebview would otherwise walk all of its
    # native internals, which floods the log and freezes the app.
    def __init__(self):
        self._window = None
        self._saved: set[str] = set()   # reports saved this session: the only files reveal_file shows

    def save_file(self, name: str, data_b64: str):
        import base64
        import webview

        dialog = getattr(getattr(webview, "FileDialog", None), "SAVE", 30)
        picked = self._window.create_file_dialog(dialog, save_filename=name)
        if not picked:
            return None
        path = picked if isinstance(picked, str) else picked[0]
        Path(path).write_bytes(base64.b64decode(data_b64))
        self._saved.add(str(Path(path).resolve()))
        print(f"[desktop] saved {path}")
        return path

    def reveal_file(self, path: str):
        """Open File Explorer / Finder at a report saved with save_file, the file selected."""
        import subprocess

        p = Path(path).resolve()
        if str(p) not in self._saved or not p.exists():
            return False
        if sys.platform == "win32":
            # explorer wants the comma form as one argument; it exits 1 even when it worked
            subprocess.Popen(f'explorer /select,"{p}"')
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p.parent)])
        return True

    def set_close_warning(self, on: bool):
        """The page turns this on while a checked batch is open but not finished:
        closing the window then asks first (CLOSE_WARNING). Nothing is deleted."""
        if self._window is not None:
            self._window.confirm_close = bool(on)


CLOSE_WARNING = ("You haven't finished this batch, so its photos are still kept.\n\n"
                 "Close the app anyway? Next time, open the batch and click "
                 "\"Finish batch\" when you're done checking.")


def _clear_stale_page_cache(data: Path):
    """After an update, drop the window's cached pages: versions before the
    Cache-Control fix let it keep pages that point at the previous version's
    script files (the page then shows but nothing works). Batches are untouched."""
    import hashlib
    import shutil
    from paths import WEB_DIR

    page = WEB_DIR / "batches" / "index.html"
    if not page.is_file():
        return
    build = hashlib.sha1(page.read_bytes()).hexdigest()[:16]
    marker = data / "webview" / "web-build.txt"
    if marker.is_file() and marker.read_text().strip() == build:
        return
    profile = data / "webview" / "EBWebView" / "Default"   # WebView2 (Windows)
    for name in ("Cache", "Code Cache", "Service Worker"):
        shutil.rmtree(profile / name, ignore_errors=True)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(build)
    print(f"[desktop] new app version {build}: cleared the window's page cache")


def selftest(port: int) -> int:
    """Start the server, run the model on a test image and fetch the pages, then exit."""
    import numpy as np

    server = _start_server(port)
    if not _wait_ready(port):
        print("SELFTEST FAIL: server did not start")
        return 1
    from ml import detector
    img = np.full((3024, 4032, 3), 200, np.uint8)
    detector.predict_images([img])
    for path in ("/", "/batches/", "/batches/view/", "/api/batches"):
        with urllib.request.urlopen(f"http://{HOST}:{port}{path}", timeout=10) as r:
            assert r.status == 200, (path, r.status)
    print(f"SELFTEST OK: model {detector.MODEL_FILE.name} {detector._names}, pages served")
    server.should_exit = True
    return 0


def main() -> int:
    # FEC_DATA_DIR is read by paths.py: the database and photos go there.
    # Set beforehand only for testing; normally the user's app-data folder.
    data = Path(os.environ.get("FEC_DATA_DIR") or user_data_dir())
    data.mkdir(parents=True, exist_ok=True)
    os.environ["FEC_DATA_DIR"] = str(data)
    log_file = _setup_logging(data)
    print(f"[desktop] data folder: {data} | log: {log_file}")

    if "--selftest" in sys.argv:
        return selftest(_free_port())

    # One copy of the server per computer: if the app is already open, this
    # window uses that server instead of starting a second one on the same data.
    port, server = PREFERRED_PORT, None
    if not _is_ours(port):
        if not _port_free(port):
            port = _free_port()
        server = _start_server(port)
    url = f"http://{HOST}:{port}/batches/"

    try:
        import webview
    except Exception as e:  # no window library: use the normal browser instead
        print(f"[desktop] no app window ({e}); opening the browser")
        return _browser_fallback(port, url)

    # only when no other copy of the app is open (its window would be using the cache)
    if server is not None:
        try:
            _clear_stale_page_cache(data)
        except Exception as e:
            print(f"[desktop] could not clear the page cache: {e}")

    api = DesktopApi()
    window = webview.create_window(
        APP_NAME, html=LOADING_HTML, js_api=api,
        width=1440, height=920, min_size=(1000, 650),
    )
    api._window = window
    # Each page load starts without the close warning; an unfinished batch's page turns it on
    window.events.loaded += lambda: setattr(window, "confirm_close", False)

    def load_when_ready():
        if _wait_ready(port):
            window.load_url(url)
        else:
            window.load_html("<p style='font-family:sans-serif;padding:2em'>The app could not start. "
                             f"Please send this file to the person who gave you the app:<br>{log_file}</p>")

    try:
        webview.start(load_when_ready, gui="edgechromium" if sys.platform == "win32" else None,
                      private_mode=False, storage_path=str(data / "webview"),
                      localization={"global.quitConfirmation": CLOSE_WARNING})
    except Exception as e:  # e.g. Windows without the WebView2 runtime
        print(f"[desktop] app window failed ({e}); opening the browser")
        return _browser_fallback(port, url)

    print("[desktop] window closed, stopping")
    if server:
        server.should_exit = True
        time.sleep(0.5)
    os._exit(0)   # also ends any running detection / overlap threads


def _browser_fallback(port: int, url: str) -> int:
    import webbrowser
    if _wait_ready(port):
        webbrowser.open(url)
    print("[desktop] serving in the browser; close this app from the task manager / Activity Monitor to stop")
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    multiprocessing.freeze_support()   # HEIC conversion uses a process pool; child processes start here
    sys.exit(main())
