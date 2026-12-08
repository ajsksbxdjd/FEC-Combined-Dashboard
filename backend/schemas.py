from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class DetectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    image_id: int
    x_center: float
    y_center: float
    width: float
    height: float
    confidence: Optional[float]
    source: str
    egg_type: str = "hookworm"             # hookworm | trichuris
    is_deleted: bool
    is_confirmed: bool
    is_duplicate: bool = False
    duplicate_of_id: Optional[int] = None
    duplicate_of_filename: Optional[str] = None   # image holding the box that keeps counting
    duplicate_of_image_id: Optional[int] = None
    ascaris_conf: Optional[float] = None   # model's Ascaris score for the same egg
    rival_conf: Optional[float] = None     # model's score for the same egg as the other counted species
    is_contested: bool = False             # also looks like Ascaris / the other species → needs review
    contested_by: Optional[str] = None     # "ascaris" | "hookworm" | "trichuris" — what else it may be
    conf_960: Optional[float] = None       # hookworm score for the same egg at 960 (second opinion)
    is_unconfirmed: bool = False           # not confirmed at 960 → needs review, not auto-counted
    keep_override: bool = False


EggType = Literal["hookworm", "trichuris"]


class DetectionCreate(BaseModel):
    x_center: float
    y_center: float
    width: float
    height: float
    egg_type: EggType = "hookworm"


class DetectionTypeUpdate(BaseModel):
    egg_type: EggType


class ImageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    batch_id: int
    filename: str
    filepath: str
    is_checked: bool
    created_at: datetime


class ImageListRow(BaseModel):
    """Row for the dashboard image list — accepted egg count + review state."""
    id: int
    batch_id: int
    filename: str
    filepath: str
    egg_count: int       # accepted detections, both species (conf >= threshold OR confirmed OR manual)
    hookworm_count: int = 0
    trichuris_count: int = 0
    review_count: int    # sub-threshold, unconfirmed YOLO boxes awaiting a decision
    needs_review: bool
    is_checked: bool     # True when a human has explicitly marked this image as reviewed
    duplicate_count: int = 0  # boxes hidden because the egg is counted in an overlapping image
    overlap_count: int = 0    # how many other images overlap this one
    inference_failed: bool = False  # YOLO could not process this image


class ImageDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    batch_id: int
    filename: str
    filepath: str
    is_checked: bool
    created_at: datetime
    confidence_threshold: float   # the parent batch's threshold, for box coloring
    detections: list[DetectionOut] = []


# EPG multiplier limits — keep in sync with EPG_FACTOR_MIN/MAX in scoring.py
_EPG_FACTOR = Field(default=24, ge=1, le=1000)


class BatchCreate(BaseModel):
    name: str
    epg_factor: float = _EPG_FACTOR   # EPG = eggs x this; depends on the Kato-Katz template size


class EpgFactorUpdate(BaseModel):
    epg_factor: float = Field(ge=1, le=1000)


class BatchRename(BaseModel):
    name: str


class ThresholdUpdate(BaseModel):
    confidence_threshold: float = Field(ge=0.0, le=1.0)


class BatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_at: datetime
    status: str
    image_count: int
    processed_count: int
    confidence_threshold: float
    epg_factor: float = 24
    photos_deleted: bool = False   # batch finished: photos gone, results kept


class SkippedFile(BaseModel):
    name: str
    reason: str   # unsupported file type | larger than 50 MB | corrupted or unreadable image | unsafe path in ZIP | ...


class UploadOut(BatchOut):
    """Upload response: the batch, plus every file that was NOT added and why."""
    skipped: list[SkippedFile] = []


class SpeciesSummary(BaseModel):
    """Count, EPG and WHO intensity for one egg type."""
    key: str                 # hookworm | trichuris
    label: str               # Hookworm | Trichuris
    total_eggs: int
    epg: int
    severity: str            # Negative | Light | Moderate | Heavy (WHO, per species)
    moderate_from: int       # WHO band edges (EPG) for this species
    heavy_from: int
    review_count: int = 0    # boxes of this type still awaiting a decision
    positive_count: int = 0  # images with >= 1 accepted egg of this type


class BatchListRow(BatchOut):
    """BatchOut plus live aggregate metrics for the Recent-analyses table."""
    total_eggs: int
    species: list[SpeciesSummary]


class BatchDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_at: datetime
    status: str
    image_count: int
    processed_count: int
    confidence_threshold: float
    epg_factor: float = 24
    images: list[ImageOut] = []


class ProgressOut(BaseModel):
    batch_id: int
    status: str
    image_count: int
    processed_count: int
    elapsed_seconds: Optional[float] = None  # set once inference finishes


class SummaryImageRow(BaseModel):
    image_id: int
    filename: str
    egg_count: int
    hookworm_count: int = 0
    trichuris_count: int = 0
    review_count: int
    needs_review: bool
    duplicate_count: int = 0


class SummaryOut(BaseModel):
    batch_id: int
    batch_name: str
    total_eggs: int                # both species
    image_count: int
    positive_count: int            # images with >= 1 accepted egg (either species)
    avg_confidence: Optional[float] # mean confidence of non-deleted YOLO dets; None if none
    species: list[SpeciesSummary]  # hookworm, trichuris — each with its own EPG / intensity
    threshold: float
    epg_factor: float = 24               # EPG = eggs x this, for this batch
    duplicate_count: int = 0             # boxes excluded as cross-image duplicates
    overlap_pairs: Optional[int] = None  # confirmed overlapping image pairs; None = dedup never ran
    failed_images: int = 0               # images YOLO could not process on the last run
    photos_deleted: bool = False         # batch finished: photos gone, results kept
    images: list[SummaryImageRow]


class OverlapPartnerOut(BaseModel):
    """Another image that overlaps this one, with where the shared area is."""
    overlap_id: int
    image_id: int
    filename: str
    inliers: int                       # overlap strength (RANSAC inlier matches)
    strength: str                      # "strong" | "weak" — weak ones deserve a human look
    status: str                        # "auto" | "confirmed" | "rejected"
    region_here: list[list[float]]     # partner's frame outline in THIS image, normalized [x, y] 0-1
    region_there: list[list[float]]    # this image's frame outline in the PARTNER, normalized
    matches: list[list[float]] = []    # evidence: [x_here, y_here, x_there, y_there] normalized


class OverlapDecision(BaseModel):
    status: str = Field(pattern="^(auto|confirmed|rejected)$")


class OverlapDecisionOut(BaseModel):
    overlap_id: int
    status: str
    duplicates_found: int


class DedupJobOut(BaseModel):
    state: str                          # idle | running | done | error
    result: Optional["DedupOut"] = None
    error: Optional[str] = None


class DedupOut(BaseModel):
    batch_id: int
    total_images: int
    pairs_checked: int
    candidate_pairs: int
    overlap_pairs: int
    duplicates_found: int
    elapsed_seconds: float
