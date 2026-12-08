import os
import shutil
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from database import get_db
from imaging import HEIC_EXTS, HEIC_SUPPORTED, check_and_thumb, convert_heic, thumb_path
from models import Batch, Detection, Image, ImageOverlap
from scoring import (
    SPECIES,
    SPECIES_LABEL,
    WHO_BANDS,
    count_by_species,
    epg_of,
    factor_of,
    is_duplicate as _is_duplicate,
    review_by_species,
    severity as _severity,
    threshold_of as _threshold_of_val,
)
from schemas import (
    BatchCreate,
    EpgFactorUpdate,
    BatchDetail,
    BatchListRow,
    BatchOut,
    BatchRename,
    DedupJobOut,
    ImageListRow,
    SummaryImageRow,
    SpeciesSummary,
    SummaryOut,
    ThresholdUpdate,
    UploadOut,
)

router = APIRouter(prefix="/api/batches", tags=["batches"])

from paths import STORAGE_ROOT
ALLOWED_EXTS = {".jpg", ".jpeg", ".png"} | HEIC_EXTS  # HEIC is converted to JPEG on upload
MAX_FILE_SIZE = 50 * 1024 * 1024  # 50 MB per image
MAX_IMAGES = 500  # per batch; keep in sync with MAX_IMAGES in frontend/components/BatchUpload.tsx


# ── helpers ──────────────────────────────────────────────────────────────────

def _upload_dir(batch_id: int) -> Path:
    return STORAGE_ROOT / "uploads" / str(batch_id)


# Reasons shown to the user for files that were not added to the batch
SKIP_TYPE = "unsupported file type"
SKIP_SIZE = "larger than 50 MB"
SKIP_CORRUPT = "corrupted or unreadable image"
SKIP_UNSAFE = "unsafe path in ZIP"
SKIP_BAD_ZIP = "corrupted or unreadable ZIP file"
SKIP_NO_HEIC = "HEIC not supported on this server (pip install pillow-heif)"

_WORKERS = max(1, min(8, (os.cpu_count() or 2) - 1))
_COPY_BUF = 1024 * 1024

# OS clutter that ZIP tools add (macOS resource forks, Windows thumbnails).
# Ignored without a warning — they are not files the user chose to upload.
_ZIP_JUNK_DIRS = {"__MACOSX"}
_ZIP_JUNK_FILES = {".ds_store", "thumbs.db", "desktop.ini"}


def _is_zip_junk(member_name: str) -> bool:
    parts = Path(member_name.replace("\\", "/")).parts
    return (
        any(p in _ZIP_JUNK_DIRS for p in parts)
        or Path(member_name).name.lower() in _ZIP_JUNK_FILES
        or Path(member_name).name.startswith("._")
    )


def _is_unsafe_zip_path(member_name: str) -> bool:
    """Absolute paths or '..' segments — a ZIP trying to write outside its folder."""
    name = member_name.replace("\\", "/")
    return name.startswith("/") or (len(name) > 1 and name[1] == ":") or ".." in name.split("/")


def _unique_path(dest_dir: Path, name: str, taken: set[str]) -> Path:
    """
    A path in dest_dir that no other image of this batch uses: 'IMG_0001.jpg',
    else 'IMG_0001_2.jpg', 'IMG_0001_3.jpg', ...

    Two files with the same name (same name in two ZIP folders, or in two
    upload groups) would otherwise overwrite each other on disk while
    both get an Image row — one image inferred twice, its eggs counted twice.

    `taken` holds lowercase names already used by this batch (DB rows + this
    request); the chosen name is added to it. The on-disk check also catches
    files left from earlier uploads. Lowercase because Windows paths ignore case.
    """
    stem, suffix = Path(name).stem, Path(name).suffix
    candidate, n = name, 1
    while candidate.lower() in taken or (dest_dir / candidate).exists():
        n += 1
        candidate = f"{stem}_{n}{suffix}"
    taken.add(candidate.lower())
    return dest_dir / candidate


def _inside_dir(path: Path, dest_dir: Path) -> bool:
    """Path traversal guard: the final file must sit directly in dest_dir."""
    return path.resolve().parent == dest_dir.resolve()


@dataclass
class _Staged:
    """A file written to the batch folder but not yet checked."""
    display: str              # name shown to the user (ZIP members: their path in the ZIP)
    target: Path              # final image path in the batch folder
    heic_src: Path | None = None  # raw HEIC still to be converted into target (.jpg)

    def remove(self, taken: set[str]) -> None:
        for p in (self.target, thumb_path(self.target), self.heic_src):
            if p is not None:
                p.unlink(missing_ok=True)
        taken.discard(self.target.name.lower())


# First bytes of each photo type, for files whose name has no (or a wrong)
# extension: macOS can hide or drop it, and microscope software often writes
# names like "..._X004_Y013_Z5263" with none at all.
_HEIC_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}


def _sniff_image_ext(head: bytes) -> str:
    """'.jpg' / '.png' / '.heic' from a file's first 16 bytes, or '' if it is none of them."""
    if head.startswith(bytes.fromhex("ffd8ff")):
        return ".jpg"
    if head.startswith(bytes.fromhex("89504e470d0a1a0a")):   # 0x89 "PNG" CR LF 0x1a LF
        return ".png"
    if head[4:8] == b"ftyp" and head[8:12] in _HEIC_BRANDS:
        return ".heic"
    return ""


def _is_zip_upload(name: str, f: BinaryIO) -> bool:
    """A .zip, or a ZIP whose name lost its extension (checked by its contents)."""
    ext = Path(name).suffix.lower()
    if ext == ".zip":
        return True
    if ext in ALLOWED_EXTS:
        return False
    try:
        return zipfile.is_zipfile(f)
    finally:
        f.seek(0)


def _stage_file(
    src: BinaryIO, name: str, display: str, size: int,
    dest_dir: Path, taken: set[str], skipped: list[dict],
) -> _Staged | None:
    """
    Stream one image to the batch folder (never the whole file in memory).
    HEIC files are written as a temporary .heic-src next to their final .jpg
    name and converted later, in parallel. Returns None when skipped.
    A file without a photo extension is kept if its first bytes show it is one
    (the right extension is then added to its name).
    """
    ext = Path(name).suffix.lower()
    head = b""
    if ext not in ALLOWED_EXTS:
        head = src.read(16)
        sniffed = _sniff_image_ext(head)
        if not sniffed:
            skipped.append({"name": display, "reason": SKIP_TYPE})
            return None
        name, ext = name + sniffed, sniffed
    if ext in HEIC_EXTS and not HEIC_SUPPORTED:
        skipped.append({"name": display, "reason": SKIP_NO_HEIC})
        return None
    if size > MAX_FILE_SIZE:
        skipped.append({"name": display, "reason": SKIP_SIZE})
        return None

    final_name = f"{Path(name).stem}.jpg" if ext in HEIC_EXTS else name
    target = _unique_path(dest_dir, final_name, taken)
    if not _inside_dir(target, dest_dir):
        taken.discard(target.name.lower())
        skipped.append({"name": display, "reason": SKIP_UNSAFE})  # path traversal guard
        return None
    if target.name != final_name:
        print(f"[upload] name clash: {display} saved as {target.name}")

    out = target.with_name(target.name + ".heic-src") if ext in HEIC_EXTS else target
    with open(out, "wb") as dst:
        dst.write(head)   # bytes already read to find the type
        shutil.copyfileobj(src, dst, _COPY_BUF)
    return _Staged(display, target, out if ext in HEIC_EXTS else None)


def _stage_zip(
    fileobj: BinaryIO, zip_name: str, dest_dir: Path, taken: set[str], skipped: list[dict],
) -> list[_Staged]:
    """
    Extract the images of a ZIP into dest_dir (folders flattened; clashing
    names get _2, _3, ... via _unique_path). Reads the ZIP from the uploaded
    temp file, so a 1.5 GB ZIP is never loaded into memory.
    """
    staged: list[_Staged] = []
    with zipfile.ZipFile(fileobj) as zf:
        for member in zf.infolist():
            if member.is_dir() or _is_zip_junk(member.filename):
                continue
            safe_name = Path(member.filename.replace("\\", "/")).name
            if not safe_name:
                continue
            display = f"{zip_name}/{member.filename}"
            if _is_unsafe_zip_path(member.filename):
                skipped.append({"name": display, "reason": SKIP_UNSAFE})
                continue
            with zf.open(member) as src:
                s = _stage_file(src, safe_name, display, member.file_size, dest_dir, taken, skipped)
            if s:
                staged.append(s)
    return staged


def _convert_heics(staged: list[_Staged]) -> list[bool]:
    """HEIC -> JPEG in parallel processes (the HEIC decoder holds the GIL, so
    threads barely help: ~270 ms/photo with threads vs ~85 ms with processes)."""
    srcs = [str(s.heic_src) for s in staged]
    dsts = [str(s.target) for s in staged]
    try:
        with ProcessPoolExecutor(_WORKERS) as ex:
            return list(ex.map(convert_heic, srcs, dsts))
    except Exception as e:  # e.g. process pool unavailable: slower, but still works
        print(f"[upload] process pool failed ({e}); converting HEIC with threads")
        with ThreadPoolExecutor(_WORKERS) as ex:
            return list(ex.map(convert_heic, srcs, dsts))


def _check_staged(staged: list[_Staged], taken: set[str], skipped: list[dict]) -> list[Path]:
    """
    Check every staged image (and make its thumbnail) in parallel; convert
    HEIC. Unreadable files are removed and reported. Keeps upload order.
    """
    plain = [s for s in staged if s.heic_src is None]
    heic = [s for s in staged if s.heic_src is not None]
    ok: dict[int, bool] = {}
    with ThreadPoolExecutor(_WORKERS) as ex:
        for s, good in zip(plain, ex.map(check_and_thumb, [str(s.target) for s in plain])):
            ok[id(s)] = good
    if heic:
        for s, good in zip(heic, _convert_heics(heic)):
            ok[id(s)] = good
            s.heic_src.unlink(missing_ok=True)
            s.heic_src = None

    saved: list[Path] = []
    for s in staged:
        if ok[id(s)]:
            saved.append(s.target)
        else:
            s.remove(taken)
            skipped.append({"name": s.display, "reason": SKIP_CORRUPT})
    return saved


def _skipped_summary(skipped: list[dict], limit: int = 5) -> str:
    """'a.pdf (unsupported file type); b.jpg (...)' — first `limit`, then 'and N more'."""
    shown = "; ".join(f"{s['name']} ({s['reason']})" for s in skipped[:limit])
    more = len(skipped) - limit
    return shown + (f"; and {more} more" if more > 0 else "")


def _get_batch_or_404(batch_id: int, db: Session) -> Batch:
    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    return batch


def _threshold_of(batch: Batch) -> float:
    return _threshold_of_val(batch.confidence_threshold)


def _detections_by_image(batch_id: int, db: Session) -> dict[int, list[Detection]]:
    """All non-deleted detections for a batch, grouped by image_id (one query)."""
    dets = (
        db.query(Detection)
        .join(Image, Detection.image_id == Image.id)
        .filter(Image.batch_id == batch_id, Detection.is_deleted == False)  # noqa: E712
        .all()
    )
    grouped: dict[int, list[Detection]] = {}
    for d in dets:
        grouped.setdefault(d.image_id, []).append(d)
    return grouped


def _species_summaries(
    eggs: dict[str, int],
    factor: float,
    review: dict[str, int] | None = None,
    positive: dict[str, int] | None = None,
) -> list[SpeciesSummary]:
    """One SpeciesSummary per counted egg type, in display order."""
    out = []
    for sp in SPECIES:
        epg = epg_of(eggs.get(sp, 0), factor)
        moderate, heavy = WHO_BANDS[sp]
        out.append(SpeciesSummary(
            key=sp,
            label=SPECIES_LABEL[sp],
            total_eggs=eggs.get(sp, 0),
            epg=epg,
            severity=_severity(epg, sp),
            moderate_from=moderate,
            heavy_from=heavy,
            review_count=(review or {}).get(sp, 0),
            positive_count=(positive or {}).get(sp, 0),
        ))
    return out


def _build_summary(batch: Batch, db: Session) -> SummaryOut:
    threshold = _threshold_of(batch)
    images = db.query(Image).filter(Image.batch_id == batch.id).all()
    by_image = _detections_by_image(batch.id, db)

    rows: list[SummaryImageRow] = []
    eggs = {sp: 0 for sp in SPECIES}
    review = {sp: 0 for sp in SPECIES}
    positive = {sp: 0 for sp in SPECIES}
    total_dups = 0
    positive_count = 0

    for img in images:
        idets = by_image.get(img.id, [])
        counts = count_by_species(idets, threshold)
        reviews = review_by_species(idets, threshold)
        egg_count = sum(counts.values())
        review_count = sum(reviews.values())
        dup_count = sum(1 for d in idets if _is_duplicate(d))
        for sp in SPECIES:
            eggs[sp] += counts[sp]
            review[sp] += reviews[sp]
            if counts[sp] > 0:
                positive[sp] += 1
        total_dups += dup_count
        if egg_count > 0:
            positive_count += 1
        rows.append(SummaryImageRow(
            image_id=img.id,
            filename=img.filename,
            egg_count=egg_count,
            hookworm_count=counts["hookworm"],
            trichuris_count=counts["trichuris"],
            review_count=review_count,
            needs_review=review_count > 0,
            duplicate_count=dup_count,
        ))

    # needs-review first (by review_count desc), then by egg_count desc
    rows.sort(key=lambda r: (r.needs_review, r.review_count, r.egg_count), reverse=True)

    # Average confidence: all non-deleted, non-duplicate YOLO detections
    # (by_image already excludes deleted)
    yolo_confs = [
        d.confidence
        for dets in by_image.values()
        for d in dets
        if d.source == "yolo" and d.confidence is not None and not _is_duplicate(d)
    ]
    avg_conf = round(sum(yolo_confs) / len(yolo_confs), 4) if yolo_confs else None

    return SummaryOut(
        batch_id=batch.id,
        batch_name=batch.name,
        total_eggs=sum(eggs.values()),
        image_count=len(images),
        positive_count=positive_count,
        avg_confidence=avg_conf,
        species=_species_summaries(eggs, factor_of(batch.epg_factor), review, positive),
        threshold=threshold,
        epg_factor=factor_of(batch.epg_factor),
        duplicate_count=total_dups,
        overlap_pairs=batch.overlap_pairs,
        failed_images=sum(1 for img in images if img.inference_failed),
        photos_deleted=bool(batch.photos_deleted),
        images=rows,
    )


# ── routes ───────────────────────────────────────────────────────────────────

@router.post("", response_model=BatchOut, status_code=201)
def create_batch(payload: BatchCreate, db: Session = Depends(get_db)):
    batch = Batch(name=payload.name.strip(), epg_factor=payload.epg_factor)
    db.add(batch)
    db.commit()
    db.refresh(batch)
    _upload_dir(batch.id).mkdir(parents=True, exist_ok=True)
    return batch


@router.get("", response_model=list[BatchListRow])
def list_batches(db: Session = Depends(get_db)):
    batches = db.query(Batch).order_by(Batch.created_at.desc()).all()
    rows: list[BatchListRow] = []
    for b in batches:
        threshold = _threshold_of(b)
        by_image = _detections_by_image(b.id, db)
        eggs = count_by_species((d for dets in by_image.values() for d in dets), threshold)
        rows.append(BatchListRow(
            id=b.id,
            name=b.name,
            created_at=b.created_at,
            status=b.status,
            image_count=b.image_count,
            processed_count=b.processed_count,
            confidence_threshold=threshold,
            epg_factor=factor_of(b.epg_factor),
            photos_deleted=bool(b.photos_deleted),
            total_eggs=sum(eggs.values()),
            species=_species_summaries(eggs, factor_of(b.epg_factor)),
        ))
    return rows


@router.get("/{batch_id}", response_model=BatchDetail)
def get_batch(batch_id: int, db: Session = Depends(get_db)):
    return _get_batch_or_404(batch_id, db)


@router.delete("/{batch_id}", status_code=204)
def delete_batch(batch_id: int, db: Session = Depends(get_db)):
    import live

    batch = _get_batch_or_404(batch_id, db)
    live.discard(batch_id)
    upload_dir = _upload_dir(batch_id)
    db.delete(batch)
    db.commit()
    if upload_dir.exists():
        shutil.rmtree(upload_dir)


@router.post("/{batch_id}/finish", response_model=BatchOut)
def finish_batch(batch_id: int, db: Session = Depends(get_db)):
    """The user has finished checking: delete the batch's photos (and thumbnails,
    debug files) to free disk space. The boxes, review decisions, counts and the
    Excel / CSV reports are in the database and stay. Cannot be undone."""
    import live
    from dedup import dedup_job_status

    batch = _get_batch_or_404(batch_id, db)
    if batch.photos_deleted:
        return batch
    if batch.status in ("pending", "processing"):
        raise HTTPException(status_code=409, detail="Detection is still running on this batch")
    if dedup_job_status(batch_id).get("state") == "running":
        raise HTTPException(status_code=409, detail="The overlap check is still running on this batch")
    live.discard(batch_id)
    upload_dir = _upload_dir(batch_id)
    for _ in range(3):   # a file still open for a moment (thumbnail, viewer) can block one try
        if not upload_dir.exists():
            break
        shutil.rmtree(upload_dir, ignore_errors=True)
        if upload_dir.exists():
            time.sleep(0.5)
    if upload_dir.exists():   # only call it finished once the photos are really gone
        left = sum(1 for p in upload_dir.rglob("*") if p.is_file())
        raise HTTPException(
            status_code=500,
            detail=f"{left} file(s) in {upload_dir} could not be deleted. Close any program using them and try again.",
        )
    batch.photos_deleted = True
    db.commit()
    db.refresh(batch)
    return batch


def _require_photos(batch: Batch) -> None:
    if batch.photos_deleted:
        raise HTTPException(status_code=409, detail="This batch is finished: its photos were deleted after checking")


@router.patch("/{batch_id}", response_model=BatchOut)
def rename_batch(batch_id: int, payload: BatchRename, db: Session = Depends(get_db)):
    """Rename a batch. Returns 400 if the new name is blank."""
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Batch name cannot be blank")
    batch = _get_batch_or_404(batch_id, db)
    batch.name = name
    db.commit()
    db.refresh(batch)
    return batch


@router.post("/{batch_id}/upload", response_model=UploadOut)
def upload_images(  # sync on purpose: FastAPI runs it in a worker thread, so a long upload never blocks other requests
    batch_id: int,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    return _ingest(batch_id, files, db)


def _ingest(batch_id: int, files: list, db: Session) -> UploadOut:
    """Add uploaded files (each with .filename and a seekable .file) to a batch."""
    batch = _get_batch_or_404(batch_id, db)
    if batch.status not in ("pending",):
        raise HTTPException(status_code=400, detail="Batch already has uploads")
    # Uploads may arrive in several requests (from another computer the browser
    # sends photos in groups, so the server can start on them during the upload).
    existing = db.query(Image).filter(Image.batch_id == batch_id).count()
    room = MAX_IMAGES - existing
    if room <= 0:
        raise HTTPException(status_code=400, detail=f"Batch already has the maximum of {MAX_IMAGES} images")

    dest_dir = _upload_dir(batch_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    skipped: list[dict] = []   # every file NOT added, with the reason — returned to the user
    # Names this batch already uses (earlier uploads / chunks), so a repeated
    # name gets a new file instead of overwriting one that already has a row
    taken = {
        fn.lower()
        for (fn,) in db.query(Image.filename).filter(Image.batch_id == batch_id).all()
    }

    # 1. Stream every file / ZIP member to disk (sequential, I/O only)
    staged: list[_Staged] = []
    for upload in files:
        name = Path(upload.filename or "").name or "(unnamed file)"
        f = upload.file                     # temp file Starlette already spooled to disk
        f.seek(0, os.SEEK_END)
        size = f.tell()
        f.seek(0)
        if _is_zip_upload(name, f):
            try:
                staged.extend(_stage_zip(f, name, dest_dir, taken, skipped))
            except zipfile.BadZipFile:
                skipped.append({"name": name, "reason": SKIP_BAD_ZIP})
        else:
            s = _stage_file(f, name, name, size, dest_dir, taken, skipped)
            if s:
                staged.append(s)

    # 2. Check / convert / thumbnail them all in parallel
    saved_paths = _check_staged(staged, taken, skipped)

    if skipped:
        print(f"[upload] batch {batch_id}: skipped {len(skipped)} file(s): {_skipped_summary(skipped, 20)}")

    # Uploads from another computer arrive as several requests. Only fail when
    # the batch would end up with no images at all; otherwise a request whose
    # files were all skipped just reports them.
    if not saved_paths and existing == 0:
        detail = "No valid image files found"
        if skipped:
            detail += ". Skipped: " + _skipped_summary(skipped)
        raise HTTPException(status_code=400, detail=detail)

    # Max MAX_IMAGES for the whole batch (across chunked requests). Refuse
    # instead of silently dropping the extra images, so the count is never
    # quietly wrong.
    if len(saved_paths) > room:
        for path in saved_paths:
            path.unlink(missing_ok=True)
            thumb_path(path).unlink(missing_ok=True)
        raise HTTPException(
            status_code=400,
            detail=f"Too many images: a batch can have at most {MAX_IMAGES} "
                   f"(this upload has {existing + len(saved_paths)}). Split it into smaller batches.",
        )

    for path in saved_paths:
        rel = f"uploads/{batch_id}/{path.name}"
        db.add(Image(batch_id=batch_id, filename=path.name, filepath=rel))

    batch.image_count = existing + len(saved_paths)
    batch.status = "pending"
    db.commit()
    db.refresh(batch)
    if saved_paths:
        import live
        live.notify_upload(batch_id)  # start detecting these photos while the rest upload
    return UploadOut(**BatchOut.model_validate(batch).model_dump(), skipped=skipped)


@router.get("/{batch_id}/images", response_model=list[ImageListRow])
def list_images(batch_id: int, db: Session = Depends(get_db)):
    batch = _get_batch_or_404(batch_id, db)
    threshold = _threshold_of(batch)
    images = db.query(Image).filter(Image.batch_id == batch_id).all()
    by_image = _detections_by_image(batch_id, db)
    overlap_counts: dict[int, int] = {}
    for a_id, b_id in (
        db.query(ImageOverlap.image_a_id, ImageOverlap.image_b_id)
        .filter(ImageOverlap.batch_id == batch_id, ImageOverlap.status != "rejected")
        .all()
    ):
        overlap_counts[a_id] = overlap_counts.get(a_id, 0) + 1
        overlap_counts[b_id] = overlap_counts.get(b_id, 0) + 1

    rows: list[ImageListRow] = []
    for img in images:
        idets = by_image.get(img.id, [])
        counts = count_by_species(idets, threshold)
        review_count = sum(review_by_species(idets, threshold).values())
        dup_count = sum(1 for d in idets if _is_duplicate(d))
        rows.append(ImageListRow(
            id=img.id,
            batch_id=img.batch_id,
            filename=img.filename,
            filepath=img.filepath,
            egg_count=sum(counts.values()),
            hookworm_count=counts["hookworm"],
            trichuris_count=counts["trichuris"],
            review_count=review_count,
            needs_review=review_count > 0,
            is_checked=img.is_checked,
            duplicate_count=dup_count,
            overlap_count=overlap_counts.get(img.id, 0),
            inference_failed=bool(img.inference_failed),
        ))

    # Three-section sort:
    #   0 = Needs review (urgent)
    #   1 = Auto-Accepted (!needs_review, !is_checked)
    #   2 = Reviewed (!needs_review, is_checked)
    # Within each section: most eggs first
    def _section(r: ImageListRow) -> int:
        if r.needs_review:
            return 0
        return 2 if r.is_checked else 1

    rows.sort(key=lambda r: (_section(r), -r.egg_count))
    return rows


@router.patch("/{batch_id}/threshold", response_model=SummaryOut)
def update_threshold(batch_id: int, payload: ThresholdUpdate, db: Session = Depends(get_db)):
    batch = _get_batch_or_404(batch_id, db)
    batch.confidence_threshold = payload.confidence_threshold
    db.commit()
    db.refresh(batch)
    return _build_summary(batch, db)


@router.patch("/{batch_id}/epg-factor", response_model=SummaryOut)
def update_epg_factor(batch_id: int, payload: EpgFactorUpdate, db: Session = Depends(get_db)):
    """Change the EPG multiplier (depends on the Kato-Katz template size)."""
    batch = _get_batch_or_404(batch_id, db)
    batch.epg_factor = payload.epg_factor
    db.commit()
    db.refresh(batch)
    return _build_summary(batch, db)


@router.get("/{batch_id}/summary", response_model=SummaryOut)
def get_summary(batch_id: int, db: Session = Depends(get_db)):
    batch = _get_batch_or_404(batch_id, db)
    return _build_summary(batch, db)


@router.post("/{batch_id}/dedup", response_model=DedupJobOut, status_code=202)
def run_dedup(batch_id: int, db: Session = Depends(get_db)):
    """
    Start (re)running overlap detection + cross-image dedup for a batch in the
    background; poll GET /{batch_id}/dedup for the result.

    Runs automatically after inference; run it again after adding / removing
    boxes or after marking a box "not a duplicate".
    """
    batch = _get_batch_or_404(batch_id, db)
    if batch.status == "processing":
        raise HTTPException(status_code=400, detail="Inference still running")
    _require_photos(batch)
    from dedup import DedupAlreadyRunning, dedup_job_status, start_dedup_job
    try:
        start_dedup_job(batch_id)
    except DedupAlreadyRunning as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return DedupJobOut(**dedup_job_status(batch_id))


@router.get("/{batch_id}/dedup", response_model=DedupJobOut)
def get_dedup_status(batch_id: int, db: Session = Depends(get_db)):
    """State of the last background dedup job: idle | running | done | error."""
    _get_batch_or_404(batch_id, db)
    from dedup import dedup_job_status
    return DedupJobOut(**dedup_job_status(batch_id))
