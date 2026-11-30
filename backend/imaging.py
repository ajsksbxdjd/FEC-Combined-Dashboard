"""
Image file handling for uploads: validation, HEIC -> JPEG conversion, thumbnails.

Lab photos are 12 MP (4032 x 3024), so fully decoding each one is ~0.2-0.3 s.
Everything here is built to avoid that:
  - JPEGs are checked with Pillow's draft mode (decodes at 1/8 scale but still
    reads the whole file, so truncated / corrupt files are still caught).
  - The thumbnail is made from that same small decode, so it costs ~nothing.
  - Callers run these functions in parallel (threads for JPEG/PNG, processes
    for HEIC, whose decoder holds the GIL).
"""
from pathlib import Path

from PIL import Image as PILImage
from PIL import ImageOps

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIC_SUPPORTED = True
except ImportError:  # pip install pillow-heif
    HEIC_SUPPORTED = False

HEIC_EXTS = {".heic", ".heif"}
THUMB_DIR = "thumbs"      # uploads/<batch>/thumbs/<filename>.jpg
THUMB_SIZE = 160          # px, longest side (list shows them at 40 px; 160 stays sharp on hi-dpi)
HEIC_JPEG_QUALITY = 95


def thumb_path(image_path: Path) -> Path:
    return image_path.parent / THUMB_DIR / f"{image_path.stem}.jpg"


def _save_thumb(im: PILImage.Image, image_path: Path) -> None:
    """Small upright JPEG thumbnail. EXIF rotation is applied, since the browser
    rotates the original by its EXIF tag and the thumbnail must match it."""
    t = ImageOps.exif_transpose(im).convert("RGB")
    t.thumbnail((THUMB_SIZE, THUMB_SIZE))
    out = thumb_path(image_path)
    out.parent.mkdir(exist_ok=True)
    t.save(out, quality=85)


def check_and_thumb(path: str) -> bool:
    """
    True when the image decodes completely (also writes its thumbnail).
    A thumbnail failure alone never rejects an image: the list falls back
    to the original.
    """
    p = Path(path)
    try:
        with PILImage.open(p) as im:
            # JPEG: decode at reduced scale (fast). Other formats ignore draft()
            # and decode fully. load() raises on truncated / corrupt data.
            im.draft("RGB", (max(1, im.width // 8), max(1, im.height // 8)))
            im.load()
            try:
                _save_thumb(im, p)
            except Exception as e:
                print(f"[upload] thumbnail failed for {p.name}: {e}")
        return True
    except Exception:
        return False


def convert_heic(src: str, dst: str) -> bool:
    """
    HEIC/HEIF (iPhone) -> JPEG, so the model, the overlap check and every
    browser can read it. Rotation is baked into the pixels (pillow-heif applies
    it on decode) and EXIF is not copied, so nothing rotates it a second time.
    Writes the thumbnail too. Returns False when the file can't be decoded.
    Top-level function so a ProcessPoolExecutor can run it.
    """
    try:
        if not HEIC_SUPPORTED:
            return False
        with PILImage.open(src) as im:
            rgb = ImageOps.exif_transpose(im).convert("RGB")
        rgb.save(dst, quality=HEIC_JPEG_QUALITY)
        try:
            _save_thumb(rgb, Path(dst))
        except Exception as e:
            print(f"[upload] thumbnail failed for {Path(dst).name}: {e}")
        return True
    except Exception:
        Path(dst).unlink(missing_ok=True)
        return False
