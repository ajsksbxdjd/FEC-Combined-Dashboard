"""
Write Downloads/combined3_fromG_v2_colab.ipynb from combined3_fromG_colab.ipynb:
the same training run, but step 5b reads lab_dataset_v2.zip (corrected lab
labels, see build_lab_dataset_v2.py) and the lab checks count Trichuris found
and missed on the held-out lab photos.

Run:  python tools\\make_notebook_v2.py
"""
import copy
import json
from pathlib import Path

DL = Path.home() / "Downloads"
SRC = DL / "combined3_fromG_colab.ipynb"
DST = DL / "combined3_fromG_v2_colab.ipynb"

nb = copy.deepcopy(json.load(open(SRC, encoding="utf-8")))
C = nb["cells"]


def get(i):
    return "".join(C[i]["source"])


def put(i, s):
    C[i]["source"] = s.splitlines(keepends=True)


def rep(i, old, new):
    s = get(i)
    assert s.count(old) == 1, (i, old[:60])
    put(i, s.replace(old, new))


put(0, """# Combined 3-class model from G, v2: lab photos with corrected labels (Colab)

**Why v2:** the first run (`combined3_fromG_outputs/best.pt`, in the dashboard now) learned the lab photos from labels that called **every** egg Ascaris. The lab slides do contain Trichuris, so the model learned to call them Ascaris or background: it counts 0 Trichuris on the lab Kato-Katz photos. The lab photos were rechecked twice: egg by egg for the 202 doubtful eggs (`lab_egg_check.html`), then photo by photo for all 432 (`photo_check.html`, 48 photos changed). Result: 197 Trichuris eggs labelled (136 in training photos, 61 held out), 3,393 Ascaris, 9 eggs left "not sure".

**What changed from the first run**
- Section 5b reads **`lab_dataset_v2.zip`**: the same 432 photos and the same train / held-out split, labelled Trichuris / hookworm / Ascaris (class ids 0 / 1 / 2). "Not sure" eggs are painted out of the training photos and ignored when scoring the held-out ones.
- The held-out lab photos now have Trichuris labels, so the lab checks count Trichuris **found and missed** instead of treating every Trichuris box as wrong.
- New run name and output folder, so the first run is kept for comparison.

Everything else is the same: same public dataset and seed, starts from **G's weights**, up to 150 epochs, early stop after 40, imgsz 960, lab training photos repeated 3x.

**Rules, set before training** (at confidence 0.35)

A. Replace the two-model setup only if it:
1. misses no more hookworm eggs on P1.5 `test.record` than G,
2. counts no more Ascaris eggs as hookworm on P1.5 `test.record` than G,
3. puts no more hookworm boxes on the held-out lab photos than G,
4. misses no more Trichuris eggs on P1.5 `test.record` than the Trichuris-only model,
5. misses no more Trichuris eggs on the held-out lab photos than the Trichuris-only model,
6. puts no more wrong Trichuris boxes on the held-out lab photos than the Trichuris-only model.

B. Prefer it over the first run (dashboard now) only if it misses **fewer** Trichuris eggs on the held-out lab photos, and no more hookworm or Trichuris eggs on P1.5 `test.record`.

**Before you run (Colab Pro)**
1. **Runtime -> Change runtime type -> L4** (or A100). Same Google account and Colab Secrets (`KAGGLE_USERNAME`, `KAGGLE_KEY`).
2. Upload **`lab_dataset_v2.zip`** to `MyDrive/FYP/`. Also needed there (already uploaded for the first run): `G_2class_ascaris_best.pt`, `best_trichuris_solo.pt`, `combined3_fromG_outputs/best.pt`.
3. **Runtime -> Run all**. About **8 h on an L4**, less if it stops early. After a disconnect, **Run all** again and it resumes.
4. Results go to `MyDrive/FYP/combined3_fromG_v2_outputs/`.
""")

rep(2, 'SAVE = FYP / "combined3_fromG_outputs"                    # this notebook\'s results',
    'SAVE = FYP / "combined3_fromG_v2_outputs"                 # this notebook\'s results\n'
    'SAVE_FIRST = FYP / "combined3_fromG_outputs"              # first run from G (all lab eggs labelled Ascaris)')
rep(4, 'RUN_NAME = "combined3_fromG_960"',
    'RUN_NAME = "combined3_fromG_v2_960"   # new name: the first run (combined3_fromG_960) is kept')

put(13, """## 5b. Add the lab photos (corrected labels)

Added **after** the public split so the public train / val / test images are exactly the same as before. `lab_dataset_v2.zip` already holds the corrected labels in this model's class ids (0 Trichuris, 1 hookworm, 2 Ascaris), with the earlier review's removals applied and "not sure" eggs painted out of the training photos. Training photos are repeated `LAB_REPEAT` times; `split.csv` test photos go to a separate `lab_test` folder that is never trained on. `unsure.json` lists the "not sure" eggs in the held-out photos; scoring ignores boxes on them.
""")
put(14, """LAB_ZIP, LAB_DIR = FYP / "lab_dataset_v2.zip", Path("/content/lab_v2")
assert LAB_ZIP.exists(), f"Upload lab_dataset_v2.zip to {FYP}"
shutil.rmtree(LAB_DIR, ignore_errors=True)
with zipfile.ZipFile(LAB_ZIP) as z:
    z.extractall(LAB_DIR)
LAB_UNSURE = json.loads((LAB_DIR / "unsure.json").read_text())   # held-out photo -> [[x1, y1, x2, y2] normalized]

for d in ("images", "labels"):
    (OUT / d / "lab_test").mkdir(parents=True, exist_ok=True)

lab = pd.read_csv(LAB_DIR / "split.csv")
counts, n_boxes = Counter(), Counter()
for r in lab.itertuples():
    stem = Path(r.filename).stem
    lbl_file = LAB_DIR / "labels" / f"{stem}.txt"
    lines = [l.strip() for l in lbl_file.read_text().splitlines() if l.strip()] if lbl_file.exists() else []
    assert all(int(l.split()[0]) in (TRICHURIS, HOOKWORM, ASCARIS) for l in lines), f"{r.filename}: unknown class id"
    src = LAB_DIR / "images" / r.filename
    held_out = r.split == "test"
    targets = [("lab_test", f"lab_{stem}")] if held_out else [("train", f"lab_{stem}_r{k}") for k in range(LAB_REPEAT)]
    for split, s in targets:
        shutil.copy2(src, OUT / "images" / split / f"{s}{src.suffix.lower()}")
        (OUT / "labels" / split / f"{s}.txt").write_text("\\n".join(lines), encoding="utf-8")
    part = "lab_test" if held_out else "lab_train"
    counts[part] += 1
    for l in lines:
        n_boxes[(part, CLASS_NAMES[int(l.split()[0])])] += 1

for cache in (OUT / "labels").glob("*.cache"):
    cache.unlink()
print(f"Lab photos: train {counts['lab_train']} (x{LAB_REPEAT}), held out {counts['lab_test']} | "
      f"not-sure eggs ignored in {len(LAB_UNSURE)} held-out photos")
for (part, name), n in sorted(n_boxes.items()):
    print(f"  {part:9s} {name:13s} {n}")
print("train images now:", len(list((OUT / "images" / "train").iterdir())))
""")

put(19, """## 8. Compare with the two-model setup and the first run

Two image sets that none of the models trained on:
- **P1.5 `test.record`** (752 images, Trichuris + hookworm + Ascaris labelled)
- **held-out lab photos** (`lab_test`, 138 photos, Trichuris + Ascaris labelled from the egg check; boxes on "not sure" eggs are ignored)

Each model is scored only on the species it knows, the app's way: one box per egg (class-agnostic NMS), each model at its own training size, a box counts at confidence >= threshold, a hit needs IoU >= 0.5 with a labelled egg of the same species. `confusions` = boxes sitting on an egg of another species (IoU >= 0.3).
""")
rep(20, '''NEW, LABFT, OLD, HW, TR = ("NEW from G", "Run 1 lab fine-tune", "Old combined 3-class",
                           "Hookworm+Ascaris solo", "Trichuris solo")
MODELS = {NEW: best_dst, LABFT: SAVE_LABFT / "best.pt", OLD: SAVE_OLD / "best.pt",
          HW: FYP / HOOKWORM_MODEL_FILE, TR: FYP / TRICHURIS_MODEL_FILE}''',
    '''NEW, FIRST, OLD, HW, TR = ("NEW from G v2", "First from G (dashboard)", "Old combined 3-class",
                           "Hookworm+Ascaris solo", "Trichuris solo")
MODELS = {NEW: best_dst, FIRST: SAVE_FIRST / "best.pt", OLD: SAVE_OLD / "best.pt",
          HW: FYP / HOOKWORM_MODEL_FILE, TR: FYP / TRICHURIS_MODEL_FILE}''')
rep(20, '''        xyxy, conf, cls = r.boxes.xyxy.float().cpu(), r.boxes.conf.float().cpu(), r.boxes.cls.long().cpu()
''', '''        xyxy, conf, cls = r.boxes.xyxy.float().cpu(), r.boxes.conf.float().cpu(), r.boxes.cls.long().cpu()
        unsure = LAB_UNSURE.get(f"{img_path.stem[4:]}{img_path.suffix}") if image_set == "lab held-out" else None
        if unsure and len(xyxy):
            # "not sure" eggs from the egg check: a box on one is neither right nor wrong
            u = torch.tensor(unsure) * torch.tensor([w, h, w, h])
            keep_u = box_iou(xyxy, u).max(dim=1).values < 0.3
            xyxy, conf, cls = xyxy[keep_u], conf[keep_u], cls[keep_u]
''')
rep(20, 'cmp_df.to_csv(SAVE / "compare_fromG.csv", index=False)', 'cmp_df.to_csv(SAVE / "compare_fromG_v2.csv", index=False)')
rep(20, 'conf_df.to_csv(SAVE / "compare_fromG_confusions.csv", index=False)',
    'conf_df.to_csv(SAVE / "compare_fromG_v2_confusions.csv", index=False)')

put(21, """def get(model, image_set, species, col, conf=DECISION_CONF):
    hit = cmp_df[(cmp_df.model == model) & (cmp_df.set == image_set) & (cmp_df.species == species) & (cmp_df.conf == conf)]
    return int(hit[col].iloc[0]) if len(hit) else None


def confused(model, image_set, counted_as, actually, conf=DECISION_CONF):
    hit = conf_df[(conf_df.model == model) & (conf_df.set == image_set) & (conf_df.counted_as == counted_as)
                  & (conf_df.actually == actually) & (conf_df.conf == conf)]
    return int(hit.boxes.sum())


scored = set(cmp_df.model)
lab_tri_eggs = get(NEW, "lab held-out", "trichuris", "eggs") if NEW in scored else None
print(f"Results at conf {DECISION_CONF} (held-out lab photos: {lab_tri_eggs} Trichuris eggs)\\n")
heads = ["P1.5 hw missed", "P1.5 tri missed", "Asc->hw", "lab hw boxes", "lab tri missed", "lab tri wrong", "lab Asc found"]
print(f"{'':26s} " + " ".join(f"{h:>15s}" for h in heads))
for m in [NEW, FIRST, OLD, HW, TR]:
    if m not in scored:
        continue
    cells_ = [get(m, "P1.5 test", "hookworm_egg", "missed"), get(m, "P1.5 test", "trichuris", "missed"),
              confused(m, "P1.5 test", "hookworm_egg", "ascaris_egg") if get(m, "P1.5 test", "hookworm_egg", "missed") is not None else None,
              get(m, "lab held-out", "hookworm_egg", "false_alarms"), get(m, "lab held-out", "trichuris", "missed"),
              get(m, "lab held-out", "trichuris", "false_alarms"), get(m, "lab held-out", "ascaris_egg", "tp")]
    print(f"{m:26s} " + " ".join(f"{'-' if v is None else v:>15}" for v in cells_))

# A. against the two-model setup
checks_a = []
if NEW in scored and HW in scored and TR in scored:
    checks_a = [
        (get(NEW, "P1.5 test", "hookworm_egg", "missed") <= get(HW, "P1.5 test", "hookworm_egg", "missed"),
         f"P1.5 hookworm missed: G {get(HW, 'P1.5 test', 'hookworm_egg', 'missed')}, new {get(NEW, 'P1.5 test', 'hookworm_egg', 'missed')}"),
        (confused(NEW, "P1.5 test", "hookworm_egg", "ascaris_egg") <= confused(HW, "P1.5 test", "hookworm_egg", "ascaris_egg"),
         f"P1.5 Ascaris counted as hookworm: G {confused(HW, 'P1.5 test', 'hookworm_egg', 'ascaris_egg')}, "
         f"new {confused(NEW, 'P1.5 test', 'hookworm_egg', 'ascaris_egg')}"),
        (get(NEW, "lab held-out", "hookworm_egg", "false_alarms") <= get(HW, "lab held-out", "hookworm_egg", "false_alarms"),
         f"hookworm boxes on lab photos: G {get(HW, 'lab held-out', 'hookworm_egg', 'false_alarms')}, new {get(NEW, 'lab held-out', 'hookworm_egg', 'false_alarms')}"),
        (get(NEW, "P1.5 test", "trichuris", "missed") <= get(TR, "P1.5 test", "trichuris", "missed"),
         f"P1.5 Trichuris missed: solo {get(TR, 'P1.5 test', 'trichuris', 'missed')}, new {get(NEW, 'P1.5 test', 'trichuris', 'missed')}"),
        (get(NEW, "lab held-out", "trichuris", "missed") <= get(TR, "lab held-out", "trichuris", "missed"),
         f"lab Trichuris missed (of {lab_tri_eggs}): solo {get(TR, 'lab held-out', 'trichuris', 'missed')}, new {get(NEW, 'lab held-out', 'trichuris', 'missed')}"),
        (get(NEW, "lab held-out", "trichuris", "false_alarms") <= get(TR, "lab held-out", "trichuris", "false_alarms"),
         f"wrong Trichuris boxes on lab photos: solo {get(TR, 'lab held-out', 'trichuris', 'false_alarms')}, new {get(NEW, 'lab held-out', 'trichuris', 'false_alarms')}"),
    ]
print("\\nA. Against the two-model setup:")
for ok, msg in checks_a:
    print("  PASS" if ok else "  FAIL", " ", msg)
pass_a = bool(checks_a) and all(ok for ok, _ in checks_a)

# B. against the first run from G (the dashboard's model now)
checks_b = []
if NEW in scored and FIRST in scored:
    checks_b = [
        (get(NEW, "lab held-out", "trichuris", "missed") < get(FIRST, "lab held-out", "trichuris", "missed"),
         f"lab Trichuris missed (of {lab_tri_eggs}): first run {get(FIRST, 'lab held-out', 'trichuris', 'missed')}, new {get(NEW, 'lab held-out', 'trichuris', 'missed')}"),
        (get(NEW, "P1.5 test", "hookworm_egg", "missed") <= get(FIRST, "P1.5 test", "hookworm_egg", "missed"),
         f"P1.5 hookworm missed: first run {get(FIRST, 'P1.5 test', 'hookworm_egg', 'missed')}, new {get(NEW, 'P1.5 test', 'hookworm_egg', 'missed')}"),
        (get(NEW, "P1.5 test", "trichuris", "missed") <= get(FIRST, "P1.5 test", "trichuris", "missed"),
         f"P1.5 Trichuris missed: first run {get(FIRST, 'P1.5 test', 'trichuris', 'missed')}, new {get(NEW, 'P1.5 test', 'trichuris', 'missed')}"),
    ]
print("\\nB. Against the first run from G (dashboard now):")
for ok, msg in checks_b:
    print("  PASS" if ok else "  FAIL", " ", msg)
pass_b = bool(checks_b) and all(ok for ok, _ in checks_b)

if NEW not in scored:
    print("\\nThe new model could not be scored, see the error above.")
else:
    print("\\nVERDICT A:", "beats the two-model setup" if pass_a else
          ("does not beat the two-model setup on every check" if checks_a else "not checked (baseline files missing)"))
    print("VERDICT B:", "better than the first run: use this one" if pass_b else
          ("not better than the first run on every check" if checks_b else "not checked (first run model missing)"))
    (SAVE / "fromG_v2_decision.json").write_text(json.dumps({
        "pass_vs_two_model_setup": pass_a, "pass_vs_first_run": pass_b,
        "checks_vs_two_model_setup": [{"pass": ok, "check": msg} for ok, msg in checks_a],
        "checks_vs_first_run": [{"pass": ok, "check": msg} for ok, msg in checks_b],
    }, indent=2), encoding="utf-8")
""")

put(26, """## Next steps

1. **Runtime -> Disconnect and delete runtime** so it stops using compute units.
2. Download `combined3_fromG_v2_outputs/best.pt` and the printed table, whatever the verdicts say.
3. Before it goes into the dashboard (`backend/storage/models/combined.pt`), check it on the lab ZIPs with the dashboard's own rules (threshold 0.70, 640 px + 960 px second look), next to the two old models.
""")

for c in C:
    if c["cell_type"] == "code":
        c["outputs"] = []
        c["execution_count"] = None
json.dump(nb, open(DST, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
print("written", DST)
