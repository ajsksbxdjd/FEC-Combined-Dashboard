# KatoScan — Hookworm & Trichuris Egg Count

(Earlier called FEC Combined; the repository keeps that name.)

A full-stack web application for automated **hookworm** and **Trichuris** (whipworm) egg detection and counting in Kato-Katz microscopy images. It works like FEC Analyser, but every egg is labelled by type, and each type gets its own count, EPG and WHO infection intensity.

---

## What it does

- **Two egg types, one model**: `backend/storage/models/combined.onnx` (exported from `combined.pt` = `combined3_fromG_v2_outputs/best.pt` by `tools/export_onnx.py`, run with ONNX Runtime, no PyTorch; YOLOv8n, classes trichuris / hookworm_egg / ascaris_egg) runs on every image at 640 px, then again at 960 px (its training resolution) only on images with a box, the same way FEC Analyser runs its model. Ascaris eggs are recognised but never counted.
  - v2 was retrained on lab photos whose labels were checked egg by egg and photo by photo (`tools/build_lab_dataset_v2.py`). The first combined model (v1) learned from labels that called every lab egg Ascaris and counted 0 Trichuris on lab slides. On the 138 held-out lab photos at the dashboard's 0.70 threshold, v2 counts 55 of 61 Trichuris eggs (1 wrong). v1 counted 0 and the old two models counted 27. Hookworm on the P1.5 test is unchanged: 375 of 385 eggs counted with v2, 374 with v1.
  - The combined model replaced the two-model setup (`hookworm.pt` at 640 px + a 960 px second check, and `trichuris.pt` at 960 px) on 2026-11-29. Only `combined.pt` is in the repository; the older model files are kept outside it.
  - Swap the file to change models; any model with a class named like `hookworm` / `trichuris` works.
- **Separate results per egg type**: the dashboard has a Hookworm panel and a Trichuris panel, each with egg count, EPG (eggs × the kit's multiplier: 24 by default for the 41.7 mg Kato-Katz template, set per batch on upload and changeable on the results page) and WHO intensity on its own scale:

  | Egg type | Light | Moderate | Heavy |
  |---|---|---|---|
  | Hookworm | 1–1,999 EPG | 2,000–3,999 | ≥ 4,000 |
  | Trichuris | 1–999 EPG | 1,000–9,999 | ≥ 10,000 |

- **Adjustable confidence threshold**: boxes below the threshold are flagged "needs review" and float to the top of the image list; changing the threshold re-buckets everything instantly without re-running inference
- **Per-box review workflow**: confirm or remove a box, or relabel it as the other egg type ("It's trichuris" / "It's hookworm"). Add missed eggs by drawing a box and picking its type.
- **Overlap check**: the same egg photographed in two overlapping images is counted once (a hookworm egg is never matched with a trichuris egg)
- **CSV export**: count, EPG and intensity for each egg type, plus per-image hookworm / trichuris counts
- **Inline batch renaming**: click any batch name to rename it in place

> Runs on ports **8001** (API) and **3001** (web), so it can run next to FEC Analyser (8000 / 3000).

---

## Tech stack

| Layer | Technology |
|---|---|
| Backend API | FastAPI 0.115, Uvicorn, Python 3.10+ |
| Database | SQLite via SQLAlchemy 2.0 |
| ML inference | YOLOv8n `combined.onnx` (trichuris + hookworm + Ascaris) on ONNX Runtime, CPU |
| Desktop app | pywebview window + PyInstaller (Windows .exe / installer, Mac .app / .dmg) |
| Frontend | Next.js 15, React 19, TypeScript |
| Styling | Tailwind CSS v4, lucide-react |

---

## Project structure

```
FEC-Combined-Dashboard/
├── backend/
│   ├── main.py              # FastAPI app entry point
│   ├── models.py            # SQLAlchemy ORM models
│   ├── schemas.py           # Pydantic request/response schemas
│   ├── database.py          # DB session + idempotent migrations
│   ├── scoring.py           # Shared detection acceptance logic
│   ├── live.py              # Runs the model on each upload group as it arrives
│   ├── dedup.py             # Overlap check: same egg in two photos counted once
│   ├── imaging.py           # Upload checks, HEIC -> JPEG, thumbnails
│   ├── requirements.txt
│   ├── routers/
│   │   ├── batches.py       # Batch CRUD, uploads, image list, summary, threshold
│   │   ├── detections.py    # Add, confirm, delete detections
│   │   ├── images.py        # Image detail, toggle reviewed flag
│   │   ├── inference.py     # Run YOLOv8 inference on a chunk; /run-inference finishes a batch
│   │   ├── overlaps.py      # Accept / reject an overlap match
│   │   └── reports.py       # CSV / Excel export
│   ├── ml/
│   │   ├── detector.py      # YOLOv8 model loader + batch inference
│   │   └── overlap.py       # Photo-to-photo matching for the overlap check
│   └── storage/
│       ├── models/
│       │   ├── combined.onnx # the model the app runs (v2): trichuris + hookworm + Ascaris, 640 px + 960 px second look
│       │   └── combined.pt   # the same model for PyTorch (source for tools/export_onnx.py)
│       ├── uploads/         # uploaded images (created automatically, not in git)
│       └── ...              # fec.db, the SQLite database, is in backend/ (created automatically, not in git)
├── tools/                   # Scripts used to recheck the lab labels and build the v2 training notebook (not needed to run the app)
└── frontend/
    ├── app/
    │   ├── layout.tsx        # Root layout (Navbar, Inter font)
    │   └── batches/
    │       ├── page.tsx      # Workspace: upload + recent analyses
    │       └── view/
    │           └── page.tsx  # Dashboard + review annotator (/batches/view?id=N)
    ├── components/
    │   ├── ImageAnnotator.tsx  # CSS overlay annotator
    │   ├── ChecklistPanel.tsx  # Image list sidebar
    │   ├── BatchUpload.tsx     # Upload form with progress
    │   ├── InlineEdit.tsx      # Inline rename component
    │   └── Navbar.tsx
    └── lib/
        ├── api.ts            # All API calls
        └── types.ts          # TypeScript interfaces
```

---

## First-time setup

Do this **once** after cloning. You will not need to repeat these steps every time you run the app.

### Prerequisites

Make sure you have these installed before starting:

- **Python 3.10 or newer** — https://www.python.org/downloads/
- **Node.js 18 or newer** — https://nodejs.org/
- **Git** — https://git-scm.com/

---

### Quick start (Windows, PowerShell)

The same steps as sections 1–3 below, in one place. Run from the folder you want the project in:

```powershell
git clone https://github.com/ajsksbxdjd/FEC-Combined-Dashboard.git
cd FEC-Combined-Dashboard\backend
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd ..\frontend
npm install
```

Then start it as in [Running the app](#running-the-app-every-time): `uvicorn main:app --host 0.0.0.0 --port 8001` in `backend` (venv active) and `npm run dev` in `frontend`, and open http://localhost:3001.

The model (`backend/storage/models/combined.onnx`, 12 MB) comes with the clone. The database and the uploads folder are created the first time the backend starts, so a fresh clone starts with no batches.

---

### 1. Clone the repository

```bash
git clone https://github.com/ajsksbxdjd/FEC-Combined-Dashboard.git
cd FEC-Combined-Dashboard
```

> If the repository is private, the owner has to add you first (GitHub → the repository → **Settings → Collaborators**), and Git will ask you to sign in to GitHub.

---

### 2. Backend — create the virtual environment

A virtual environment keeps the Python packages for this project separate from everything else on your machine. You only create it once.

```bash
cd backend
```

**Create the venv:**

```bash
# Windows
python -m venv venv

# Mac / Linux
python3 -m venv venv
```

**Activate it:**

```bash
# Windows — Command Prompt
venv\Scripts\activate

# Windows — PowerShell
venv\Scripts\Activate.ps1

# Mac / Linux
source venv/bin/activate
```

You'll know it worked when `(venv)` appears at the start of your terminal prompt.

**Install all Python packages:**

```bash
pip install -r requirements.txt
```

> This installs FastAPI, Uvicorn, SQLAlchemy, ONNX Runtime, OpenCV, Pillow, and everything else the backend needs (no PyTorch: about 150 MB). You will not need to run this again unless `requirements.txt` changes. An environment made for the old PyTorch version (e.g. FEC Analyser's) no longer works: it has no `onnxruntime`.

---

### 3. Frontend — install JavaScript packages

Open a **second terminal** (or navigate back to the project root):

```bash
cd frontend
npm install
```

> This installs Next.js, React, Tailwind CSS, lucide-react, and all other dependencies into a `node_modules` folder. Takes a couple of minutes once. After this you do **not** need to run `npm install` again unless `package.json` changes (e.g. after a `git pull` that adds new packages).

---

## Running the app (every time)

You need **two terminals** running simultaneously — one for the backend API, one for the frontend dev server.

### Terminal 1 — Backend

```bash
cd backend

# Activate the virtual environment (required every new terminal session):
# Windows:   venv\Scripts\activate
# Mac/Linux: source venv/bin/activate

uvicorn main:app --host 0.0.0.0 --port 8001 --reload
```

The API will be running at **http://localhost:8001**

> `--reload` auto-restarts when you change a Python file — useful during development.  
> `--host 0.0.0.0` lets other devices on the same Wi-Fi reach the app (handy for demos).

---

### Terminal 2 — Frontend

```bash
cd frontend
npm run dev
```

The app will be available at **http://localhost:3001**

---

Open **http://localhost:3001** in your browser. Both terminals must stay running while you use the app.

---

## Running for UAT

Testers use the dashboard on this computer, at http://localhost:3001. You need **two terminals**.

### Terminal 1 — Backend (without `--reload`)

```bash
cd backend
venv\Scripts\activate
uvicorn main:app --host 0.0.0.0 --port 8001
```

> Leave out `--reload` for UAT. It restarts the server whenever a Python file changes, and a restart in the middle of a session drops uploads in progress and running detection / overlap checks.

### Terminal 2 — Frontend

```bash
cd frontend
npm run dev
```

Open **http://localhost:3001** once yourself so the pages are compiled before testers start.

### Things to know

- **Keep the computer on, plugged in and awake** (turn sleep off), and both terminals open.
- **Limits:** up to **500 images per batch** and **50 MB per image**; larger uploads are refused with a message.
- **On this computer (or the same Wi-Fi) uploads are one request with the original photos.** Opened from another computer over the internet (e.g. a server's address), the browser shrinks the photos and sends them in groups of up to 40 MB through the page's own address, so the server can start on each group while the rest uploads. A single file over 100 MB (only a ZIP the browser can't open) can't be sent that way; unzip it first.
- **Photos are processed while the batch is still uploading** (`backend/live.py`). The first upload request starts a worker for the batch that runs the model on each group of photos as it arrives and prepares the overlap check (each photo is matched against every earlier one). The matching runs in its own thread, but only while no batch's model is running (between upload groups, or after the last one), so they never fight over the CPU, even when a new batch starts while the previous one's overlap check is still going. When the upload ends only the last group is left. On this laptop (localhost, one request, original photos) the 432-photo ZIP went from 7.7 min to 5.9 min with matching in its own thread (detection + matching 380 s -> 299 s), with identical boxes, overlaps and duplicates. With the one combined model it takes 3.5 min (models 107 s instead of 246 s; the overlap matching, 159 s, is now the slowest part). The batch is marked done (the dashboard opens) as soon as the models finish, like FEC Analyser; the overlap check then finishes in the background (blue bar). Part 1 lab ZIP (216 photos, 922 MB) on this laptop, 640 px + 960 px second opinion, matching only while the model is idle: dashboard opens 20-28 s after the upload (FEC Analyser: 28 s); with matching running alongside the model it was 31-55 s. Replaying the 1.5 GB Kato-Katz run over a 5.5 Mbps connection (then through a Cloudflare tunnel, since removed): before, 5:40 upload + 2:31 detection + 2:19 overlap check = 10:31; now detection was done as the upload finished and the overlap check 2 s later, about 5:40 in all. Results are identical to processing at the end (all 432 photos' boxes, the same 397 overlaps and 65 duplicates). If the server restarts mid-upload, the next request carries on with the photos not processed yet.
- **Photos are shrunk in the browser when the app is opened from another computer** (always, in that case). Each photo, including the ones inside a ZIP, is resized to 2048 px on its long side and saved as JPEG at quality 85 before sending, so there is much less to upload: the 1.5 GB Kato-Katz ZIP goes up as about 234 MB (384 MB before HEIC shrinking was added). HEIC (iPhone) photos are shrunk too: Chrome can't open HEIC, so the page downloads a HEIC decoder (heic-to, libheif in WebAssembly, ~7 MB, LGPL-3.0) the first time one is in the upload; its pixels match the server's to within 0.3 of 255, and on the ZIP's 123 HEICs (217 MB -> 67 MB) trichuris counted went 37 -> 39 before the overlap check (a few boxes near 70 % moved between counted and review; one counted box was not found again). Uploads on this laptop or the same Wi-Fi always send the originals. Same egg counts: on that ZIP the models counted 121 trichuris eggs with or without shrinking (90 vs 92 after the overlap check); on 200 hookworm photos hookworm stayed at 39. Colour conversion is turned off on purpose (see `frontend/lib/shrink.ts`): converting the phones' colour profile cost about 6 % of counted eggs.

---

## How to use

1. **Create a batch** — on the workspace, enter a sample label, drop in JPG / PNG / HEIC (iPhone) images or a ZIP archive, and click **Start analysis**. HEIC photos are converted to JPG on upload.
2. **Wait for inference** — a live progress bar and elapsed timer show how many images have been processed; the dashboard opens automatically when done
3. **Review detections** — each box is labelled with its egg type and confidence, e.g. `Hookworm 92%` or `Trichuris 88%`
   - **Green boxes** = accepted hookworm egg; **cyan boxes** = accepted trichuris egg
   - **Amber boxes** = needs review (confidence below threshold, unconfirmed)
   - **Amber "· Ascaris?" boxes** = above the threshold, but the model also sees the egg as *Ascaris* (≥ 25%), so it is never auto-counted
   - **Amber "· Trichuris?" / "· Hookworm?" boxes** = above the threshold, but the model also scores the egg ≥ 25% as the other egg type. Confirm it, or click **It's trichuris / It's hookworm** to relabel it
   - **Amber "· check" boxes** = found at the dashboard's speed setting (640 px), but not confirmed when the model looks again at 960 px (its training resolution)
   - **Blue boxes** = manually drawn (the label shows the egg type)
   - Images with amber boxes appear at the top of the sidebar; each image shows `HW` (hookworm) and `TT` (trichuris) counts
   - Click a box → **Confirm**, **It's trichuris / It's hookworm** (relabel: it then counts as that type), or **Remove**
4. **Add a box** — toggle **Add box** mode, pick **Hookworm** or **Trichuris** next to it, then drag a rectangle over an egg the model missed; it is counted immediately at 100% confidence
5. **Adjust threshold** — use the threshold input (top toolbar) to tighten or loosen acceptance (one threshold for both egg types). Counts, EPGs and the review list update instantly — no re-inference needed
6. **Mark reviewed** — once you are satisfied with an image, click **Mark reviewed** to move it to the Reviewed section in the sidebar
7. **Export** — click **↓ CSV** to download a spreadsheet with eggs, EPG and WHO intensity for each egg type, per-image hookworm / trichuris counts, and the confidence threshold used

---

## Performance settings

The model runs on the CPU with ONNX Runtime, on every kind of laptop (Windows x64 / ARM, Apple Silicon and Intel Macs). It gives the same boxes as the PyTorch model (checked on 920 photos with `tools/compare_onnx.py`) and is about 1.5x faster on CPU.

To tune performance, edit `backend/ml/detector.py`:
- `BATCH_SIZE` — images decoded and processed per chunk (8)
- `MODEL_BATCH` — images per forward pass (4)
- `IMG_SIZE` — first-pass resolution (default 640; photos with a box are checked again at `SECOND_OPINION_SIZE`, 960)

To use a newly trained model: put its `best.pt` in as `backend/storage/models/combined.pt`, run `tools/export_onnx.py` (instructions inside; it needs its own environment with Ultralytics), then check it with `tools/compare_onnx.py`.

---

## Desktop app (offline, for stakeholders)

The same dashboard as an app people install on their own laptop: its own window, no internet, server, Python, Node or terminal. Stakeholders follow [docs/INSTALL.md](docs/INSTALL.md). Their batches are saved in their own app-data folder (`%LOCALAPPDATA%\KatoScan` / `~/Library/Application Support/KatoScan`). Status and next steps: [docs/DESKTOP_APP_STATUS.md](docs/DESKTOP_APP_STATUS.md).

**Build it for every system (recommended):** push to GitHub, then **Actions → Desktop app → Run workflow** (or push a tag like `v1.0.0` for a draft Release). It builds and self-tests:
- `KatoScan-Setup-Windows.exe` and `KatoScan-Windows.zip`: Windows (x64; ARM laptops run it through Windows' emulation)
- `KatoScan-Mac.dmg`: one app for Apple Silicon and Intel Macs

**Build it on this computer** (only for this computer's system):

```powershell
cd backend; py -3.12 -m venv venv; venv\Scripts\pip install -r requirements-desktop.txt; cd ..
backendenv\Scripts\python toolsuild_desktop.py
```

The result is `backend/dist/KatoScan-Windows.zip` (about 100 MB). To try the app without packaging: `cd frontend; npm run export`, then `backendenv\Scripts\python backend\desktop.py`.

The apps are not code-signed (that needs paid Apple / Windows certificates), so Windows and macOS ask once before the first start; `docs/INSTALL.md` shows what to click.

---

## Common issues

| Problem | Fix |
|---|---|
| `Model not found at ...combined.onnx` | The clone is incomplete: check that `backend/storage/models/combined.onnx` exists (12 MB); if not, `git pull` again |
| Port 8001 or 3001 already in use | Another copy is still running: close its terminal, or stop it with Ctrl+C |
| `ModuleNotFoundError` when starting backend | Virtual environment not activated — run `venv\Scripts\activate` (Windows) or `source venv/bin/activate` (Mac/Linux) before `uvicorn` |
| Frontend shows network errors | Make sure the backend is running on port 8001 before opening the browser |
| `npm run dev` fails immediately | Run `npm install` inside the `frontend/` folder first |
| Images don't appear after upload | Check that `backend/storage/uploads/` exists and the backend terminal shows no file-permission errors |
| PowerShell blocks venv activation | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then retry |

---

## Datasets and credits

The combined model was trained on images from the **AI4NTD P1.5** and **AI4NTD P3.0** datasets, published on Kaggle by **peterkward**, plus the team's own lab Kato-Katz photos. It started from the team's hookworm + Ascaris model. Thanks to the dataset authors for making them available.
