from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from models import Detection, Image
from schemas import DetectionCreate, DetectionOut, DetectionTypeUpdate

router = APIRouter(prefix="/api", tags=["detections"])


@router.post("/images/{image_id}/detections", response_model=DetectionOut, status_code=201)
def add_detection(
    image_id: int,
    payload: DetectionCreate,
    db: Session = Depends(get_db),
):
    """
    Add a manual annotation box.

    Manual boxes are always 100% confidence and pre-confirmed — they count as
    eggs immediately without going through the per-box review queue.
    """
    img = db.query(Image).filter(Image.id == image_id).first()
    if not img:
        raise HTTPException(status_code=404, detail="Image not found")

    det = Detection(
        image_id=image_id,
        x_center=payload.x_center,
        y_center=payload.y_center,
        width=payload.width,
        height=payload.height,
        egg_type=payload.egg_type,
        confidence=1.0,      # manual boxes are always 100%
        source="manual",
        is_deleted=False,
        is_confirmed=True,   # never needs review
    )
    db.add(det)
    db.commit()
    db.refresh(det)
    return det


@router.patch("/detections/{detection_id}/confirm", response_model=DetectionOut)
def confirm_detection(detection_id: int, db: Session = Depends(get_db)):
    """
    Confirm a sub-threshold YOLO box — researcher decides it is a real egg.
    Sets is_confirmed=True so the box counts toward the egg count / EPG.
    """
    det = db.query(Detection).filter(Detection.id == detection_id).first()
    if not det:
        raise HTTPException(status_code=404, detail="Detection not found")
    det.is_confirmed = True
    db.commit()
    db.refresh(det)
    return det


@router.patch("/detections/{detection_id}/type", response_model=DetectionOut)
def set_detection_type(detection_id: int, payload: DetectionTypeUpdate, db: Session = Depends(get_db)):
    """
    Researcher relabels a box as hookworm or trichuris. This is a human
    decision, so the box is also confirmed: it counts as an egg of the new type.
    """
    det = db.query(Detection).filter(Detection.id == detection_id).first()
    if not det:
        raise HTTPException(status_code=404, detail="Detection not found")
    det.egg_type = payload.egg_type
    det.is_confirmed = True
    db.commit()

    # Duplicate flags only pair eggs of the same type: recompute them from the
    # stored overlaps (fast, no image reading). If a full overlap check is
    # running, it reads the new type itself when it finishes.
    from dedup import DedupAlreadyRunning, _BatchGuard, _apply_duplicates
    img = db.query(Image).filter(Image.id == det.image_id).first()
    try:
        with _BatchGuard(img.batch_id):
            _apply_duplicates(db, img.batch_id)
            db.commit()
    except DedupAlreadyRunning:
        pass
    db.refresh(det)
    return det


@router.patch("/detections/{detection_id}/not-duplicate", response_model=DetectionOut)
def mark_not_duplicate(detection_id: int, db: Session = Depends(get_db)):
    """
    Researcher override: this box is NOT a duplicate of a box in another image.
    It counts again, and future dedup runs will never flag it.
    """
    det = db.query(Detection).filter(Detection.id == detection_id).first()
    if not det:
        raise HTTPException(status_code=404, detail="Detection not found")
    det.is_duplicate = False
    det.duplicate_of_id = None
    det.keep_override = True
    db.commit()
    db.refresh(det)
    return det


@router.delete("/detections/{detection_id}", status_code=204)
def delete_detection(detection_id: int, db: Session = Depends(get_db)):
    """Soft-delete a detection (false positive or rejected sub-threshold box)."""
    det = db.query(Detection).filter(Detection.id == detection_id).first()
    if not det:
        raise HTTPException(status_code=404, detail="Detection not found")
    det.is_deleted = True
    db.commit()
