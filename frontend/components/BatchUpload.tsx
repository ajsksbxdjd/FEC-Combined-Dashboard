"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { UploadCloud, AlertTriangle, X } from "lucide-react";
import { filesFromDrop } from "@/lib/dropFiles";
import {
  createBatch,
  uploadImagesWithProgress,
  runInference,
  getBatchStatus,
  usesRemoteUpload,
} from "@/lib/api";
import {
  EPG_FACTOR_DEFAULT,
  EPG_FACTOR_MAX,
  EPG_FACTOR_MIN,
  parseEpgFactor,
  type SkippedFile,
  type UploadResult,
} from "@/lib/types";

interface Props {
  /** Called when inference finishes — parent navigates to the dashboard. */
  onDone: (batchId: number) => void;
}

type Stage = "idle" | "uploading" | "inferring" | "completed" | "error";

// Max images per batch — keep in sync with MAX_IMAGES in backend/routers/batches.py
const MAX_IMAGES = 500;

function fmtDuration(secs: number): string {
  const m = Math.floor(secs / 60);
  const s = Math.floor(secs % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

const SKIPPED_SHOWN = 5;

const fmtMB = (b: number) => `${Math.round(b / 1e6).toLocaleString()} MB`;

/** One line saying how much shrinking saved (uploads from another computer only). */
function ShrinkNote({ info }: { info: UploadResult["shrink"] | null }) {
  if (!info || info.shrunk === 0) return null;
  return (
    <p className="text-xs text-slate-500 tabular-nums">
      Photos shrunk before upload: {fmtMB(info.before)} → {fmtMB(info.after)}
      {info.shrunk < info.photos && ` (${info.photos - info.shrunk} sent full size)`}
    </p>
  );
}

/** Yellow notice listing files the backend did not add (upload still went ahead). */
function SkippedWarning({ skipped }: { skipped: SkippedFile[] }) {
  if (skipped.length === 0) return null;
  const more = skipped.length - SKIPPED_SHOWN;
  return (
    <div className="w-full flex gap-2.5 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2.5 text-left">
      <AlertTriangle size={16} strokeWidth={2.25} className="text-amber-600 flex-shrink-0 mt-0.5" />
      <div className="min-w-0 text-xs text-amber-900">
        <p className="font-semibold">
          {skipped.length} file{skipped.length !== 1 ? "s were" : " was"} skipped and won&apos;t be analysed
        </p>
        <ul className="mt-1 space-y-0.5">
          {skipped.slice(0, SKIPPED_SHOWN).map((s, i) => (
            <li key={`${s.name}-${i}`} className="break-words" title={`${s.name} — ${s.reason}`}>
              <span className="font-medium">{s.name}</span>
              <span className="text-amber-800/80"> — {s.reason}</span>
            </li>
          ))}
          {more > 0 && <li className="text-amber-800/80">and {more} more</li>}
        </ul>
      </div>
    </div>
  );
}

export default function BatchUpload({ onDone }: Props) {
  const [name, setName] = useState("");
  const [factorInput, setFactorInput] = useState(String(EPG_FACTOR_DEFAULT));
  const [files, setFiles] = useState<File[]>([]);
  const [stage, setStage] = useState<Stage>("idle");
  const [uploadPct, setUploadPct] = useState(0);
  const [uploadNote, setUploadNote] = useState("");
  const [remote, setRemote] = useState(false);       // opened from another computer
  const [shrinkInfo, setShrinkInfo] = useState<UploadResult["shrink"] | null>(null);
  const [inferProgress, setInferProgress] = useState({ done: 0, total: 0 });
  const [clientElapsed, setClientElapsed] = useState(0);
  const [completedInfo, setCompletedInfo] = useState<{ elapsed: number; total: number } | null>(null);
  const [error, setError] = useState("");
  const [skipped, setSkipped] = useState<SkippedFile[]>([]);
  const [dragging, setDragging] = useState(false);
  const [reading, setReading] = useState(false);   // opening a dropped folder
  const fileInputRef = useRef<HTMLInputElement>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const clientTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const clientElapsedRef = useRef(0);

  const stopPolling = () => {
    if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null; }
  };

  const stopTimer = () => {
    if (clientTimerRef.current) { clearInterval(clientTimerRef.current); clientTimerRef.current = null; }
  };

  // Start / stop the elapsed timer based on stage
  useEffect(() => {
    if (stage === "inferring") {
      clientElapsedRef.current = 0;
      setClientElapsed(0);
      clientTimerRef.current = setInterval(() => {
        clientElapsedRef.current += 1;
        setClientElapsed(clientElapsedRef.current);
      }, 1000);
    } else {
      stopTimer();
    }
    return stopTimer;
  }, [stage]);

  // Known only in the browser (depends on the page's address)
  useEffect(() => { setRemote(usesRemoteUpload()); }, []);

  const handleFiles = (incoming: FileList | null) => {
    if (!incoming) return;
    setFiles(Array.from(incoming));
  };

  // Dropped folders are opened up (a Mac often unzips a downloaded ZIP into a folder)
  const onDrop = useCallback(async (e: React.DragEvent) => {
    e.preventDefault();
    setDragging(false);
    setReading(true);
    try {
      setFiles(await filesFromDrop(e.dataTransfer));
    } catch {
      setFiles(Array.from(e.dataTransfer.files));
    } finally {
      setReading(false);
    }
  }, []);

  const clearFiles = () => {
    setFiles([]);
    setError("");
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) { setError("Enter a sample label."); return; }
    const epgFactor = parseEpgFactor(factorInput);
    if (epgFactor === null) {
      setError(`EPG multiplier must be a number from ${EPG_FACTOR_MIN} to ${EPG_FACTOR_MAX} (24 for the standard 41.7 mg template).`);
      return;
    }
    if (files.length === 0) { setError("Add at least one file."); return; }
    // ZIP contents can only be counted by the backend, which also refuses >MAX_IMAGES
    const imageCount = files.filter((f) => !f.name.toLowerCase().endsWith(".zip")).length;
    if (imageCount > MAX_IMAGES) {
      setError(`Too many images: ${imageCount} selected, the maximum is ${MAX_IMAGES} per batch. Split them into smaller batches.`);
      return;
    }
    setError("");
    setSkipped([]);

    try {
      const batch = await createBatch(name.trim(), epgFactor);
      const batchId = batch.id;

      setStage("uploading");
      setUploadPct(0);
      setUploadNote("");
      setShrinkInfo(null);
      const uploaded = await uploadImagesWithProgress(
        batchId,
        files,
        (pct, note) => { setUploadPct(pct); setUploadNote(note ?? ""); },
      );
      setSkipped(uploaded.skipped);  // shown on the processing screen; doesn't stop the run
      setShrinkInfo(uploaded.shrink ?? null);

      setStage("inferring");
      const progress = await runInference(batchId);
      setInferProgress({ done: progress.processed_count, total: progress.image_count });

      pollRef.current = setInterval(async () => {
        try {
          const status = await getBatchStatus(batchId);
          setInferProgress({ done: status.processed_count, total: status.image_count });
          if (status.status === "done") {
            stopPolling();
            stopTimer();
            const elapsed = status.elapsed_seconds ?? clientElapsedRef.current;
            setCompletedInfo({ elapsed, total: status.image_count });
            setStage("completed");
            // Brief completed flash before navigating — longer when the
            // skipped-files warning is showing, so it can be read
            setTimeout(() => onDone(batchId), uploaded.skipped.length ? 5000 : 1800);
          }
        } catch { /* keep polling */ }
      }, 1500);

    } catch (err) {
      stopPolling();
      stopTimer();
      setStage("error");
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  // ── Idle / Error ─────────────────────────────────────────────────────────────
  if (stage === "idle" || stage === "error") {
    return (
      <form onSubmit={handleSubmit} className="flex flex-col gap-4">
        {/* Sample label */}
        <div>
          <label className="block text-[10px] font-semibold text-slate-400 uppercase tracking-wider mb-1.5">
            Sample label
          </label>
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Patient 007 — Batch A"
            className="w-full rounded-lg border border-gray-200 px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-600 focus:border-transparent transition"
          />
        </div>

        {/* EPG multiplier — depends on the Kato-Katz template size */}
        <div>
          <label
            htmlFor="epg-factor"
            className="block text-[10px] font-semibold text-slate-400 uppercase tracking-wider mb-1.5"
          >
            EPG multiplier
          </label>
          <div className="flex items-center gap-2">
            <span className="text-sm text-slate-500 whitespace-nowrap">EPG = eggs ×</span>
            <input
              id="epg-factor"
              type="number"
              inputMode="decimal"
              min={EPG_FACTOR_MIN}
              max={EPG_FACTOR_MAX}
              step="any"
              value={factorInput}
              onChange={(e) => setFactorInput(e.target.value)}
              className="w-24 rounded-lg border border-gray-200 px-3 py-2 text-sm text-slate-900 tabular-nums focus:outline-none focus:ring-2 focus:ring-blue-600 focus:border-transparent transition"
            />
            {factorInput !== String(EPG_FACTOR_DEFAULT) && (
              <button
                type="button"
                onClick={() => setFactorInput(String(EPG_FACTOR_DEFAULT))}
                className="text-xs text-slate-400 hover:text-blue-600 transition-colors"
              >
                Reset to 24
              </button>
            )}
          </div>
        </div>

        {/* Drop zone */}
        <div
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          onClick={() => fileInputRef.current?.click()}
          className={`relative flex flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed px-4 py-8 cursor-pointer transition-colors ${
            dragging
              ? "border-blue-500 bg-blue-50"
              : files.length > 0
              ? "border-green-400 bg-green-50"
              : "border-gray-200 bg-slate-50 hover:border-blue-400 hover:bg-blue-50/40"
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept="image/jpeg,image/png,image/heic,image/heif,.heic,.heif,.zip"
            className="hidden"
            onChange={(e) => handleFiles(e.target.files)}
          />
          {reading ? (
            <>
              <div className="h-7 w-7 rounded-full border-[3px] border-blue-600 border-t-transparent animate-spin" />
              <p className="text-sm font-medium text-slate-600">Opening the folder…</p>
            </>
          ) : files.length > 0 ? (
            <>
              <span className="text-2xl">✅</span>
              <p className="text-sm font-medium text-green-700">
                {files.length} file{files.length !== 1 ? "s" : ""} ready
              </p>
              <p className="text-xs text-green-600 break-all text-center max-w-full line-clamp-2">
                {files.map((f) => f.name).join(", ")}
              </p>
              <button
                type="button"
                onClick={(e) => { e.stopPropagation(); clearFiles(); }}
                className="mt-1 inline-flex items-center gap-1 px-3 py-1.5 text-xs font-semibold text-red-600 bg-white border border-red-200 rounded-lg shadow-sm hover:bg-red-50 hover:border-red-300 transition-colors"
              >
                <X size={13} strokeWidth={2.5} />
                Clear and choose again
              </button>
            </>
          ) : (
            <>
              <UploadCloud size={32} strokeWidth={1.5} className="text-slate-300" />
              <p className="text-sm font-medium text-slate-600">
                Drop photos, a folder or a ZIP here
              </p>
              <p className="text-xs text-slate-400">
                or click to choose · JPG · PNG · HEIC · ZIP — up to {MAX_IMAGES} images, 50 MB each
              </p>
            </>
          )}
        </div>

        {error && (
          <p className="text-xs text-red-600 bg-red-50 border border-red-100 rounded-lg px-3 py-2">
            {error}
          </p>
        )}

        <button
          type="submit"
          className="w-full py-2.5 rounded-lg bg-blue-600 text-white text-sm font-semibold hover:bg-blue-700 active:bg-blue-800 transition-colors"
        >
          Start analysis
        </button>
      </form>
    );
  }

  // ── Uploading ────────────────────────────────────────────────────────────────
  if (stage === "uploading") {
    return (
      <div className="flex flex-col items-center gap-4 py-6">
        <div className="h-9 w-9 rounded-full border-[3px] border-blue-600 border-t-transparent animate-spin" />
        <p className="text-sm font-semibold text-slate-700">Uploading files…</p>
        <div className="w-full bg-slate-100 rounded-full h-2">
          <div
            className="bg-blue-600 h-2 rounded-full transition-all duration-300"
            style={{ width: `${uploadPct}%` }}
          />
        </div>
        <p className="text-xs text-slate-400 tabular-nums">{uploadPct}%</p>
        {uploadNote && <p className="text-xs text-slate-500 tabular-nums text-center">{uploadNote}</p>}
        {remote && (
          <p className="text-xs text-slate-400 text-center">Keep this tab open until the upload finishes.</p>
        )}
      </div>
    );
  }

  // ── Inferring ────────────────────────────────────────────────────────────────
  if (stage === "inferring") {
    const { done, total } = inferProgress;
    const pct = total > 0 ? Math.round((done / total) * 100) : 0;
    return (
      <div className="flex flex-col items-center gap-4 py-6">
        <div className="h-9 w-9 rounded-full border-[3px] border-blue-600 border-t-transparent animate-spin" />
        <p className="text-sm font-semibold text-slate-700">Running YOLOv8 detection…</p>
        <div className="w-full bg-slate-100 rounded-full h-2">
          <div
            className="bg-blue-600 h-2 rounded-full transition-all duration-300"
            style={{ width: `${pct}%` }}
          />
        </div>
        <p className="text-xs text-slate-400 tabular-nums">
          {total > 0 ? `${done} / ${total} images` : "Starting…"}
          {clientElapsed > 0 && <span className="ml-2">· {fmtDuration(clientElapsed)}</span>}
        </p>
        <ShrinkNote info={shrinkInfo} />
        <SkippedWarning skipped={skipped} />
      </div>
    );
  }

  // ── Completed (brief flash before navigation) ─────────────────────────────
  if (stage === "completed" && completedInfo) {
    return (
      <div className="flex flex-col items-center gap-2 py-6">
        <p className="text-sm font-semibold text-slate-900 tabular-nums">
          Completed in {fmtDuration(completedInfo.elapsed)} · {completedInfo.total} images
        </p>
        <p className="text-xs text-slate-400">Opening dashboard…</p>
        <ShrinkNote info={shrinkInfo} />
        <SkippedWarning skipped={skipped} />
      </div>
    );
  }

  return null;
}
