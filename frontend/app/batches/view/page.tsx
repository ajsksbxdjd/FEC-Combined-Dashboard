"use client";

import { Suspense, useEffect, useState, useCallback, useRef } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import {
  getBatchSummary,
  listImages,
  getImage,
  addDetection,
  confirmDetection,
  deleteDetection,
  updateThreshold,
  updateEpgFactor,
  renameBatch,
  getBatchStatus,
  downloadReport,
  saveFile,
  runDedup,
  getDedupStatus,
  waitForDedup,
  markNotDuplicate,
  getImageOverlaps,
  setDetectionType,
  finishBatch,
  setCloseWarning,
  getStorage,
  openDataFolder,
  fileBrowserName,
  PHOTOS_DELETED_AFTER_CHECK,
  type StorageBatch,
} from "@/lib/api";
import type {
  ImageListRow,
  ImageDetail,
  Detection,
  DetectionCreate,
  Summary,
  OverlapPartner,
  EggType,
} from "@/lib/types";
import {
  EGG_LABEL,
  EGG_TYPES,
  EPG_FACTOR_DEFAULT,
  EPG_FACTOR_MAX,
  EPG_FACTOR_MIN,
  fmtFactor,
  parseEpgFactor,
} from "@/lib/types";
import ImageAnnotator, { AnnotatorLegend } from "@/components/ImageAnnotator";
import OverlapCompare from "@/components/OverlapCompare";
import ImageListPanel from "@/components/ChecklistPanel";
import InlineEdit from "@/components/InlineEdit";
import SpeciesPanel from "@/components/SpeciesPanel";
import Tip from "@/components/Tip";
import SavedReportNote from "@/components/SavedReportNote";
import { Hash, Images, CheckCircle2, TrendingUp, Download, Plus, Loader2, AlertTriangle, ArrowLeftRight, FolderOpen } from "lucide-react";

// ── helpers ───────────────────────────────────────────────────────────────────
function fmtDuration(secs: number): string {
  const m = Math.floor(secs / 60);
  const s = Math.floor(secs % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

// ── helpers ───────────────────────────────────────────────────────────────────
function fmtConf(c: number | null) {
  return c !== null ? `${Math.round(c * 100)}%` : "manual";
}

const eggTypeOf = (d: Detection): EggType => (d.egg_type === "trichuris" ? "trichuris" : "hookworm");
const otherType = (t: EggType): EggType => (t === "hookworm" ? "trichuris" : "hookworm");

const EGG_BTN: Record<EggType, { on: string; dot: string }> = {
  hookworm:  { on: "bg-green-600 text-white", dot: "bg-green-500" },
  trichuris: { on: "bg-cyan-600 text-white",  dot: "bg-cyan-500"  },
};

// The batch is chosen by ?id= (/batches/view?id=5), not by the path, so the
// page can be exported as a plain file for the desktop app (npm run export).
// useSearchParams needs a Suspense boundary in an exported page.
/** "Finished checking?" — photos are deleted for good once the user says yes. */
function FinishDialog({
  batchName, photoCount, leaving, busy, error, onFinish, onKeepChecking, onLeaveLater,
}: {
  batchName: string;
  photoCount: number;
  leaving: boolean;          // opened by leaving the batch (vs. the Finish button)
  busy: boolean;
  error: string;
  onFinish: () => void;
  onKeepChecking: () => void;
  onLeaveLater: () => void;
}) {
  return (
    <div className="fixed inset-0 z-[200] flex items-center justify-center bg-slate-900/40 p-4" role="dialog" aria-modal="true">
      <div className="w-full max-w-md rounded-2xl bg-white shadow-xl p-6 space-y-4">
        <div className="flex items-start gap-3">
          <AlertTriangle size={22} strokeWidth={2.25} className="text-amber-500 flex-shrink-0 mt-0.5" />
          <div className="space-y-2">
            <h2 className="text-lg font-bold text-slate-900">Have you finished checking this batch?</h2>
            <p className="text-sm text-slate-600">
              The app does not keep photos. When you finish <span className="font-semibold">{batchName}</span>,
              its {photoCount} photo{photoCount !== 1 ? "s are" : " is"} deleted from the app to save space.
            </p>
            <p className="text-sm text-slate-600">
              The egg counts, EPG and the Excel / CSV report stay, but you won&apos;t be able to look at the
              photos or change the boxes again. <span className="font-semibold">This can&apos;t be undone.</span>
            </p>
          </div>
        </div>
        {error && <p className="text-sm text-red-600">{error}</p>}
        <div className="flex flex-col gap-2 pt-1">
          <button
            onClick={onFinish}
            disabled={busy}
            className="w-full px-4 py-2.5 text-sm font-semibold bg-red-600 text-white rounded-lg hover:bg-red-700 disabled:opacity-60 transition-colors"
          >
            {busy ? "Deleting photos…" : "Yes, I'm done – delete the photos"}
          </button>
          <button
            onClick={onKeepChecking}
            disabled={busy}
            className="w-full px-4 py-2.5 text-sm font-semibold bg-white text-slate-700 border border-gray-200 rounded-lg hover:bg-slate-50 transition-colors"
          >
            No, keep checking
          </button>
          {leaving && (
            <button
              onClick={onLeaveLater}
              disabled={busy}
              className="w-full px-4 py-2 text-sm font-semibold bg-amber-50 text-amber-800 border border-amber-300 rounded-lg hover:bg-amber-100 transition-colors"
            >
              Leave for now and finish later
              <span className="block text-xs font-normal text-amber-700">The photos stay on this computer until you finish</span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export default function DashboardPage() {
  return (
    <Suspense fallback={null}>
      <Dashboard />
    </Suspense>
  );
}

function Dashboard() {
  const id = useSearchParams().get("id") ?? "";
  const batchId = Number(id);
  const router = useRouter();

  const [summary, setSummary] = useState<Summary | null>(null);
  const [imageList, setImageList] = useState<ImageListRow[]>([]);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [imageDetail, setImageDetail] = useState<ImageDetail | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [addMode, setAddMode] = useState(false);
  const [addType, setAddType] = useState<EggType>("hookworm");  // egg type of drawn boxes
  const [thresholdInput, setThresholdInput] = useState("70");
  const [factorInput, setFactorInput] = useState(String(EPG_FACTOR_DEFAULT));
  const [factorError, setFactorError] = useState("");
  const [loading, setLoading] = useState(true);
  const [processing, setProcessing] = useState(false);
  const [processingProgress, setProcessingProgress] = useState({ done: 0, total: 0 });
  const [clientElapsed, setClientElapsed] = useState(0);
  const [inferCompleted, setInferCompleted] = useState<{ elapsed: number; total: number } | null>(null);
  const [error, setError] = useState("");
  // Overlap check (cross-image dedup) — runs automatically after YOLO.
  //   idle     : not running (finished earlier: the green bar still shows, from the summary)
  //   running  : in progress — counts may still go down
  //   finished : just finished while this page was open — counts are final
  //   error    : failed — offer a retry
  const [dedupState, setDedupState] = useState<"idle" | "running" | "finished" | "error">("idle");
  const [dedupError, setDedupError] = useState("");
  const [overlaps, setOverlaps] = useState<OverlapPartner[]>([]);
  const [showOverlaps, setShowOverlaps] = useState(true);
  const [compare, setCompare] = useState<{ partner: OverlapPartner; focus: number | null } | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const clientTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const clientElapsedRef = useRef(0);

  // ── background dedup (runs automatically after YOLO) ───────────────────────
  // The dashboard opens as soon as YOLO is done; if the overlap check is still
  // running, show that and refresh the counts when it finishes.
  const currentImageIdRef = useRef<number | null>(null);
  const unmountedRef = useRef(false);
  useEffect(() => {
    unmountedRef.current = false; // reset: React dev mode mounts effects twice
    return () => { unmountedRef.current = true; };
  }, []);

  // ── finishing a batch (desktop app) ───────────────────────────────────────
  // The app doesn't keep photos: once the batch is checked they are deleted and
  // only the counts and reports stay. Leaving a checked-but-unfinished batch asks
  // first; closing the window asks too (desktop.py), and deletes nothing.
  const [leaveTo, setLeaveTo] = useState<string | null>(null);   // modal open: where "leave" goes
  const [finishing, setFinishing] = useState(false);
  const [finishError, setFinishError] = useState("");
  const canFinish = PHOTOS_DELETED_AFTER_CHECK && !!summary && !summary.photos_deleted && !processing;
  const guardLeave = canFinish && dedupState !== "running";

  // This batch's photo folder: its size while kept, and proof it is gone once finished
  const [stored, setStored] = useState<{ batch: StorageBatch | null; platform: string } | null>(null);
  const photosDeleted = !!summary?.photos_deleted;
  useEffect(() => {
    if (!PHOTOS_DELETED_AFTER_CHECK || !summary) return;
    getStorage()
      .then((info) => setStored({ batch: info.batches.find((b) => b.id === batchId) ?? null, platform: info.platform }))
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [batchId, photosDeleted, !!summary]);

  useEffect(() => {
    setCloseWarning(canFinish);
    return () => setCloseWarning(false);
  }, [canFinish]);

  useEffect(() => {
    if (!guardLeave) return;
    const onClick = (e: MouseEvent) => {
      const a = (e.target as HTMLElement | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!a || e.defaultPrevented || e.button !== 0) return;
      const url = new URL(a.href, window.location.href);
      if (url.origin !== window.location.origin) return;
      if (url.pathname === window.location.pathname && url.search === window.location.search) return;
      e.preventDefault();
      e.stopPropagation();
      setFinishError("");
      setLeaveTo(url.pathname + url.search);
    };
    document.addEventListener("click", onClick, true);   // capture: before Next's <Link> navigates
    return () => document.removeEventListener("click", onClick, true);
  }, [guardLeave]);

  const handleFinish = async (thenGo: string | null) => {
    setFinishing(true);
    setFinishError("");
    try {
      await finishBatch(batchId);
      setLeaveTo(null);
      if (thenGo) router.push(thenGo);
      else setSummary((prev) => (prev ? { ...prev, photos_deleted: true } : prev));
    } catch (e) {
      setFinishError(e instanceof Error ? e.message : String(e));
    } finally {
      setFinishing(false);
    }
  };

  // Block browser page zoom (ctrl/cmd+wheel, trackpad pinch); image zoom is in ImageAnnotator
  useEffect(() => {
    const blockPageZoom = (e: WheelEvent) => {
      if (e.ctrlKey || e.metaKey) e.preventDefault();
    };
    const blockGesture = (e: Event) => e.preventDefault();
    document.addEventListener("wheel", blockPageZoom, { passive: false });
    document.addEventListener("gesturestart", blockGesture);
    document.addEventListener("gesturechange", blockGesture);
    return () => {
      document.removeEventListener("wheel", blockPageZoom);
      document.removeEventListener("gesturestart", blockGesture);
      document.removeEventListener("gesturechange", blockGesture);
    };
  }, []);

  // There is no manual "dedup" button: the check always runs by itself. This
  // follows a running check, and starts one for batches that never had it
  // (older batches, or a check lost when the backend restarted). `retry`
  // starts a new check after a failure.
  const watchDedup = useCallback(async (retry = false) => {
    const cancelled = () => unmountedRef.current;
    try {
      const job = await getDedupStatus(batchId);
      if (job.state !== "running" && !retry) {
        if (job.state === "error") {
          setDedupError(job.error ?? "Unknown error");
          setDedupState("error");
          return;
        }
        const s = await getBatchSummary(batchId);
        if (s.overlap_pairs !== null) return;   // already checked earlier
      }
      setDedupError("");
      setDedupState("running");
      const r = job.state === "running"
        ? await waitForDedup(batchId, cancelled)
        : await runDedup(batchId, cancelled);   // 409 = already started → just waits
      if (!r || cancelled()) return;
      const [s, imgs] = await Promise.all([getBatchSummary(batchId), listImages(batchId)]);
      setSummary(s);
      setImageList(imgs);  // also reloads the open image's boxes + overlaps
      const idx = imgs.findIndex((row) => row.id === currentImageIdRef.current);
      if (idx !== -1) setCurrentIndex(idx);
      setDedupState("finished");
    } catch (e) {
      if (cancelled()) return;
      setDedupError(e instanceof Error ? e.message : String(e));
      setDedupState("error");
    }
  }, [batchId]);

  // ── initial load ──────────────────────────────────────────────────────────
  const loadDashboard = useCallback(async () => {
    try {
      const [s, imgs] = await Promise.all([
        getBatchSummary(batchId),
        listImages(batchId),
      ]);
      setSummary(s);
      setImageList(imgs);
      setThresholdInput(String(Math.round(s.threshold * 100)));
      setFactorInput(fmtFactor(s.epg_factor));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [batchId]);

  useEffect(() => {
    // Check status first — if processing, show progress and poll
    getBatchStatus(batchId)
      .then((prog) => {
        if (prog.status === "processing") {
          setProcessing(true);
          setProcessingProgress({ done: prog.processed_count, total: prog.image_count });
          setLoading(false);

          // Start 1-second elapsed timer; use a ref so the done-handler reads current value
          clientElapsedRef.current = 0;
          setClientElapsed(0);
          clientTimerRef.current = setInterval(() => {
            clientElapsedRef.current += 1;
            setClientElapsed(clientElapsedRef.current);
          }, 1000);

          pollRef.current = setInterval(async () => {
            try {
              const s = await getBatchStatus(batchId);
              setProcessingProgress({ done: s.processed_count, total: s.image_count });
              if (s.status === "done") {
                clearInterval(pollRef.current!);   pollRef.current = null;
                clearInterval(clientTimerRef.current!); clientTimerRef.current = null;
                setInferCompleted({
                  elapsed: s.elapsed_seconds ?? clientElapsedRef.current,
                  total: s.image_count,
                });
                await loadDashboard();   // data arrives first
                setProcessing(false);    // then reveal the dashboard (no blank flash)
                watchDedup();            // overlap check continues in the background
              }
            } catch { /* keep polling */ }
          }, 1500);
        } else {
          loadDashboard().then(() => watchDedup());
        }
      })
      .catch(() => loadDashboard());

    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
      if (clientTimerRef.current) clearInterval(clientTimerRef.current);
    };
  }, [batchId, loadDashboard, watchDedup]);

  // ── load image detail when selection changes ──────────────────────────────
  useEffect(() => {
    if (imageList.length === 0) return;
    const row = imageList[currentIndex];
    if (!row) return;
    currentImageIdRef.current = row.id;
    setSelectedId(null);
    getImage(row.id).then(setImageDetail).catch(console.error);
    getImageOverlaps(row.id).then(setOverlaps).catch(() => setOverlaps([]));
  }, [currentIndex, imageList]);

  // ── detection handlers ────────────────────────────────────────────────────
  // Re-read list + summary (counts per egg type), keeping the same image selected
  const refreshCounts = async () => {
    const currentId = imageList[currentIndex]?.id;
    const [imgs, s] = await Promise.all([listImages(batchId), getBatchSummary(batchId)]);
    setImageList(imgs);
    setSummary(s);
    const newIdx = currentId ? imgs.findIndex((r) => r.id === currentId) : -1;
    if (newIdx !== -1) setCurrentIndex(newIdx);
  };

  const handleAdd = async (payload: Omit<DetectionCreate, "egg_type">) => {
    if (!imageDetail) return;
    const det = await addDetection(imageDetail.id, { ...payload, egg_type: addType });
    setImageDetail((prev) => prev ? { ...prev, detections: [...prev.detections, det] } : prev);
    await refreshCounts();
  };

  // Relabel a box as the other egg type (also confirms it). Duplicate flags
  // are recomputed by the backend, so reload the image's boxes too.
  const handleSetType = async (detId: number, eggType: EggType) => {
    await setDetectionType(detId, eggType);
    setSelectedId(detId);
    await refreshKeepingImage();
  };

  const handleDelete = async (detId: number) => {
    await deleteDetection(detId);
    setSelectedId(null);
    setImageDetail((prev) =>
      prev ? { ...prev, detections: prev.detections.map((d) => d.id === detId ? { ...d, is_deleted: true } : d) } : prev
    );
    // Refresh list/summary so counts + ordering are accurate
    const [imgs, s] = await Promise.all([listImages(batchId), getBatchSummary(batchId)]);
    setImageList(imgs);
    setSummary(s);
    // Keep selection on the same image by id
    const currentId = imageList[currentIndex]?.id;
    if (currentId) {
      const newIdx = imgs.findIndex((r) => r.id === currentId);
      if (newIdx !== -1) setCurrentIndex(newIdx);
    }
  };

  const handleConfirm = async (detId: number) => {
    const det = await confirmDetection(detId);
    setSelectedId(null);
    setImageDetail((prev) =>
      prev ? { ...prev, detections: prev.detections.map((d) => d.id === detId ? det : d) } : prev
    );
    const [imgs, s] = await Promise.all([listImages(batchId), getBatchSummary(batchId)]);
    setImageList(imgs);
    setSummary(s);
    const currentId = imageList[currentIndex]?.id;
    if (currentId) {
      const newIdx = imgs.findIndex((r) => r.id === currentId);
      if (newIdx !== -1) setCurrentIndex(newIdx);
    }
  };

  // ── refresh list + summary + current image, keeping the same image selected ─
  const refreshKeepingImage = async () => {
    const currentId = imageList[currentIndex]?.id;
    const [imgs, s] = await Promise.all([listImages(batchId), getBatchSummary(batchId)]);
    setImageList(imgs);
    setSummary(s);
    const newIdx = currentId ? imgs.findIndex((r) => r.id === currentId) : -1;
    if (newIdx !== -1) setCurrentIndex(newIdx);
    if (currentId) {
      const [detail, ovs] = await Promise.all([
        getImage(currentId),
        getImageOverlaps(currentId).catch(() => [] as OverlapPartner[]),
      ]);
      setImageDetail(detail);
      setOverlaps(ovs);
      // keep an open compare panel in sync with the new status / counts
      setCompare((prev) => {
        if (!prev) return prev;
        const fresh = ovs.find((o) => o.overlap_id === prev.partner.overlap_id);
        return fresh ? { ...prev, partner: fresh } : prev;
      });
    }
  };

  // ── overlap compare ───────────────────────────────────────────────────────
  const openCompareForDuplicate = (det: Detection) => {
    if (det.duplicate_of_image_id == null) return;
    const partner =
      overlaps.find((o) => o.image_id === det.duplicate_of_image_id) ??
      // Linked through a third image of the same overlap group: no direct outline
      {
        overlap_id: 0,
        image_id: det.duplicate_of_image_id,
        filename: det.duplicate_of_filename ?? `image ${det.duplicate_of_image_id}`,
        inliers: 0,
        strength: "weak" as const,
        status: "auto" as const,
        region_here: [],
        region_there: [],
        matches: [],
      };
    setCompare({ partner, focus: det.id });
  };

  const openImageById = (imageId: number) => {
    const idx = imageList.findIndex((r) => r.id === imageId);
    if (idx !== -1) {
      setCompare(null);
      setCurrentIndex(idx);
      setSelectedId(null);
      setAddMode(false);
    }
  };

  const handleNotDuplicate = async (detId: number) => {
    const det = await markNotDuplicate(detId);
    setSelectedId(null);
    setImageDetail((prev) =>
      prev ? { ...prev, detections: prev.detections.map((d) => d.id === detId ? { ...d, ...det } : d) } : prev
    );
    await refreshKeepingImage();
  };

  // ── threshold change ──────────────────────────────────────────────────────
  const handleThresholdApply = async () => {
    const pct = parseFloat(thresholdInput);
    if (isNaN(pct) || pct < 0 || pct > 100) return;
    try {
      const newSummary = await updateThreshold(batchId, pct / 100);
      setSummary(newSummary);
      const imgs = await listImages(batchId);
      // Preserve the currently-viewed image by ID (list order may change)
      const currentId = imageList[currentIndex]?.id;
      const newIdx = currentId ? imgs.findIndex((r) => r.id === currentId) : -1;
      const finalIdx = newIdx !== -1 ? newIdx : 0;
      setImageList(imgs);
      setCurrentIndex(finalIdx);
    } catch (e) {
      console.error("Threshold update failed", e);
    }
  };

  // ── EPG multiplier change (kits with other template sizes) ────────────────
  const handleFactorApply = async () => {
    const f = parseEpgFactor(factorInput);
    if (f === null) {
      setFactorError(`Enter a number from ${EPG_FACTOR_MIN} to ${EPG_FACTOR_MAX}`);
      return;
    }
    setFactorError("");
    try {
      const newSummary = await updateEpgFactor(batchId, f);
      setSummary(newSummary);
      setFactorInput(fmtFactor(newSummary.epg_factor));
    } catch (e) {
      setFactorError(e instanceof Error ? e.message : String(e));
    }
  };

  // ── report download (Excel or CSV) ────────────────────────────────────────
  const [savedPath, setSavedPath] = useState<string | null>(null);
  const handleDownload = async (format: "xlsx" | "csv") => {
    try {
      const blob = await downloadReport(batchId, format);
      const where = await saveFile(blob, `batch-${batchId}-${summary?.batch_name?.replace(/\s+/g, "_") ?? ""}.${format}`);
      if (where) setSavedPath(where);
    } catch (e) {
      alert(`Download failed: ${e instanceof Error ? e.message : String(e)}`);
    }
  };

  // ── selected detection info ────────────────────────────────────────────────
  const selectedDet: Detection | undefined = selectedId != null
    ? imageDetail?.detections.find((d) => d.id === selectedId && !d.is_deleted)
    : undefined;

  const threshold = summary ? summary.threshold : 0.70;

  // Same rule as backend scoring.needs_review: below threshold, or contested (also looks like Ascaris)
  const isNeedsReview = (d: Detection) =>
    !d.is_duplicate && d.source === "yolo" && !d.is_confirmed && d.confidence !== null &&
    (d.confidence < threshold || d.is_contested || d.is_unconfirmed);

  // ── loading / error states ────────────────────────────────────────────────
  if (loading) {
    return (
      <div className="flex items-center justify-center h-[calc(100vh-64px)]">
        <div className="h-8 w-8 rounded-full border-4 border-blue-600 border-t-transparent animate-spin" />
      </div>
    );
  }

  if (processing) {
    const { done, total } = processingProgress;
    const pct = total > 0 ? Math.round((done / total) * 100) : 0;

    // Show "Completed in X:XX" while loadDashboard() resolves
    if (inferCompleted) {
      return (
        <div className="flex flex-col items-center justify-center gap-3 h-[calc(100vh-64px)]">
          <p className="text-base font-semibold text-slate-900 tabular-nums">
            Completed in {fmtDuration(inferCompleted.elapsed)} · {inferCompleted.total} images
          </p>
          <p className="text-xs text-slate-400">Loading dashboard…</p>
        </div>
      );
    }

    return (
      <div className="flex flex-col items-center justify-center gap-6 h-[calc(100vh-64px)]">
        <div className="h-10 w-10 rounded-full border-[3px] border-blue-600 border-t-transparent animate-spin" />
        <div className="text-center">
          <p className="text-base font-semibold text-slate-900">Running YOLOv8 detection…</p>
          <p className="text-sm text-slate-500 mt-1 tabular-nums">
            {total > 0 ? `${done} / ${total} images` : "Starting…"}
            {clientElapsed > 0 && <span className="ml-2 text-slate-400">· {fmtDuration(clientElapsed)}</span>}
          </p>
        </div>
        <div className="w-72 bg-slate-100 rounded-full h-2">
          <div className="bg-blue-600 h-2 rounded-full transition-all duration-500" style={{ width: `${pct}%` }} />
        </div>
        <p className="text-xs text-slate-400">Dashboard will open automatically when complete</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex flex-col items-center gap-4 py-20">
        <p className="text-red-600">{error}</p>
        <Link href="/batches" className="text-sm text-blue-600 hover:underline">← Back to workspace</Link>
      </div>
    );
  }

  if (!summary || imageList.length === 0) {
    return (
      <div className="flex flex-col items-center gap-4 py-20 text-slate-500">
        <p>No images found in this batch.</p>
        <Link href="/batches" className="text-sm text-blue-600 hover:underline">← Back to workspace</Link>
      </div>
    );
  }

  // Finished batch: photos are gone, show the results and the reports only
  if (summary.photos_deleted) {
    return (
      <div className="flex flex-col bg-slate-50 min-h-[calc(100vh-64px)]">
        <div className="flex items-center gap-4 px-6 py-4 bg-white border-b border-gray-200">
          <span className="inline-flex flex-shrink-0">
            <Link href="/batches" className="text-xs text-slate-400 hover:text-slate-600 transition-colors">
              ← Back
            </Link>
          </span>
          <h1 className="text-[28px] font-bold text-slate-900 tracking-tight truncate flex-1 min-w-0 leading-tight">
            {summary.batch_name}
          </h1>
          <span className="inline-flex flex-shrink-0">
            <button
              onClick={() => handleDownload("xlsx")}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors"
            >
              <Download size={13} strokeWidth={2} />
              Excel
            </button>
          </span>
          <span className="inline-flex flex-shrink-0">
            <button
              onClick={() => handleDownload("csv")}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-white text-slate-600 border border-gray-200 rounded-lg hover:bg-slate-50 transition-colors"
            >
              CSV
            </button>
          </span>
          {savedPath && <SavedReportNote path={savedPath} onClose={() => setSavedPath(null)} />}
        </div>
        <div className="flex items-center gap-3 px-6 py-3 bg-slate-100 border-b border-gray-200">
          <CheckCircle2 size={18} strokeWidth={2.25} className="text-slate-500 flex-shrink-0" />
          <div className="text-sm text-slate-700 flex-1 min-w-0">
            <p>
              <span className="font-semibold">Finished.</span> This batch&apos;s photos were deleted after checking.
              The counts below and the Excel / CSV report are kept.
            </p>
            {stored?.batch && (
              <p className="mt-0.5 text-xs text-slate-500 break-all">
                {stored.batch.folder_exists
                  ? <span className="text-red-600">Some files are still in {stored.batch.photos_folder}.</span>
                  : <>Its photo folder <span className="font-mono">{stored.batch.photos_folder}</span> no longer exists.</>}
              </p>
            )}
          </div>
          {stored?.batch && (
              <button
                onClick={() => openDataFolder({ batchId }).catch(() => {})}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-white text-slate-700 border border-gray-300 rounded-lg hover:bg-slate-50 flex-shrink-0"
              >
                <FolderOpen size={14} strokeWidth={2} />
                Check in {fileBrowserName(stored.platform)}
              </button>
          )}
        </div>
        <div className="px-6 py-5 space-y-4">
          <div className="grid grid-cols-3 gap-4">
            {([
              ["Total Eggs (both)", summary.total_eggs.toLocaleString()],
              ["Images", summary.image_count.toLocaleString()],
              ["Images with eggs", summary.positive_count.toLocaleString()],
            ] as const).map(([label, value]) => (
              <div key={label} className="border border-gray-200 rounded-xl px-5 py-4 bg-white">
                <p className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider mb-1">{label}</p>
                <p className="text-[32px] font-bold tabular-nums leading-none text-blue-600">{value}</p>
              </div>
            ))}
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {summary.species.map((sp) => (
              <SpeciesPanel key={sp.key} species={sp} factor={summary.epg_factor} updating={false} />
            ))}
          </div>
          <p className="text-xs text-slate-500 tabular-nums">
            EPG = eggs of that type × {fmtFactor(summary.epg_factor)} · threshold {Math.round(summary.threshold * 100)}%
            {summary.overlap_pairs !== null && <> · {summary.duplicate_count} duplicate eggs excluded across {summary.overlap_pairs} overlapping photo pairs</>}
          </p>
        </div>
      </div>
    );
  }

  const currentRow = imageList[currentIndex];
  const totalReview = imageList.reduce((a, r) => a + r.review_count, 0);

  return (
    <div className="flex flex-col bg-slate-50">
      {leaveTo !== null && (
        <FinishDialog
          batchName={summary.batch_name}
          photoCount={summary.image_count}
          leaving={leaveTo !== ""}
          busy={finishing}
          error={finishError}
          onFinish={() => handleFinish(leaveTo || null)}
          onKeepChecking={() => setLeaveTo(null)}
          onLeaveLater={() => { const to = leaveTo; setLeaveTo(null); if (to) router.push(to); }}
        />
      )}

      {/* ── 1. Top toolbar ───────────────────────────────────────────────── */}
      <div className="flex items-center gap-4 px-6 py-4 bg-white border-b border-gray-200 flex-shrink-0">
        <span className="inline-flex flex-shrink-0">
          <Link
            href="/batches"
            className="text-xs text-slate-400 hover:text-slate-600 transition-colors"
          >
            ← Back
          </Link>
        </span>

        <h1 className="text-[28px] font-bold text-slate-900 tracking-tight truncate flex-1 min-w-0 leading-tight">
          <InlineEdit
            value={summary.batch_name}
            onSave={async (name) => {
              const updated = await renameBatch(batchId, name);
              setSummary((prev) => prev ? { ...prev, batch_name: updated.name } : prev);
            }}
            displayClassName="text-[28px] font-bold text-slate-900 tracking-tight leading-tight"
            inputClassName="text-[28px] font-bold text-slate-900 tracking-tight leading-tight bg-transparent border-b-2 border-blue-500 focus:outline-none w-full"
          />
        </h1>

        {/* Threshold control */}
        <div className="flex items-center gap-2 flex-shrink-0">
          <Tip text="Boxes the app is at least this sure of count as eggs by themselves. Less sure boxes turn yellow for you to check.">
            <label className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider whitespace-nowrap cursor-help">
              Threshold
            </label>
          </Tip>
          <div className="flex items-center border border-gray-200 rounded-lg overflow-hidden focus-within:ring-2 focus-within:ring-blue-600 bg-white">
            <input
              type="number"
              min={0}
              max={100}
              value={thresholdInput}
              onChange={(e) => setThresholdInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleThresholdApply()}
              className="w-16 px-2 py-1.5 text-sm text-slate-900 focus:outline-none tabular-nums"
            />
            <span className="pr-2 text-sm text-slate-400">%</span>
          </div>
            <button
              onClick={handleThresholdApply}
              className="px-3 py-1.5 text-xs font-semibold bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors"
            >
              Apply
            </button>
        </div>

        {/* Download report: formatted Excel (main) or plain CSV */}
        <span className="inline-flex flex-shrink-0">
          <button
            onClick={() => handleDownload("xlsx")}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors"
          >
            <Download size={13} strokeWidth={2} />
            Excel
          </button>
        </span>
        <span className="inline-flex flex-shrink-0">
          <button
            onClick={() => handleDownload("csv")}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-white text-slate-600 border border-gray-200 rounded-lg hover:bg-slate-50 transition-colors"
          >
            CSV
          </button>
        </span>
        {savedPath && <SavedReportNote path={savedPath} onClose={() => setSavedPath(null)} />}
        {canFinish && (
          <span className="inline-flex flex-shrink-0">
            <button
              onClick={() => { setFinishError(""); setLeaveTo(""); }}
              disabled={dedupState === "running"}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-bold bg-green-600 text-white rounded-lg shadow-sm ring-2 ring-green-600/20 hover:bg-green-700 disabled:opacity-50 transition-colors"
            >
              <CheckCircle2 size={16} strokeWidth={2.25} />
              Finish batch
            </button>
          </span>
        )}
      </div>

      {/* ── 1b. Overlap check status ─────────────────────────────────────── */}
      {dedupState === "running" && (
        <div className="flex items-center gap-3 px-6 py-3 bg-blue-50 border-b border-blue-200 flex-shrink-0">
          <Loader2 size={18} strokeWidth={2.25} className="text-blue-600 animate-spin flex-shrink-0" />
          <div className="text-sm text-blue-900">
            <p className="font-semibold">Checking for overlapping images…</p>
            <p className="text-xs text-blue-800/80">
              The same egg can appear in two overlapping photos. Total eggs and EPG may still go down
              until this finishes (usually 1–3 min; longer for big batches). You can keep reviewing meanwhile.
            </p>
          </div>
        </div>
      )}
      {/* Stays up once the check is done (this visit or earlier), so the status is always at the top */}
      {(dedupState === "finished" || (dedupState === "idle" && summary.overlap_pairs !== null)) && (
        <div className="flex items-center gap-3 px-6 py-3 bg-green-50 border-b border-green-200 flex-shrink-0">
          <CheckCircle2 size={18} strokeWidth={2.25} className="text-green-600 flex-shrink-0" />
          <div className="text-sm text-green-900 flex-1">
            <p className="font-semibold">Overlap check finished — Total eggs and EPG are final.</p>
            <p className="text-xs text-green-800/80 tabular-nums">
              {summary.duplicate_count} duplicate egg{summary.duplicate_count !== 1 ? "s" : ""} excluded
              across {summary.overlap_pairs ?? 0} overlapping image pair{summary.overlap_pairs !== 1 ? "s" : ""}.
            </p>
          </div>
        </div>
      )}
      {dedupState === "error" && (
        <div className="flex items-center gap-3 px-6 py-3 bg-red-50 border-b border-red-200 flex-shrink-0">
          <AlertTriangle size={18} strokeWidth={2.25} className="text-red-600 flex-shrink-0" />
          <div className="text-sm text-red-900 flex-1 min-w-0">
            <p className="font-semibold">Overlap check failed — eggs seen in two overlapping images may be counted twice.</p>
            <p className="text-xs text-red-800/80 truncate">{dedupError}</p>
          </div>
          <button
            onClick={() => watchDedup(true)}
            className="px-3 py-1.5 text-xs font-semibold bg-red-600 text-white rounded-lg hover:bg-red-700 transition-colors flex-shrink-0"
          >
            Try again
          </button>
        </div>
      )}

      {/* ── 2. Dashboard header ──────────────────────────────────────────── */}
      <div className="px-6 py-5 bg-white border-b border-gray-200 flex-shrink-0 space-y-4">

        {/* Metric cards — neutral tint, accent blue numbers */}
        <div className="grid grid-cols-4 gap-4">
          {([
            { label: "Total Eggs (both)", Icon: Hash,         value: summary.total_eggs.toLocaleString(), pending: true },
            { label: "Images",            Icon: Images,       value: summary.image_count.toLocaleString(), pending: false },
            { label: "Boxes to Review",   Icon: CheckCircle2, value: totalReview.toLocaleString(), pending: false },
            {
              label: "Avg Confidence",
              Icon:  TrendingUp,
              value: summary.avg_confidence !== null
                ? `${Math.round(summary.avg_confidence * 100)}%`
                : "—",
              pending: false,
            },
          ] as const).map(({ label, Icon, value, pending }) => (
            <div key={label} className="border border-gray-200 rounded-xl px-5 py-4 bg-slate-50">
              <div className="flex items-center gap-1.5 mb-1">
                <Icon size={13} strokeWidth={1.75} className="text-slate-400" />
                <p className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider">{label}</p>
                {pending && dedupState === "running" && (
                  <span
                    className="ml-auto inline-flex items-center gap-1 text-[10px] font-medium text-blue-700 bg-blue-50 border border-blue-200 px-1.5 py-px rounded-full"
                  >
                    <Loader2 size={10} strokeWidth={2.5} className="animate-spin" />
                    updating
                  </span>
                )}
              </div>
              <p className={`text-[32px] font-bold tabular-nums leading-none ${
                label === "Boxes to Review" && totalReview > 0 ? "text-amber-600" : "text-blue-600"
              }`}>
                {value}
              </p>
            </div>
          ))}
        </div>

        {/* Infection intensity — one panel per egg type, each with its own WHO scale */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {summary.species.map((sp) => (
            <SpeciesPanel key={sp.key} species={sp} factor={summary.epg_factor} updating={dedupState === "running"} />
          ))}
        </div>

        {/* Shared status lines */}
        <div className="space-y-1">
          {summary.failed_images > 0 && (
            <p className="text-sm font-semibold text-red-700 tabular-nums">
              ⚠ {summary.failed_images} image{summary.failed_images !== 1 ? "s" : ""} could not be
              processed by the detector. Look for &quot;Could not process&quot; in the image list.
            </p>
          )}
          {/* EPG multiplier: editable, since kits with other template sizes use other numbers */}
          <div className="flex items-center gap-2 flex-wrap text-xs text-slate-500">
              <label htmlFor="epg-factor-edit">EPG = eggs of that type ×</label>
            <input
              id="epg-factor-edit"
              type="number"
              inputMode="decimal"
              min={EPG_FACTOR_MIN}
              max={EPG_FACTOR_MAX}
              step="any"
              value={factorInput}
              onChange={(e) => { setFactorInput(e.target.value); setFactorError(""); }}
              onKeyDown={(e) => e.key === "Enter" && handleFactorApply()}
              className="w-20 rounded-md border border-gray-200 bg-white px-2 py-1 text-xs text-slate-900 tabular-nums focus:outline-none focus:ring-2 focus:ring-blue-600"
            />
            {factorInput !== fmtFactor(summary.epg_factor) && (
              <button
                onClick={handleFactorApply}
                className="px-2.5 py-1 text-xs font-semibold bg-blue-600 text-white rounded-md hover:bg-blue-700 transition-colors"
              >
                Apply
              </button>
            )}
            <span>
              {summary.epg_factor === EPG_FACTOR_DEFAULT
                ? "(Kato-Katz, 41.7 mg template)"
                : "(multiplier set for this kit; standard 41.7 mg template is 24)"}
            </span>
            {factorError && <span className="text-red-600">{factorError}</span>}
          </div>
        </div>
      </div>

      {/* ── 3. Review body ───────────────────────────────────────────────── */}
      <div className="flex">

        {/* Image list panel — sticks at the top of the viewport, independently scrollable */}
        <div className="w-64 flex-shrink-0 bg-white border-r border-gray-200 flex flex-col sticky top-0 self-start h-screen overflow-hidden">
          <ImageListPanel
            images={imageList}
            currentIndex={currentIndex}
            onSelect={(idx) => { setCurrentIndex(idx); setSelectedId(null); setAddMode(false); }}
          />
        </div>

        {/* Annotator area — grows with the image; page scrolls */}
        <div className="flex-1 flex flex-col min-w-0">

          {/* Per-image top bar — sticks at the top of the image column */}
          <div className="sticky top-0 z-[60] flex items-center justify-between px-4 py-2 bg-white border-b-2 border-gray-200 shadow-sm gap-3">
            <div className="flex items-center gap-2 min-w-0">
              <p className="text-sm font-medium text-slate-900 truncate">
                {currentRow?.filename ?? ""}
              </p>
              <span className="inline-flex flex-shrink-0">
                <span className="text-xs text-slate-400 tabular-nums">
                  {currentIndex + 1}/{imageList.length}
                </span>
              </span>
              <span className="flex-shrink-0 text-[10px] font-medium bg-green-50 text-green-700 px-2 py-0.5 rounded-full tabular-nums">
                {currentRow?.hookworm_count ?? 0} Hookworm
              </span>
              <span className="flex-shrink-0 text-[10px] font-medium bg-cyan-50 text-cyan-700 px-2 py-0.5 rounded-full tabular-nums">
                {currentRow?.trichuris_count ?? 0} Trichuris
              </span>
              {currentRow?.needs_review && (
                <span className="flex-shrink-0 text-[10px] font-medium bg-amber-50 text-amber-600 border border-amber-200 px-2 py-0.5 rounded-full tabular-nums">
                  ⚠ {currentRow.review_count}
                </span>
              )}
              {(currentRow?.duplicate_count ?? 0) > 0 && (
                <Tip text="Eggs also seen in an overlapping photo: counted there, not here" className="flex-shrink-0">
                  <span className="text-[10px] font-medium bg-slate-100 text-slate-500 border border-slate-200 px-2 py-0.5 rounded-full tabular-nums">
                    {currentRow!.duplicate_count} dup
                  </span>
                </Tip>
              )}
            </div>

            <div className="flex items-center gap-2 flex-shrink-0">
                <button
                  onClick={() => { setCurrentIndex((i) => Math.max(0, i - 1)); setSelectedId(null); }}
                  disabled={currentIndex === 0}
                  className="text-xs px-3 py-1.5 bg-slate-100 text-slate-600 rounded-lg hover:bg-slate-200 disabled:opacity-40 transition-colors"
                >
                  ← Prev
                </button>
                <button
                  onClick={() => { setCurrentIndex((i) => Math.min(imageList.length - 1, i + 1)); setSelectedId(null); }}
                  disabled={currentIndex >= imageList.length - 1}
                  className="text-xs px-3 py-1.5 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-40 transition-colors"
                >
                  Next →
                </button>
              <button
                onClick={() => { setAddMode((m) => !m); setSelectedId(null); }}
                className={`inline-flex items-center gap-1 text-xs px-3 py-1.5 rounded-lg font-medium transition-colors ${
                  addMode
                    ? "bg-blue-100 text-blue-700 ring-1 ring-blue-400"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                {addMode ? "✏ Add mode ON" : <><Plus size={13} strokeWidth={2.5} />Add box</>}
              </button>
              {addMode && (
                <div className="flex items-center rounded-lg border border-gray-200 overflow-hidden">
                  {EGG_TYPES.map((t) => (
                    <button
                      key={t}
                      onClick={() => setAddType(t)}
                      className={`inline-flex items-center gap-1.5 text-xs px-2.5 py-1.5 font-medium transition-colors ${
                        addType === t ? EGG_BTN[t].on : "bg-white text-slate-600 hover:bg-slate-50"
                      }`}
                    >
                      <span className={`inline-block w-2 h-2 rounded-sm ${addType === t ? "bg-white" : EGG_BTN[t].dot}`} />
                      {EGG_LABEL[t]}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Overlap strip — which other images share area with this one */}
          {overlaps.length > 0 && (
            <div className="flex items-center gap-2 px-4 py-2 bg-violet-50 border-b border-violet-200 text-xs flex-wrap">
                <span className="font-semibold text-violet-700">⧉ Overlaps with</span>
              {overlaps.map((o) => (
                <button
                  key={o.image_id}
                  onClick={() => setCompare({ partner: o, focus: null })}
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border font-medium max-w-[260px] ${
                    o.status === "rejected"
                      ? "bg-slate-50 border-slate-300 text-slate-400 line-through hover:bg-slate-100"
                      : o.strength === "weak" && o.status === "auto"
                      ? "bg-amber-50 border-amber-300 text-amber-700 hover:bg-amber-100"
                      : "bg-white border-violet-300 text-violet-700 hover:bg-violet-100"
                  }`}
                >
                  <span className="truncate">{o.filename}</span>
                  {o.status === "confirmed" && <span className="text-green-600 no-underline">✓</span>}
                  {o.status === "auto" && o.strength === "weak" && <span>⚠</span>}
                </button>
              ))}
              {overlaps.some((o) => o.status === "auto" && o.strength === "weak") && (
                <Tip text="The app isn't sure these photos overlap. Compare them and confirm or reject.">
                  <span className="text-amber-700 cursor-help">⚠ weak match</span>
                </Tip>
              )}
              <span className="inline-flex ml-auto">
              <label className="flex items-center gap-1.5 text-violet-700 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={showOverlaps}
                  onChange={(e) => setShowOverlaps(e.target.checked)}
                  className="accent-violet-600"
                />
                Shade shared areas
              </label>
              </span>
            </div>
          )}

          {/* Image area — zoom/pan stays inside the annotator viewport */}
          <div className="bg-gray-50">
            {imageDetail ? (
              <ImageAnnotator
                imageSrc={`/uploads/${batchId}/${currentRow?.filename}`}
                knownUnreadable={currentRow?.inference_failed}
                detections={imageDetail.detections}
                threshold={threshold}
                addMode={addMode}
                selectedId={selectedId}
                onSelectDetection={setSelectedId}
                onAddDetection={handleAdd}
                onDeleteDetection={handleDelete}
                hideLegend
                overlapRegions={
                  showOverlaps
                    ? overlaps
                        .filter((o) => o.status !== "rejected")
                        .map((o) => ({ key: o.image_id, points: o.region_here, label: `also in ${o.filename}` }))
                    : []
                }
              />
            ) : (
              <div className="flex items-center justify-center min-h-48">
                <div className="h-8 w-8 rounded-full border-4 border-blue-600 border-t-transparent animate-spin" />
              </div>
            )}
          </div>

          {/* Color legend — outside the image so it never covers eggs */}
          <div className="px-4 py-2 bg-white border-t border-gray-200">
            <AnnotatorLegend
              showOverlap={showOverlaps && overlaps.some((o) => o.status !== "rejected")}
              className="text-slate-600"
              hint={
                selectedDet
                  ? undefined
                  : addMode
                  ? `Draw a box to add a ${EGG_LABEL[addType]} egg · scroll wheel zooms the image`
                  : "Click a box to select · scroll wheel zooms the image · drag to pan when zoomed"
              }
            />
          </div>

          {/* Selected-box action bar — sticks to bottom so it's always reachable */}
          {selectedDet && (
            <div className="sticky bottom-0 z-10 flex items-center justify-between px-4 py-3 bg-white border-t border-gray-200">
              <div className="flex items-center gap-3">
                <div className={`w-3 h-3 rounded-sm flex-shrink-0 ${
                  selectedDet.is_duplicate
                    ? "bg-slate-400"
                    : isNeedsReview(selectedDet)
                    ? "bg-amber-400"
                    : selectedDet.source === "manual"
                    ? "bg-blue-600"
                    : EGG_BTN[eggTypeOf(selectedDet)].dot
                }`} />
                <div>
                  <p className="text-xs font-semibold text-slate-900">
                    {EGG_LABEL[eggTypeOf(selectedDet)]} egg · {selectedDet.source === "manual" ? "manual annotation" : "YOLO detection"}
                  </p>
                  <p className="text-xs text-slate-400 tabular-nums">
                    Confidence: {fmtConf(selectedDet.confidence)}
                    {isNeedsReview(selectedDet) && (
                      selectedDet.is_contested
                        ? selectedDet.contested_by === "ascaris"
                          ? ` · also looks like Ascaris (${fmtConf(selectedDet.ascaris_conf)}) — needs review`
                          : ` · also looks like ${EGG_LABEL[otherType(eggTypeOf(selectedDet))]} (${fmtConf(selectedDet.rival_conf)}) — needs review`
                        : selectedDet.is_unconfirmed
                        ? ` · not confirmed at full detail (${fmtConf(selectedDet.conf_960)}) — needs review`
                        : " · below threshold — needs review"
                    )}
                    {selectedDet.is_confirmed && " · confirmed"}
                  </p>
                  {selectedDet.is_duplicate && (
                    <p className="text-xs text-slate-500">
                      Duplicate — already counted in {selectedDet.duplicate_of_filename ?? "an overlapping image"} · not counted here
                    </p>
                  )}
                </div>
              </div>
              <div className="flex items-center gap-2">
                {selectedDet.is_duplicate && selectedDet.duplicate_of_image_id != null && (
                  <button
                    onClick={() => openCompareForDuplicate(selectedDet)}
                    className="flex items-center gap-1.5 px-3 py-1.5 bg-violet-600 text-white text-xs font-semibold rounded-lg hover:bg-violet-700 transition-colors"
                  >
                    ⧉ Compare
                  </button>
                )}
                {selectedDet.is_duplicate && (
                  <button
                    onClick={() => handleNotDuplicate(selectedDet.id)}
                    className="flex items-center gap-1.5 px-3 py-1.5 bg-slate-700 text-white text-xs font-semibold rounded-lg hover:bg-slate-800 transition-colors"
                  >
                    Not a duplicate
                  </button>
                )}
                {isNeedsReview(selectedDet) && (
                  <button
                    onClick={() => handleConfirm(selectedDet.id)}
                    className="flex items-center gap-1.5 px-3 py-1.5 bg-green-600 text-white text-xs font-semibold rounded-lg hover:bg-green-700 transition-colors"
                  >
                    ✓ Confirm {EGG_LABEL[eggTypeOf(selectedDet)]}
                  </button>
                )}
                <button
                  onClick={() => handleSetType(selectedDet.id, otherType(eggTypeOf(selectedDet)))}
                  className={`flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg transition-colors ${
                    otherType(eggTypeOf(selectedDet)) === "trichuris"
                      ? "bg-cyan-600 text-white hover:bg-cyan-700"
                      : "bg-green-600 text-white hover:bg-green-700"
                  }`}
                >
                  <ArrowLeftRight size={13} strokeWidth={2.25} />
                  It&apos;s {EGG_LABEL[otherType(eggTypeOf(selectedDet))]}
                </button>
                <button
                  onClick={() => handleDelete(selectedDet.id)}
                  className="flex items-center gap-1.5 px-3 py-1.5 bg-red-50 text-red-700 text-xs font-semibold rounded-lg hover:bg-red-100 transition-colors border border-red-200"
                >
                  ✕ Remove
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Side-by-side overlap compare */}
      {compare && imageDetail && (
        <OverlapCompare
          batchId={batchId}
          current={imageDetail}
          partner={compare.partner}
          threshold={threshold}
          focusDetectionId={compare.focus}
          onClose={() => setCompare(null)}
          onOpenPartner={openImageById}
          onDecided={refreshKeepingImage}
        />
      )}
    </div>
  );
}
