export type BatchStatus = "pending" | "processing" | "done" | "reviewed";
export type DetectionSource = "yolo" | "manual";
/** The two egg types the dashboard counts, each with its own EPG / intensity. */
export type EggType = "hookworm" | "trichuris";
export const EGG_TYPES: EggType[] = ["hookworm", "trichuris"];
export const EGG_LABEL: Record<EggType, string> = { hookworm: "Hookworm", trichuris: "Trichuris" };
export type Severity = "Negative" | "Light" | "Moderate" | "Heavy";

export interface Detection {
  id: number;
  image_id: number;
  x_center: number;
  y_center: number;
  width: number;
  height: number;
  confidence: number | null;
  source: DetectionSource;
  egg_type: EggType;
  is_deleted: boolean;
  is_confirmed: boolean;
  /** Same egg already counted in an overlapping image — excluded from counts. */
  is_duplicate: boolean;
  duplicate_of_id: number | null;
  duplicate_of_filename: string | null;
  duplicate_of_image_id: number | null;
  /** Researcher marked "not a duplicate" — dedup will never flag it again. */
  keep_override: boolean;
  /** The model's Ascaris score for the same egg (null = not seen as Ascaris). */
  ascaris_conf: number | null;
  /** The model's score for the same egg as the OTHER counted egg type. */
  rival_conf: number | null;
  /** Also looks like Ascaris / the other egg type → needs review even above the threshold. */
  is_contested: boolean;
  /** What else the model thinks the egg may be (null = not contested). */
  contested_by: "ascaris" | EggType | null;
  /** Hookworm score for the same egg when re-checked at 960, the model's training resolution. */
  conf_960: number | null;
  /** Not confirmed at 960 → needs review even above the threshold (never auto-counted). */
  is_unconfirmed: boolean;
}

export interface DetectionCreate {
  x_center: number;
  y_center: number;
  width: number;
  height: number;
  egg_type: EggType;
}

/** Raw image ORM row (no computed fields). */
export interface Image {
  id: number;
  batch_id: number;
  filename: string;
  filepath: string;
  is_checked: boolean;
  created_at: string;
}

/** Image row for the dashboard list — includes computed acceptance counts. */
export interface ImageListRow {
  id: number;
  batch_id: number;
  filename: string;
  filepath: string;
  egg_count: number;       // both egg types
  hookworm_count: number;
  trichuris_count: number;
  review_count: number;
  needs_review: boolean;
  is_checked: boolean;   // true = human explicitly marked this image as reviewed
  duplicate_count: number;
  overlap_count: number; // how many other images overlap this one
  inference_failed: boolean; // YOLO could not process this image
}

export type OverlapStatus = "auto" | "confirmed" | "rejected";

/** Another image that overlaps this one (from the last dedup run). */
export interface OverlapPartner {
  overlap_id: number;               // <= 0 when linked only through a third image
  image_id: number;
  filename: string;
  inliers: number;                  // overlap strength
  strength: "strong" | "weak";      // weak ones deserve a human look
  status: OverlapStatus;            // reviewer decision
  region_here: [number, number][];  // partner's outline in THIS image, normalized 0-1
  region_there: [number, number][]; // this image's outline in the partner, normalized 0-1
  /** Evidence: matched features [x_here, y_here, x_there, y_there], normalized 0-1. */
  matches: [number, number, number, number][];
}

/** Full image with detections + parent batch threshold for the annotator. */
export interface ImageDetail extends Image {
  confidence_threshold: number;
  detections: Detection[];
}

export interface Batch {
  id: number;
  name: string;
  created_at: string;
  status: BatchStatus;
  image_count: number;
  processed_count: number;
  confidence_threshold: number;
  epg_factor: number;            // EPG = eggs x this (depends on the Kato-Katz template)
  photos_deleted?: boolean;      // finished: photos deleted, counts and reports kept
}

// EPG multiplier: 24 for the standard 41.7 mg Kato-Katz template; other kits
// differ (20 mg -> 50, 25 mg -> 40, 50 mg -> 20). Limits match backend/schemas.py.
export const EPG_FACTOR_DEFAULT = 24;
export const EPG_FACTOR_MIN = 1;
export const EPG_FACTOR_MAX = 1000;

/** Parse a typed multiplier; null when it is not a valid number in range. */
export function parseEpgFactor(text: string): number | null {
  const v = Number(text.trim());
  if (!text.trim() || !Number.isFinite(v) || v < EPG_FACTOR_MIN || v > EPG_FACTOR_MAX) return null;
  return v;
}

/** 24 -> "24", 41.5 -> "41.5" */
export const fmtFactor = (f: number) => String(Number(f.toFixed(3)));

/** A file that was not added to the batch on upload, and why. */
export interface SkippedFile {
  name: string;
  reason: string;
}

/** Upload response: the batch plus every skipped file (merged across chunked requests). */
export interface UploadResult extends Batch {
  skipped: SkippedFile[];
  /** Set when photos were shrunk in the browser (uploads from another computer). */
  shrink?: { photos: number; shrunk: number; before: number; after: number };
}

/** Count, EPG and WHO intensity for one egg type. */
export interface SpeciesSummary {
  key: EggType;
  label: string;
  total_eggs: number;
  epg: number;
  severity: Severity;
  moderate_from: number;   // WHO band edges (EPG) for this egg type
  heavy_from: number;
  review_count: number;    // boxes of this type still awaiting a decision
  positive_count: number;  // images with >= 1 accepted egg of this type
}

/** Batch row enriched with live per-egg-type EPG / severity for the Recent-analyses table. */
export interface BatchListRow extends Batch {
  total_eggs: number;
  species: SpeciesSummary[];
}

export interface BatchDetail extends Batch {
  images: Image[];
}

export interface Progress {
  batch_id: number;
  status: BatchStatus;
  image_count: number;
  processed_count: number;
  elapsed_seconds: number | null;  // set once inference finishes, null while running
}

export interface SummaryImageRow {
  image_id: number;
  filename: string;
  egg_count: number;
  hookworm_count: number;
  trichuris_count: number;
  review_count: number;
  needs_review: boolean;
  duplicate_count: number;
}

export interface Summary {
  batch_id: number;
  batch_name: string;
  total_eggs: number;             // both egg types
  image_count: number;
  positive_count: number;
  avg_confidence: number | null;   // null when batch has no YOLO detections
  species: SpeciesSummary[];       // hookworm, trichuris
  threshold: number;
  epg_factor: number;             // EPG = eggs x this, for this batch
  duplicate_count: number;        // boxes excluded as cross-image duplicates
  overlap_pairs: number | null;   // confirmed overlapping image pairs; null = dedup never ran
  failed_images: number;          // images YOLO could not process on the last run
  photos_deleted: boolean;        // finished: photos deleted, counts and reports kept
  images: SummaryImageRow[];
}

export interface DedupResult {
  batch_id: number;
  total_images: number;
  pairs_checked: number;
  candidate_pairs: number;
  overlap_pairs: number;
  duplicates_found: number;
  elapsed_seconds: number;
}
