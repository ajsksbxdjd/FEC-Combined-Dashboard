# Desktop app: status and how to carry on

Goal (2026-12-08): ship KatoScan (called FEC Combined until 2026-12-09) as an offline desktop app that stakeholders download and run on Windows (x64 and ARM) and Macs (Apple Silicon and Intel). No server, no internet.

## Latest build (2026-12-09)

All builds passed on GitHub: Windows (installer + zip), Mac Apple Silicon, Mac Intel, and the combined Mac app (self-tested as both chips).
Run: https://github.com/ajsksbxdjd/FEC-Combined-Dashboard/actions/runs/48121527699 (branch `desktop-app`, commit `b69bb91`: Uninstall fixed on Windows; renamed to KatoScan, Storage panel with Uninstall, folder drop, Mac ZIP fix, Saved-to note, green Finish batch).

1. **Download the files.** Open the run link above while logged in to GitHub, scroll to **Artifacts**, download:
   - `KatoScan-Windows` (zip holding `KatoScan-Setup-Windows.exe` and `KatoScan-Windows.zip`)
   - `KatoScan-Mac` (zip holding `KatoScan-Mac.dmg`)
   Ignore `mac-arm64` / `mac-x86_64`: those are the halves the Mac app was made from. Artifacts are kept until 2027-03-08.
2. **Try the Windows installer** on this laptop: run `KatoScan-Setup-Windows.exe` (SmartScreen: "More info" → "Run anyway"), open it from the Start menu, upload a small batch, close and reopen (the batch must still be there), and download the Excel/CSV report (a "Save as" box should appear; check the file is saved).
3. **Get someone with a Mac to try the dmg** following `docs/INSTALL.md` (the first open needs "Open Anyway" in System Settings → Privacy & Security). This is the only thing no one has tried on a real Mac yet.
4. **Then give stakeholders** the installer / dmg plus `docs/INSTALL.md`. For a numbered release, push a tag (`git tag v1.0.0; git push origin v1.0.0`): GitHub then builds again and makes a draft Release page with the three files attached.
5. Optional: merge `desktop-app` into `main` when you're happy (the dev dashboard keeps working; see README).

Note: an app started from inside the Claude app saves its data in Claude's own folder (`%LOCALAPPDATA%\Packages\Claude_...\LocalCache\Local\KatoScan`), not the real one. Always test by double-clicking it yourself.

## Latest changes (2026-12-09)

- **Renamed to KatoScan** (window, installers, Mac app, reports, guide). Repo name and internal ids are unchanged: `fec.db`, health id `fec-combined`, Inno `AppId`, Mac bundle id. Upgrading from FEC Combined: the app renames the old data folder on first start (`desktop.py` `OLD_APP_NAMES`); the Windows installer has the same AppId, so it updates the old install and removes the old folder and shortcuts (`[InstallDelete]`). On a Mac the old app has to be dragged to the Bin by hand.
- **Storage** (main page, desktop only): the data folder path, buttons that open it in Explorer/Finder, and the space each batch's photos take. A finished batch shows *Deleted* (its folder is checked). Also **Uninstall the app** there: it deletes the data, then runs the Inno uninstaller silently (Windows) or moves the app to the Trash (Mac). Backend: `backend/routers/app_info.py`.
- **Uploads:** you can drop folders (they are walked), ZIPs and photos without an extension are recognised by their content (Mac Safari unzips downloads by itself), and *Clear and choose again* is a red button.
- **Finish batch** is a big green button; unfinished batches get a yellow bar on the main page; "Leave for now" is a real button. Finishing checks that the folder is really gone and returns an error if it isn't.
- **Reports:** after *Save as*, a note shows where the file went, with *Show in Explorer/Finder*. Batch names with non-ASCII characters (e.g. "–") used to make the download fail (header encoding); fixed.
- **Fewer hover hints**, only on unclear badges and icons (`frontend/components/Tip.tsx`); Mark reviewed removed; Hookworm/Trichuris capitalized; amber boxes are called yellow.
- Inno uninstall (from Settings) asks whether to delete the batches folder too.
- **Uninstall fix (b69bb91):** the first build's Uninstall did nothing on Windows: the cleanup .cmd was written with `write_text`, which made every line end in `
`, and cmd started from the console-less app then ran nothing. Now written as bytes, run hidden from the temp folder. Tested with dummy folders from a windowed parent; the silent Inno uninstaller step still needs a try with the real installer.
- Not yet tried on real machines: folder drop and Uninstall in the Mac app, Uninstall in the Windows app, the Saved-to note with a real Save dialog, the rename upgrade path.

## Earlier changes (2026-12-08, afternoon)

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
