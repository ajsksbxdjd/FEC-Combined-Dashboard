from concurrent.futures import Future

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from models import Batch, Detection, Image
from schemas import ProgressOut

router = APIRouter(prefix="/api/batches", tags=["inference"])


def _save_detections(db: Session, img: Image, detections: list[dict]) -> None:
    """Replace this image's YOLO detections with a fresh run's. No commit."""
    # Remove previous YOLO detections so re-runs don't duplicate
    db.query(Detection).filter(
        Detection.image_id == img.id,
        Detection.source == "yolo",
    ).delete()

    for d in detections:
        db.add(Detection(
            image_id=img.id,
            x_center=d["x_center"],
            y_center=d["y_center"],
            width=d["width"],
            height=d["height"],
            confidence=d["confidence"],
            egg_type=d.get("egg_type", "hookworm"),
            ascaris_conf=d.get("ascaris_conf"),
            rival_conf=d.get("rival_conf"),
            conf_960=d.get("conf_960"),
            source="yolo",
            is_deleted=False,
        ))
    img.inference_failed = False  # succeeded this time (clears a failure from an earlier run)
    img.inference_done = True


def _update_progress(db: Session, batch_id: int) -> None:
    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if batch is not None:
        batch.processed_count = (
            db.query(Image)
            .filter(Image.batch_id == batch_id, Image.inference_done == True)  # noqa: E712
            .count()
        )


def process_chunk(db: Session, batch_id: int, chunk: list[Image], paths: list[str], decoded: Future) -> None:
    """
    Run both models on one chunk of images and save their boxes (one commit).

    `decoded` is the chunk's images being decoded (ml.detector.load_images) in
    another thread, so decoding overlaps the previous chunk's model run. If the
    chunk fails, its images are retried one by one; images that still fail
    are flagged inference_failed (shown in the UI and the report). Either way
    every image ends up inference_done.
    """
    from ml.detector import predict_images, run_batch_inference

    try:
        chunk_results = predict_images(decoded.result())  # raises if an image couldn't be decoded
        if len(chunk_results) != len(chunk):
            # Never pair detections with the wrong image
            raise RuntimeError(f"got {len(chunk_results)} results for {len(chunk)} images")
        for img, detections in zip(chunk, chunk_results):
            _save_detections(db, img, detections)
        _update_progress(db, batch_id)
        db.commit()  # one commit per chunk — much less DB lock overhead than per image
    except Exception as e:
        # One bad image fails the whole chunk. Undo the chunk, then retry its
        # images one by one so the good ones still get detections.
        print(f"[inference] Chunk of {len(chunk)} images failed ({e}); retrying its images one at a time")
        db.rollback()
        for img, path in zip(chunk, paths):
            try:
                _save_detections(db, img, run_batch_inference([path])[0])
                _update_progress(db, batch_id)
                db.commit()
            except Exception as img_err:
                db.rollback()
                print(f"[inference] Could not process {img.filename}: {img_err}")
                img.inference_failed = True
                img.inference_done = True  # still counts as handled
                _update_progress(db, batch_id)
                db.commit()


@router.post("/{batch_id}/run-inference", response_model=ProgressOut)
def run_inference_endpoint(batch_id: int, db: Session = Depends(get_db)):
    """
    The browser has uploaded every photo. Most were already processed during
    the upload (live.py); this finishes the rest in the background and marks
    the batch done. Poll GET /status for progress.
    """
    import live

    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    if batch.image_count == 0:
        raise HTTPException(status_code=400, detail="No images uploaded to this batch")
    if batch.status == "processing":
        raise HTTPException(status_code=400, detail="Inference already running")
    if batch.photos_deleted:
        raise HTTPException(status_code=409, detail="This batch is finished: its photos were deleted after checking")

    batch.status = "processing"
    _update_progress(db, batch_id)
    db.commit()
    db.refresh(batch)

    live.finalize(batch_id)

    return ProgressOut(
        batch_id=batch_id,
        status=batch.status,
        image_count=batch.image_count,
        processed_count=batch.processed_count,
        elapsed_seconds=None,
    )


@router.get("/{batch_id}/status", response_model=ProgressOut)
def get_status(batch_id: int, db: Session = Depends(get_db)):
    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    return ProgressOut(
        batch_id=batch_id,
        status=batch.status,
        image_count=batch.image_count,
        processed_count=batch.processed_count,
        elapsed_seconds=batch.elapsed_seconds,
    )
