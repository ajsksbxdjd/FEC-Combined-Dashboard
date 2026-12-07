# Desktop app: status and how to carry on

Goal (2026-12-08): ship FEC Combined as an offline desktop app that stakeholders download and run on Windows (x64 and ARM) and Macs (Apple Silicon and Intel). No server, no internet.

## Done and tested (on the Windows laptop)

| Piece | Where | Tested |
|---|---|---|
| Model runs with ONNX Runtime instead of PyTorch | `backend/ml/detector.py`, `backend/storage/models/combined.onnx` (from `tools/export_onnx.py`) | `tools/compare_onnx.py` on 920 photos (part 1, part 2, P1.5 hookworm test): **identical counts, 0 photos different**, max confidence difference 0.00001; 1.5–1.7x faster |
| User data in the user's own folder | `backend/paths.py` (`FEC_DATA_DIR`) | from source and packaged |
| Web pages exported as static files, served by the backend (no Node at run time) | `frontend/next.config.ts` (`npm run export`), `backend/main.py` | batch page moved to `/batches/view?id=N`; checked in a browser |
| App window + launcher, "Save as" for reports, log file | `backend/desktop.py` | window opens and loads; part 1 ZIP: detection done 26 s after upload, overlap check 271 pairs (same as before) |
| Windows build | `backend/fec_desktop.spec`, `tools/build_desktop.py` → `backend/dist/FEC-Combined-Windows.zip` (~99 MB) | built and self-tested on this laptop |
| App icon | `tools/make_icons.py` → `backend/assets/` | |
| Stakeholder install guide | `docs/INSTALL.md` | |

## Written but NOT yet run

- `.github/workflows/desktop.yml`: builds the Windows installer + zip and the Mac app (Apple Silicon + Intel combined into one `.dmg` by `installer/make_universal_mac.sh`), each with a self-test. Needs the code pushed to GitHub, then Actions → "Desktop app" → Run workflow.
- `installer/windows.iss`: Windows installer (Inno Setup), built by the workflow.

## Still to do

1. Push, run the workflow, fix anything the Mac / installer jobs report.
2. Try the Mac `.dmg` on a real Mac (the "Open Anyway" step in `docs/INSTALL.md`) and the Windows installer on another laptop.
3. Manually check in the app window: drag-and-drop of photos, and the Excel / CSV "Save as" dialog.
4. README: running from source now needs `backend/venv` from `requirements.txt` (onnxruntime, no torch); the old fec-analyser venv no longer works.

## Commands

```powershell
# app environment (once)
cd backend; py -3.12 -m venv venv; venv\Scripts\pip install -r requirements-desktop.txt; cd ..
# try the app from source (needs: cd frontend; npm run export)
backend\venv\Scripts\python backend\desktop.py
# build the Windows app + self-test
backend\venv\Scripts\python tools\build_desktop.py
```
