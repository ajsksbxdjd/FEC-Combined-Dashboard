# Desktop app: status and how to carry on

Goal (2026-12-08): ship FEC Combined as an offline desktop app that stakeholders download and run on Windows (x64 and ARM) and Macs (Apple Silicon and Intel). No server, no internet.

## When you wake up (2026-12-08)

All builds passed on GitHub: Windows, Mac Apple Silicon, Mac Intel, and the combined Mac app (self-tested as both chips).
Run: https://github.com/ajsksbxdjd/FEC-Combined-Dashboard/actions/runs/48075455537 (branch `desktop-app`, commit `3d31c43`: Mac launcher built for both chips (no Rosetta prompt), photos deleted after checking, screenshot welcome guide, stale-page fix, Node 24 actions, Finish dialog above the photo toolbar, Mark reviewed dropped from the guide).

1. **Download the files.** Open the run link above while logged in to GitHub, scroll to **Artifacts**, download:
   - `FEC-Combined-Windows` (zip holding `FEC-Combined-Setup-Windows.exe` and `FEC-Combined-Windows.zip`)
   - `FEC-Combined-Mac` (zip holding `FEC-Combined-Mac.dmg`)
   Ignore `mac-arm64` / `mac-x86_64`: those are the halves the Mac app was made from. Artifacts are kept until 2027-03-07.
2. **Try the Windows installer** on this laptop: run `FEC-Combined-Setup-Windows.exe` (SmartScreen: "More info" → "Run anyway"), open it from the Start menu, upload a small batch, close and reopen (the batch must still be there), and download the Excel/CSV report (a "Save as" box should appear; check the file is saved).
3. **Get someone with a Mac to try the dmg** following `docs/INSTALL.md` (the first open needs "Open Anyway" in System Settings → Privacy & Security). This is the only thing no one has tried on a real Mac yet.
4. **Then give stakeholders** the installer / dmg plus `docs/INSTALL.md`. For a numbered release, push a tag (`git tag v1.0.0; git push origin v1.0.0`): GitHub then builds again and makes a draft Release page with the three files attached.
5. Optional: merge `desktop-app` into `main` when you're happy (the dev dashboard keeps working; see README).

Note: an app started from inside the Claude app saves its data in Claude's own folder (`%LOCALAPPDATA%\Packages\Claude_...\LocalCache\Local\FEC Combined`), not the real one. Always test by double-clicking it yourself.

## Latest changes (2026-12-08, afternoon)

- **Photos are not kept** (stakeholder choice "B"): when a batch is checked, *Finish batch* (or leaving the batch, which asks first) deletes its photos; counts, EPG and the Excel/CSV report stay. The batch list shows *Not finished* / *Finished*. Closing the window on an unfinished batch asks first and deletes nothing. Backend: `POST /api/batches/{id}/finish`, `batches.photos_deleted`. Only in the desktop app; the dev dashboard keeps photos.
- **Welcome guide** on first start (and *How it works* button): `frontend/components/WelcomeGuide.tsx`, with screenshots of the app marked in red (`frontend/public/guide/`). To redo the screenshots after a UI change: run the backend with a test batch on port 8790, then `tools/guide_screenshots/capture.py <photos.zip>` and `annotate.py frontend/public/guide` (needs `pip install playwright`; uses Edge).
- **Stale page after an update** fixed (`Cache-Control` in `backend/main.py`, cache clear in `backend/desktop.py`).
- Tested in the browser and a real app window (leave prompt, keep checking, finish → photos deleted, reports still download, close warning on/off). Not yet tried from the installer.
- To do: build from the latest commit (GitHub run on push), replace the Drive files, update the Word install guide (photos part).

## Done and tested

| Piece | Where | Tested |
|---|---|---|
| Model runs with ONNX Runtime instead of PyTorch | `backend/ml/detector.py`, `backend/storage/models/combined.onnx` (from `tools/export_onnx.py`) | `tools/compare_onnx.py` on 920 photos (part 1, part 2, P1.5 hookworm test): **identical counts, 0 photos different**, max confidence difference 0.00001; 1.5–1.7x faster |
| User data in the user's own folder | `backend/paths.py` (`FEC_DATA_DIR`) | from source and packaged |
| Web pages exported as static files, served by the backend (no Node at run time) | `frontend/next.config.ts` (`npm run export`), `backend/main.py` | batch page moved to `/batches/view?id=N`; checked in a browser |
| App window + launcher, "Save as" for reports, log file | `backend/desktop.py` | part 1 ZIP in the app (2026-12-08): 216 photos, detection done 24 s after upload, 271 overlap pairs / 58 duplicates (same as the dev dashboard); page can reach the Save-as bridge |
| Windows build | `backend/fec_desktop.spec`, `tools/build_desktop.py` | built + self-tested locally and on GitHub |
| Windows installer | `installer/windows.iss` (Inno Setup) | built on GitHub; not yet installed on a laptop |
| Mac app for both chips | `installer/make_universal_mac.sh` | built on GitHub, self-tested as Apple Silicon and as Intel (Rosetta); first real-Mac test (Apple Silicon, 2026-12-08) asked to install Rosetta because the launcher was a shell script; now a small program built for both chips (`installer/mac_launcher.c`) |
| GitHub build | `.github/workflows/desktop.yml` | runs on every push to `desktop-app` and on `v*` tags; uses `macos-15` (GitHub retired `macos-14`) |
| App icon | `tools/make_icons.py` → `backend/assets/` | |
| Stakeholder install guide | `docs/INSTALL.md` | |

## Still to check by hand

- The Excel / CSV "Save as" dialog actually saving a file.
- Drag-and-drop of photos onto the app window.
- The installer on another Windows laptop (ideally an ARM one) and the dmg on a real Mac.
- Optional clean-up: each batch writes overlap-check debug files (`overlap_debug/`, `overlap_debug_report.json`) into its folder; could be switched off in the app.

## Commands

```powershell
# app environment (once)
cd backend; py -3.12 -m venv venv; venv\Scripts\pip install -r requirements-desktop.txt; cd ..
# try the app from source (needs: cd frontend; npm run export)
backend\venv\Scripts\python backend\desktop.py
# build the Windows app + self-test locally
backend\venv\Scripts\python tools\build_desktop.py
```
