/**
 * Shrink photos in the browser before they are uploaded from another computer.
 *
 * Over the internet the upload speed is the bottleneck (~2 Mbps measured), so
 * sending less data is what makes it faster. Each photo is resized so its long
 * side is at most SHRINK_LONG_SIDE and saved as JPEG at SHRINK_QUALITY.
 *
 * Why 2048 px is safe: the model shrinks every photo to 640-960 px anyway.
 * Tested 2026-11-26 against the dashboard's own pipeline:
 *   - 432 Kato-Katz photos (4096 px): 1,809 MB -> 234 MB, no counted egg lost,
 *     6 boxes near the 70 % line moved between counted and review.
 *   - 200 hookworm/trichuris photos: hookworm unchanged (39 counted, 7 review),
 *     2 trichuris boxes moved from counted to review.
 * 1280 px drifted further on the big photos, so do not go lower.
 *
 * HEIC is decoded with an add-on library where the browser can't (Chrome,
 * Firefox). Photos that still can't be decoded (damaged files) are sent
 * unchanged and the server handles them as before. A photo is also sent
 * unchanged when shrinking would not make it smaller.
 */
import { readZipEntries, readZipEntry } from "./zip";
import type { SkippedFile } from "./types";

export const SHRINK_LONG_SIDE = 2048;
export const SHRINK_QUALITY = 0.85;

const SHRINKABLE = [".jpg", ".jpeg", ".png", ".heic", ".heif"];
// Keep in sync with ALLOWED_EXTS in backend/routers/batches.py
const ALLOWED = [".jpg", ".jpeg", ".png", ".heic", ".heif"];
// Same OS clutter the backend ignores in ZIPs
const ZIP_JUNK_FILES = [".ds_store", "thumbs.db", "desktop.ini"];

const extOf = (name: string) => {
  const i = name.lastIndexOf(".");
  return i < 0 ? "" : name.slice(i).toLowerCase();
};

/** One file to send: a photo (maybe from inside a ZIP) or a file sent as is. */
export interface UploadItem {
  name: string;                 // file name to upload under
  size: number;                 // original size in bytes
  shrinkable: boolean;          // a photo we should try to shrink
  read: () => Promise<Blob>;    // its bytes (ZIP members are unpacked on demand)
}

export interface Expanded {
  items: UploadItem[];
  skipped: SkippedFile[];       // files in ZIPs that the server would refuse anyway
}

function isZipJunk(path: string): boolean {
  const parts = path.replace(/\\/g, "/").split("/");
  const name = parts[parts.length - 1].toLowerCase();
  return parts.includes("__MACOSX") || ZIP_JUNK_FILES.includes(name) || name.startsWith("._");
}

function isUnsafeZipPath(path: string): boolean {
  const p = path.replace(/\\/g, "/");
  return p.startsWith("/") || (p.length > 1 && p[1] === ":") || p.split("/").includes("..");
}

/**
 * Turn the chosen files into upload items. ZIPs are opened here so the photos
 * inside can be shrunk one by one; a ZIP this browser can't read is sent whole.
 */
export async function expandForUpload(files: File[]): Promise<Expanded> {
  const items: UploadItem[] = [];
  const skipped: SkippedFile[] = [];
  for (const f of files) {
    const ext = extOf(f.name);
    if (ext !== ".zip") {
      items.push({ name: f.name, size: f.size, shrinkable: SHRINKABLE.includes(ext), read: async () => f });
      continue;
    }
    const entries = await readZipEntries(f);
    if (!entries) {
      items.push({ name: f.name, size: f.size, shrinkable: false, read: async () => f });
      continue;
    }
    for (const e of entries) {
      if (e.isDir || !e.name || isZipJunk(e.path)) continue;
      const display = `${f.name}/${e.path}`;
      if (isUnsafeZipPath(e.path)) {
        skipped.push({ name: display, reason: "unsafe path in ZIP" });
        continue;
      }
      const eExt = extOf(e.name);
      if (!ALLOWED.includes(eExt)) {
        skipped.push({ name: display, reason: "unsupported file type" });
        continue;
      }
      items.push({
        name: e.name,
        size: e.size,
        shrinkable: SHRINKABLE.includes(eExt),
        read: () => readZipEntry(f, e),
      });
    }
  }
  return { items, skipped };
}

/**
 * HEIC (iPhone) -> pixels with libheif compiled to WebAssembly (heic-to), the
 * same decoder the server's pillow-heif uses. It applies the photo's rotation
 * and does no colour-profile conversion, like the server. The library is ~7 MB,
 * so it is only downloaded when a HEIC actually needs decoding, and it decodes
 * in its own worker (one photo at a time) so the page stays responsive.
 * Returns null if the library can't load or can't read the file.
 */
let heicLib: Promise<typeof import("heic-to")> | null = null;

async function decodeHeic(blob: Blob): Promise<ImageBitmap | null> {
  try {
    heicLib ??= import("heic-to");
    const { heicTo } = await heicLib;
    return await heicTo({ blob, type: "bitmap", options: { colorSpaceConversion: "none" } });
  } catch {
    heicLib = null;   // let a later photo retry loading the library
    return null;
  }
}

async function encodeJpeg(bmp: ImageBitmap, w: number, h: number): Promise<Blob | null> {
  const draw = (ctx: OffscreenCanvasRenderingContext2D | CanvasRenderingContext2D) => {
    ctx.fillStyle = "#fff";              // transparent PNG areas -> white, not black
    ctx.fillRect(0, 0, w, h);
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(bmp, 0, 0, w, h);
  };
  if (typeof OffscreenCanvas !== "undefined") {
    const c = new OffscreenCanvas(w, h);
    const ctx = c.getContext("2d");
    if (ctx) {
      draw(ctx);
      return c.convertToBlob({ type: "image/jpeg", quality: SHRINK_QUALITY });
    }
  }
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  const ctx = c.getContext("2d");
  if (!ctx) return null;
  draw(ctx);
  return new Promise((resolve) => c.toBlob(resolve, "image/jpeg", SHRINK_QUALITY));
}

/**
 * Shrunk JPEG of a photo, or null to send the original (can't decode it here,
 * or it would not get smaller). Rotation from the camera's EXIF tag is applied
 * to the pixels, the same as the server does for originals.
 *
 * colorSpaceConversion "none" matters: phone photos carry a colour profile
 * (e.g. Display P3). By default the browser converts them to sRGB, which moved
 * red by ~+10 and blue by ~-7 (of 255) on the Kato-Katz photos. The models were
 * trained on the raw values (PIL / OpenCV ignore the profile), so converted
 * colours cost ~6 % of counted trichuris eggs in testing. Without conversion
 * the pixels match what the server reads from the original.
 */
export async function shrinkPhoto(blob: Blob, name: string): Promise<File | null> {
  let bmp: ImageBitmap | null = null;
  try {
    bmp = await createImageBitmap(blob, { imageOrientation: "from-image", colorSpaceConversion: "none" });
  } catch {
    // Chrome and Firefox can't decode HEIC themselves
    if (/\.hei[cf]$/i.test(name)) bmp = await decodeHeic(blob);
  }
  if (!bmp) return null;   // the server converts / checks it instead
  try {
    const scale = Math.min(1, SHRINK_LONG_SIDE / Math.max(bmp.width, bmp.height));
    const w = Math.max(1, Math.round(bmp.width * scale));
    const h = Math.max(1, Math.round(bmp.height * scale));
    const out = await encodeJpeg(bmp, w, h);
    if (!out || out.size >= blob.size) return null;
    const dot = name.lastIndexOf(".");
    const jpgName = `${dot > 0 ? name.slice(0, dot) : name}.jpg`;
    return new File([out], jpgName, { type: "image/jpeg" });
  } catch {
    return null;
  } finally {
    bmp.close();
  }
}
