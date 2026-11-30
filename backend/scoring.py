"""
Shared detection-acceptance and severity helpers.

Used by both the batches router (live list / summary / threshold update)
and the reports router (CSV download) to guarantee consistent counts.

The dashboard counts two kinds of egg, each with its own count, EPG and
WHO intensity class:
  - hookworm
  - trichuris (Trichuris trichiura, whipworm)
The model also knows Ascaris eggs. They are never counted, but a counted box
that the model also scores as Ascaris is sent to review (see CONTESTED_ASCARIS).
"""

DEFAULT_THRESHOLD = 0.70

# Egg types the dashboard counts, in display order.
SPECIES = ("hookworm", "trichuris")
SPECIES_LABEL = {"hookworm": "Hookworm", "trichuris": "Trichuris"}

# WHO intensity classes for Kato-Katz EPG, per species:
#   (EPG where Moderate starts, EPG where Heavy starts)
#   Hookworm:  Light 1-1,999   Moderate 2,000-3,999   Heavy >= 4,000
#   Trichuris: Light 1-999     Moderate 1,000-9,999   Heavy >= 10,000
WHO_BANDS = {
    "hookworm":  (2000, 4000),
    "trichuris": (1000, 10000),
}

EPG_FACTOR = 24  # default multiplier: Kato-Katz, 41.7 mg template
# Other template sizes use other multipliers (20 mg -> 50, 25 mg -> 40,
# 50 mg -> 20), so each batch stores its own; these bound what is accepted.
EPG_FACTOR_MIN = 1
EPG_FACTOR_MAX = 1000

# A counted box whose egg the model ALSO scores at least this much as Ascaris
# is "contested": it goes to review instead of being auto-counted, however
# high its own confidence.
# Evidence (2026-11-22, earlier hookworm + Ascaris model): on the 611-image
# unseen test set, none of the 374 real hookworm eggs auto-counted at 0.70
# scored even 0.01 as Ascaris. On the lab's Kato-Katz photos, the one Ascaris
# egg auto-counted as hookworm (0.79) scored 0.59 as Ascaris.
# 0.25 = the model's minimum box confidence (lowest score it reports at all).
CONTESTED_ASCARIS = 0.25

# Same idea between the two counted species: a hookworm box the model also
# scores at least this much as Trichuris (or the other way round) goes to
# review, so a person decides which egg it is.
CONTESTED_RIVAL = 0.25


# Second opinion: a box found at 640 (the dashboard's speed setting) whose egg
# scores below this when the model looks again at 960 (its training
# resolution) is "not confirmed" and goes to review instead of the auto-count.
# Evidence (2026-11-24, earlier model): every one of the 374 real hookworm eggs
# auto-counted on the 611-image unseen test set scored >= 0.67 at 960, so the
# rule moved 0 real eggs there (and 1 of 14 test false alarms).
# Set to 0 to switch the rule off (takes effect immediately, no re-run needed).
SECOND_OPINION_MIN = 0.50


def species_of(det) -> str:
    """Egg type of a detection ('hookworm' for rows saved before egg types existed)."""
    t = getattr(det, "egg_type", None)
    return t if t in SPECIES else "hookworm"


def is_contested(det) -> bool:
    """YOLO box the model also sees as Ascaris, or as the other counted species."""
    if det.source != "yolo":
        return False
    a = getattr(det, "ascaris_conf", None)
    r = getattr(det, "rival_conf", None)
    return (a is not None and a >= CONTESTED_ASCARIS) or (r is not None and r >= CONTESTED_RIVAL)


def contested_by(det) -> str | None:
    """What else the model thinks the egg may be: 'ascaris', the rival species, or None."""
    if det.source != "yolo":
        return None
    a = getattr(det, "ascaris_conf", None) or 0.0
    r = getattr(det, "rival_conf", None) or 0.0
    a_hit = a >= CONTESTED_ASCARIS
    r_hit = r >= CONTESTED_RIVAL
    if not (a_hit or r_hit):
        return None
    if r_hit and (not a_hit or r >= a):
        return "trichuris" if species_of(det) == "hookworm" else "hookworm"
    return "ascaris"


def is_unconfirmed(det) -> bool:
    """YOLO box the model does not confirm at its training resolution (see SECOND_OPINION_MIN).
    None = run before the second opinion existed → not flagged."""
    c = getattr(det, "conf_960", None)
    return det.source == "yolo" and c is not None and c < SECOND_OPINION_MIN


def is_flagged(det) -> bool:
    """Above-threshold YOLO box that still needs a human: contested or unconfirmed."""
    return is_contested(det) or is_unconfirmed(det)


def is_accepted(det, threshold: float) -> bool:
    """
    True when this non-deleted detection counts as an egg (of its egg_type).

    Cross-image duplicates (is_duplicate) never count — the same egg is
    already counted in an overlapping image.

    Accepted when:
      - manually drawn (source == "manual")      → always, confidence 1.0
      - researcher confirmed it (is_confirmed)   → always, regardless of conf
      - YOLO box with conf >= threshold that is
        not flagged (also looks like Ascaris /
        the other species, or not confirmed at
        960)                                     → auto-accepted
    """
    if det.is_deleted or getattr(det, "is_duplicate", False):
        return False
    if det.source == "manual" or det.is_confirmed:
        return True
    return det.confidence is not None and det.confidence >= threshold and not is_flagged(det)


def needs_review(det, threshold: float) -> bool:
    """
    True when this detection is a YOLO box awaiting a decision: below the
    threshold, or flagged (also looks like another egg / not confirmed at 960).
    It does not count as an egg until confirmed (or removed).
    """
    return (
        not det.is_deleted
        and not getattr(det, "is_duplicate", False)
        and det.source == "yolo"
        and not det.is_confirmed
        and (det.confidence is None or det.confidence < threshold or is_flagged(det))
    )


def is_duplicate(det) -> bool:
    """True when this non-deleted box was flagged as a cross-image duplicate."""
    return not det.is_deleted and bool(getattr(det, "is_duplicate", False))


def count_by_species(dets, threshold: float) -> dict[str, int]:
    """Accepted eggs per species, e.g. {'hookworm': 3, 'trichuris': 1}."""
    counts = {s: 0 for s in SPECIES}
    for d in dets:
        if is_accepted(d, threshold):
            counts[species_of(d)] += 1
    return counts


def review_by_species(dets, threshold: float) -> dict[str, int]:
    """Boxes awaiting review per species."""
    counts = {s: 0 for s in SPECIES}
    for d in dets:
        if needs_review(d, threshold):
            counts[species_of(d)] += 1
    return counts


def factor_of(value) -> float:
    """A batch's EPG multiplier; older batches without one use the default."""
    return float(value) if value and value > 0 else float(EPG_FACTOR)


def epg_of(eggs: int, factor: float = EPG_FACTOR) -> int:
    """Eggs per gram = eggs counted x the kit's multiplier (rounded)."""
    return int(round(eggs * factor_of(factor)))


def factor_text(factor: float) -> str:
    """24.0 -> '24', 41.5 -> '41.5'."""
    f = factor_of(factor)
    return str(int(f)) if f == int(f) else f"{f:g}"


def severity(epg: int, species: str = "hookworm") -> str:
    """WHO intensity class for one species: Negative | Light | Moderate | Heavy."""
    if epg <= 0:
        return "Negative"
    moderate, heavy = WHO_BANDS[species]
    if epg < moderate:
        return "Light"
    if epg < heavy:
        return "Moderate"
    return "Heavy"


def threshold_of(value) -> float:
    """Return the stored threshold, falling back to the default when None."""
    return value if value is not None else DEFAULT_THRESHOLD
