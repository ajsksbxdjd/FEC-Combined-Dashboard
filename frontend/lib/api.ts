import type {
  Batch,
  DedupResult,
  BatchDetail,
  BatchListRow,
  DetectionCreate,
  Detection,
  EggType,
  Image,
  ImageDetail,
  ImageListRow,
  OverlapPartner,
  OverlapStatus,
  Progress,
  Summary,
  UploadResult,
} from "./types";
import { expandForUpload, shrinkPhoto, type UploadItem } from "./shrink";

// JSON API calls go through the Next.js rewrite proxy (/api/* → :8001/api/*)
const BASE = "/api";

// File uploads go DIRECTLY to the FastAPI backend when the app is opened on
// this machine or the local network (localhost / LAN IP): fastest, one
// request, original photos.
//
// From another computer (e.g. a server address over the internet) port 8001
// may not be reachable, so uploads go through the same address as the page
// (the Next.js proxy), with photos shrunk in the browser and sent in groups.
function isLocalNetwork(): boolean {
  if (typeof window === "undefined") return true;
  const h = window.location.hostname;
  return (
    window.location.protocol === "http:" &&
    (h === "localhost" ||
      h === "127.0.0.1" ||
      /^10\./.test(h) ||
      /^192\.168\./.test(h) ||
      /^172\.(1[6-9]|2\d|3[01])\./.test(h))
  );
}

/** True when the app is opened from another computer (uploads are shrunk and sent in groups). */
export const usesRemoteUpload = () => !isLocalNetwork();

// The desktop app (npm run export): the backend serves these pages itself, so
// it is always the page's own address.
const DESKTOP = process.env.NEXT_PUBLIC_DESKTOP === "1";

const DIRECT_BACKEND = DESKTOP
  ? ""
  : process.env.NEXT_PUBLIC_API_URL ||
    (typeof window !== "undefined"
      ? `http://${window.location.hostname}:8001`
      : "http://localhost:8001");

// From another computer, photos are sent in groups of up to this size. Each
// group is added to the batch as it arrives, so the server starts detecting
// while the rest is still uploading (backend/live.py).
const GROUP_BYTES = 40 * 1024 * 1024;
// Largest single file the Next.js proxy accepts (next.config.ts,
// middlewareClientMaxBodySize). Photos are shrunk well below this; only a ZIP
// the browser can't open would be sent whole.
const PROXY_MAX_BYTES = 100 * 1024 * 1024;

// ── helpers ───────────────────────────────────────────────────────────────────

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(`${res.status}: ${text}`);
  }
  return res.json() as Promise<T>;
}

// ── Batches ───────────────────────────────────────────────────────────────────

export const createBatch = (name: string, epgFactor: number) =>
  apiFetch<Batch>("/batches", {
    method: "POST",
    body: JSON.stringify({ name, epg_factor: epgFactor }),
  });

/** Returns BatchListRow[] — includes live EPG / severity for each batch. */
export const listBatches = () => apiFetch<BatchListRow[]>("/batches");

export const getBatch = (id: number) => apiFetch<BatchDetail>(`/batches/${id}`);

export const deleteBatch = (id: number) =>
  fetch(`${BASE}/batches/${id}`, { method: "DELETE" });

/** Finished checking: delete the batch's photos, keep counts and reports. Cannot be undone. */
export const finishBatch = (id: number) =>
  apiFetch<Batch>(`/batches/${id}/finish`, { method: "POST" });

/** The desktop app deletes a batch's photos once it is checked; the dev dashboard keeps them. */
export const PHOTOS_DELETED_AFTER_CHECK = DESKTOP;

// ── The app's data on this computer (desktop app) ─────────────────────────────

export interface StorageBatch {
  id: number;
  name: string;
  status: string;
  photos_deleted: boolean;
  photos_folder: string;
  folder_exists: boolean;
  photos_bytes: number;
}

export interface StorageInfo {
  data_folder: string;
  photos_folder: string;
  total_bytes: number;
  photos_bytes: number;
  batches: StorageBatch[];
  platform: string;           // "win32" | "darwin" | ...
  can_uninstall: boolean;     // only the installed app can remove itself
}

export const getStorage = () => apiFetch<StorageInfo>("/app/storage");

/** Show the app's data folder (or a batch's photos folder) in File Explorer / Finder. */
export const openDataFolder = (opts: { batchId?: number; photos?: boolean } = {}) =>
  apiFetch<{ opened: string }>("/app/open-folder", {
    method: "POST",
    body: JSON.stringify({ batch_id: opts.batchId ?? null, photos: !!opts.photos }),
  });

/** Remove the app and all its data, then the app closes. Cannot be undone. */
export const uninstallApp = () => apiFetch<{ removes: string }>("/app/uninstall", { method: "POST" });

/** "1.2 GB" / "340 MB" / "12 KB" */
export function fmtBytes(b: number): string {
  if (b >= 1e9) return `${(b / 1e9).toFixed(1)} GB`;
  if (b >= 1e6) return `${Math.round(b / 1e6)} MB`;
  if (b >= 1e3) return `${Math.round(b / 1e3)} KB`;
  return `${b} bytes`;
}

/** "Finder" on a Mac, "File Explorer" on Windows */
export const fileBrowserName = (platform?: string) =>
  platform === "darwin" ? "Finder" : platform === "win32" ? "File Explorer" : "the file browser";

/** Rename a batch — returns the updated Batch. */
export const renameBatch = (id: number, name: string) =>
  apiFetch<Batch>(`/batches/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ name }),
  });

/** POST a form with XHR so we get upload progress events; resolves with the response text. */
function postForm(
  url: string,
  form: FormData,
  onLoaded: (loaded: number) => void,
): Promise<string> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onLoaded(e.loaded);
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(xhr.responseText);
      } else {
        // FastAPI errors are {"detail": "..."} — show just the message
        let message = xhr.responseText || xhr.statusText;
        try {
          const body = JSON.parse(xhr.responseText);
          if (typeof body?.detail === "string") message = body.detail;
        } catch { /* not JSON — keep the raw text */ }
        reject(new Error(message));
      }
    };
    xhr.onerror = () => reject(new Error("Upload failed — check the connection and that the backend is running"));
    xhr.ontimeout = () => reject(new Error("Upload timed out"));
    xhr.timeout = 0; // No timeout so large ZIPs can complete
    xhr.send(form);
  });
}

function parseUploadResult(text: string): UploadResult {
  try {
    const res = JSON.parse(text) as UploadResult;
    return { ...res, skipped: res.skipped ?? [] };
  } catch {
    throw new Error("Invalid JSON response from server");
  }
}

/** POST one group of files (field "files") and return the batch + skipped files. */
async function postFiles(
  url: string,
  files: File[],
  onLoaded: (loaded: number) => void,
): Promise<UploadResult> {
  const form = new FormData();
  files.forEach((f) => form.append("files", f));
  return parseUploadResult(await postForm(url, form, onLoaded));
}

/** Progress callback: overall percent, plus an optional line saying what is happening. */
export type UploadProgressFn = (pct: number, note?: string) => void;

/**
 * Upload images / ZIPs for a batch, reporting overall progress (0-100).
 *
 *  - On this machine / the LAN: one request straight to FastAPI on :8001
 *    (no Next.js body-size limit at all). Always the original photos.
 *  - From another computer: photos are made smaller in the browser first
 *    (see lib/shrink.ts), photos inside ZIPs included, and sent in groups of
 *    up to GROUP_BYTES through the page's own address; the backend adds each
 *    group to the same batch.
 *
 * The result's `skipped` lists every file the backend did not add (wrong type,
 * too big, corrupted…), merged across all the requests.
 */
export async function uploadImagesWithProgress(
  batchId: number,
  files: File[],
  onProgress: UploadProgressFn,
): Promise<UploadResult> {
  const total = files.reduce((a, f) => a + f.size, 0) || 1;
  if (isLocalNetwork()) {
    return postFiles(`${DIRECT_BACKEND}/api/batches/${batchId}/upload`, files, (loaded) => {
      onProgress(Math.min(100, Math.round((loaded / total) * 100)));
    });
  }
  return uploadShrunk(batchId, files, onProgress);
}

const SHRINK_WORKERS = 3;                       // photos shrunk at the same time
const MAX_AHEAD_BYTES = 120 * 1024 * 1024;      // shrunk but not yet sent: pause above this
const EARLY_SEND_BYTES = 8 * 1024 * 1024;       // send a smaller group when the line is idle
const mb = (b: number) => Math.round(b / 1e6).toLocaleString();

/**
 * Upload from another computer, with shrinking. Photos are shrunk a few at a
 * time while earlier ones are already uploading, so the connection is never idle.
 * Requests are sent one after another (the backend adds each to the batch).
 */
async function uploadShrunk(
  batchId: number,
  files: File[],
  onProgress: UploadProgressFn,
): Promise<UploadResult> {
  onProgress(0, "Opening files…");
  const { items, skipped } = await expandForUpload(files);
  if (!items.length) {
    throw new Error(
      "No valid image files found" +
      (skipped.length ? `. Skipped: ${skipped.slice(0, 5).map((s) => s.name).join(", ")}` : ""),
    );
  }
  const origTotal = items.reduce((a, i) => a + i.size, 0) || 1;

  let prepared = 0;        // items shrunk (or kept) so far
  let preparedBytes = 0;   // their bytes as sent
  let shrunk = 0;          // how many were actually made smaller
  let sent = 0;            // bytes fully uploaded
  let inFlight = 0;        // bytes of the current request sent so far
  let queued = 0;          // bytes waiting in the upload line
  let pendingJobs = 0;
  let lastPct = 0;
  let failure: unknown = null;
  let last: UploadResult | null = null;

  // Size estimate per kind of file: JPG/PNG shrink a lot, HEIC (already small)
  // much less, so one ratio for all would be far off whenever a ZIP happens to
  // start with HEICs.
  type Kind = "photo" | "heic" | "other";
  const kindOf = (i: UploadItem): Kind =>
    !i.shrinkable ? "other" : /\.hei[cf]$/i.test(i.name) ? "heic" : "photo";
  const left: Record<Kind, number> = { photo: 0, heic: 0, other: 0 };   // original bytes not prepared yet
  const doneIn: Record<Kind, number> = { photo: 0, heic: 0, other: 0 };
  const doneOut: Record<Kind, number> = { photo: 0, heic: 0, other: 0 };
  for (const i of items) left[kindOf(i)] += i.size;
  const GUESS: Record<Kind, number> = { photo: 0.15, heic: 0.4, other: 1 };  // before any is done
  const markPrepared = (i: UploadItem, outBytes: number) => {
    const k = kindOf(i);
    left[k] -= i.size;
    doneIn[k] += i.size;
    doneOut[k] += outBytes;
  };

  const report = () => {
    let est = preparedBytes;
    for (const k of ["photo", "heic", "other"] as Kind[]) {
      est += left[k] * (doneIn[k] ? doneOut[k] / doneIn[k] : GUESS[k]);
    }
    est = Math.max(1, est);
    lastPct = Math.max(lastPct, Math.min(99, Math.round(((sent + inFlight) / est) * 100)));
    const shrinking = prepared < items.length ? `Shrinking photos ${prepared} / ${items.length} · ` : "";
    onProgress(lastPct, `${shrinking}sent ${mb(sent + inFlight)} of ~${mb(est)} MB`);
  };

  let line: Promise<void> = Promise.resolve();
  const enqueue = (bytes: number, job: (onLoaded: (n: number) => void) => Promise<UploadResult>) => {
    queued += bytes;
    pendingJobs++;
    line = line.then(async () => {
      try {
        if (failure) return;
        const res = await job((n) => { inFlight = Math.min(n, bytes); report(); });
        last = res;
        skipped.push(...res.skipped);
        sent += bytes;
      } catch (e) {
        failure = e;
      } finally {
        inFlight = 0;
        queued -= bytes;
        pendingJobs--;
        report();
      }
    });
  };

  let group: File[] = [];
  let groupBytes = 0;
  const flush = () => {
    if (!group.length) return;
    const g = group;
    const bytes = groupBytes;
    group = [];
    groupBytes = 0;
    enqueue(bytes, (onLoaded) => postFiles(`${BASE}/batches/${batchId}/upload`, g, onLoaded));
  };
  const add = (f: File) => {
    if (f.size > GROUP_BYTES) {
      if (f.size > PROXY_MAX_BYTES) {
        failure ??= new Error(
          `${f.name} is too big to send from another computer (${mb(f.size)} MB, limit ${mb(PROXY_MAX_BYTES)} MB). ` +
          "Unzip it and upload the photos, or upload it on the computer running the dashboard.",
        );
        return;
      }
      enqueue(f.size, (onLoaded) => postFiles(`${BASE}/batches/${batchId}/upload`, [f], onLoaded));
      return;
    }
    if (group.length && groupBytes + f.size > GROUP_BYTES) flush();
    group.push(f);
    groupBytes += f.size;
    if (pendingJobs === 0 && groupBytes >= EARLY_SEND_BYTES) flush();  // don't leave the line idle
  };

  let next = 0;
  const worker = async () => {
    while (!failure) {
      const i = next++;
      if (i >= items.length) return;
      while (queued + groupBytes > MAX_AHEAD_BYTES && !failure) {
        await new Promise((r) => setTimeout(r, 200));
      }
      if (failure) return;
      const item = items[i];
      let blob: Blob;
      try {
        blob = await item.read();
      } catch {
        skipped.push({ name: item.name, reason: "corrupted or unreadable image" });
        prepared++;
        markPrepared(item, 0);
        report();
        continue;
      }
      let file = item.shrinkable ? await shrinkPhoto(blob, item.name) : null;
      if (file) shrunk++;
      else file = blob instanceof File && blob.name === item.name ? blob : new File([blob], item.name, { type: blob.type });
      prepared++;
      markPrepared(item, file.size);
      preparedBytes += file.size;
      add(file);
      report();
    }
  };
  try {
    await Promise.all(Array.from({ length: SHRINK_WORKERS }, worker));
  } catch (e) {
    failure ??= e;
  }
  flush();
  await line;
  if (failure) throw failure;
  if (!last) throw new Error("No valid image files found");
  onProgress(100, `Shrunk ${shrunk} of ${items.length} photos: ${mb(origTotal)} MB → ${mb(preparedBytes)} MB`);
  return {
    ...(last as UploadResult),
    skipped,
    shrink: { photos: items.length, shrunk, before: origTotal, after: preparedBytes },
  };
}

export const runInference = (batchId: number) =>
  apiFetch<Progress>(`/batches/${batchId}/run-inference`, { method: "POST" });

export const getBatchStatus = (batchId: number) =>
  apiFetch<Progress>(`/batches/${batchId}/status`);

/** Returns ImageListRow[] sorted needs-review-first, then most-eggs-first. */
export const listImages = (batchId: number) =>
  apiFetch<ImageListRow[]>(`/batches/${batchId}/images`);

export const getBatchSummary = (batchId: number) =>
  apiFetch<Summary>(`/batches/${batchId}/summary`);

/** Update the confidence threshold — returns the recomputed Summary. */
export const updateThreshold = (batchId: number, threshold: number) =>
  apiFetch<Summary>(`/batches/${batchId}/threshold`, {
    method: "PATCH",
    body: JSON.stringify({ confidence_threshold: threshold }),
  });

/** Change the EPG multiplier (Kato-Katz template size) — returns the recomputed Summary. */
export const updateEpgFactor = (batchId: number, epgFactor: number) =>
  apiFetch<Summary>(`/batches/${batchId}/epg-factor`, {
    method: "PATCH",
    body: JSON.stringify({ epg_factor: epgFactor }),
  });

/** Re-run overlap detection + cross-image dedup for the batch. */
interface DedupJob {
  state: "idle" | "running" | "done" | "error";
  result: DedupResult | null;
  error: string | null;
}

/** State of the batch's background dedup job (idle | running | done | error). */
export const getDedupStatus = (batchId: number) =>
  apiFetch<DedupJob>(`/batches/${batchId}/dedup`);

/** Poll until the batch's running dedup job finishes. */
export const waitForDedup = async (
  batchId: number,
  isCancelled: () => boolean = () => false,
): Promise<DedupResult | null> => {
  for (;;) {
    await new Promise((r) => setTimeout(r, 2000));
    if (isCancelled()) return null;
    const job = await getDedupStatus(batchId);
    if (job.state === "done" && job.result) return job.result;
    if (job.state === "error") throw new Error(job.error ?? "Dedup failed");
    if (job.state === "idle") throw new Error("Dedup job was lost (backend restarted?)");
  }
};

/**
 * Re-run overlap detection + dedup. The backend runs it as a background job
 * (it takes ~1-2 min on 200 images, longer than the Next.js proxy allows a
 * request to stay open), so this starts it and polls until it finishes.
 * If one is already running (e.g. the automatic one after YOLO), it waits for that.
 */
export const runDedup = async (
  batchId: number,
  isCancelled: () => boolean = () => false,
): Promise<DedupResult | null> => {
  const res = await fetch(`${BASE}/batches/${batchId}/dedup`, { method: "POST" });
  if (!res.ok && res.status !== 409) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(`${res.status}: ${text}`);
  }
  return waitForDedup(batchId, isCancelled);
};

/** Batch report: "xlsx" = formatted Excel (borders, colours), "csv" = plain text. */
export const downloadReport = async (batchId: number, format: "xlsx" | "csv" = "xlsx"): Promise<Blob> => {
  const res = await fetch(`${BASE}/batches/${batchId}/report.${format}`);
  if (!res.ok) throw new Error(`${res.status}: ${res.statusText}`);
  return res.blob();
};

/** The desktop app's window (backend/desktop.py) offers a native "Save as" dialog. */
type DesktopApi = {
  save_file: (name: string, base64: string) => Promise<string | null>;
  reveal_file?: (path: string) => Promise<boolean>;
  set_close_warning?: (on: boolean) => Promise<void>;
};

/** Desktop app: open File Explorer / Finder at a report that saveFile saved. */
export async function revealSavedFile(path: string): Promise<boolean> {
  return (await desktopApi()?.reveal_file?.(path)) ?? false;
}

/** Desktop app: ask before closing the window while an unfinished batch is open. */
export function setCloseWarning(on: boolean): void {
  desktopApi()?.set_close_warning?.(on)?.catch?.(() => {});
}
const desktopApi = (): DesktopApi | undefined =>
  typeof window !== "undefined"
    ? (window as unknown as { pywebview?: { api?: DesktopApi } }).pywebview?.api
    : undefined;

/**
 * Save a downloaded file: a "Save as" dialog in the desktop app, a normal browser download otherwise.
 * Returns where it was saved (desktop app only), or null if cancelled / not known.
 */
export async function saveFile(blob: Blob, filename: string): Promise<string | null> {
  const api = desktopApi();
  if (api?.save_file) {
    const bytes = new Uint8Array(await blob.arrayBuffer());
    let bin = "";
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    return (await api.save_file(filename, btoa(bin))) ?? null;
  }
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
  return null;
}

// ── Images ────────────────────────────────────────────────────────────────────

export const getImage = (imageId: number) =>
  apiFetch<ImageDetail>(`/images/${imageId}`);

/** Images overlapping this one, strongest first, with the shared-area outlines. */
export const getImageOverlaps = (imageId: number) =>
  apiFetch<OverlapPartner[]>(`/images/${imageId}/overlaps`);

/** Reviewer decision on an overlap; duplicate flags are recomputed at once. */
export const decideOverlap = (overlapId: number, status: OverlapStatus) =>
  apiFetch<{ overlap_id: number; status: OverlapStatus; duplicates_found: number }>(
    `/overlaps/${overlapId}`,
    { method: "PATCH", body: JSON.stringify({ status }) },
  );

/** Toggle the human-reviewed flag on an image. Returns the updated ImageOut. */
export const toggleImageCheck = (imageId: number) =>
  apiFetch<Image>(`/images/${imageId}/check`, { method: "PATCH" });

// ── Detections ────────────────────────────────────────────────────────────────

export const addDetection = (imageId: number, payload: DetectionCreate) =>
  apiFetch<Detection>(`/images/${imageId}/detections`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

/** Confirm a sub-threshold YOLO box — it counts as an egg from now on. */
export const confirmDetection = (detectionId: number) =>
  apiFetch<Detection>(`/detections/${detectionId}/confirm`, { method: "PATCH" });

/** Relabel a box as hookworm / trichuris — also confirms it (counts as that type). */
export const setDetectionType = (detectionId: number, eggType: EggType) =>
  apiFetch<Detection>(`/detections/${detectionId}/type`, {
    method: "PATCH",
    body: JSON.stringify({ egg_type: eggType }),
  });

/** Override: this box is not a duplicate — count it again. */
export const markNotDuplicate = (detectionId: number) =>
  apiFetch<Detection>(`/detections/${detectionId}/not-duplicate`, { method: "PATCH" });

export const deleteDetection = (detectionId: number) =>
  fetch(`${BASE}/detections/${detectionId}`, { method: "DELETE" });
