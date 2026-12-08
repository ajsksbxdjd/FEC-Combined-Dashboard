"use client";

import { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  listBatches, deleteBatch, renameBatch, getStorage, fmtBytes, PHOTOS_DELETED_AFTER_CHECK, type StorageInfo,
} from "@/lib/api";
import type { BatchListRow } from "@/lib/types";
import BatchUpload from "@/components/BatchUpload";
import InlineEdit from "@/components/InlineEdit";
import WelcomeGuide, { useWelcomeGuide } from "@/components/WelcomeGuide";
import StoragePanel from "@/components/StoragePanel";
import Tip from "@/components/Tip";
import { AlertTriangle, HardDrive, HelpCircle, RefreshCw, Trash2 } from "lucide-react";

const STATUS_CONFIG: Record<string, { label: string; cls: string; tip: string }> = {
  pending:    { label: "Pending",    cls: "bg-slate-100 text-slate-500", tip: "Waiting to start" },
  processing: { label: "Processing", cls: "bg-blue-50  text-blue-600",   tip: "The app is counting the eggs" },
  done:       { label: "Complete",   cls: "bg-green-50 text-green-700",  tip: "Counted. Open it to check the eggs" },
  reviewed:   { label: "Complete",   cls: "bg-green-50 text-green-700",  tip: "Counted. Open it to check the eggs" },
};

const FINISHED = {
  label: "Finished", cls: "bg-slate-100 text-slate-600",
  tip: "Checked and finished: the photos are deleted, the counts and report are kept",
};
const NOT_FINISHED = {
  label: "Not finished", cls: "bg-amber-100 text-amber-800 ring-1 ring-amber-300",
  tip: "Its photos are still on this computer. Open it and click Finish batch when the checking is done",
};

const SEVERITY_CONFIG: Record<string, { cls: string }> = {
  Negative: { cls: "bg-slate-100 text-slate-500" },
  Light:    { cls: "bg-green-50 text-green-700"  },
  Moderate: { cls: "bg-amber-50 text-amber-700"  },
  Heavy:    { cls: "bg-red-50   text-red-700"    },
};

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString(undefined, {
    year: "numeric", month: "short", day: "numeric",
  });
}

export default function WorkspacePage() {
  const router = useRouter();
  const [batches, setBatches] = useState<BatchListRow[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [storage, setStorage] = useState<StorageInfo | null>(null);
  const [showStorage, setShowStorage] = useState(false);
  const guide = useWelcomeGuide();

  const refresh = useCallback(async () => {
    try {
      const data = await listBatches();
      setBatches(data);
      if (PHOTOS_DELETED_AFTER_CHECK) getStorage().then(setStorage).catch(() => {});
    } catch {
      // silently — table just stays stale
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => { refresh(); }, [refresh]);

  const handleDone = (batchId: number) => {
    router.push(`/batches/view?id=${batchId}`);
  };

  const handleDelete = async (id: number) => {
    if (!confirm("Delete this analysis and all its images?")) return;
    setDeletingId(id);
    try {
      await deleteBatch(id);
      setBatches((prev) => prev.filter((b) => b.id !== id));
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50">
      <div className="max-w-7xl mx-auto px-4 py-8">

        {guide.open && <WelcomeGuide onClose={guide.close} />}
        {showStorage && <StoragePanel onClose={() => { setShowStorage(false); refresh(); }} />}

        {/* Page header */}
        <div className="mb-8 flex items-start justify-between gap-4">
          <div>
            <h1 className="text-[28px] font-bold text-slate-900 tracking-tight leading-tight">
              KatoScan Workspace
            </h1>
            <p className="text-sm text-slate-500 mt-1">
              Upload microscopy images, detect Hookworm and Trichuris eggs, and review results
            </p>
          </div>
          <div className="flex items-center gap-2 flex-shrink-0">
            {PHOTOS_DELETED_AFTER_CHECK && (
                <button
                  onClick={() => setShowStorage(true)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-slate-600 bg-white border border-gray-200 rounded-lg hover:bg-slate-50 transition-colors"
                >
                  <HardDrive size={14} strokeWidth={2} />
                  Storage{storage ? ` · ${fmtBytes(storage.photos_bytes)} of photos` : ""}
                </button>
            )}
              <button
                onClick={guide.show}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-slate-600 bg-white border border-gray-200 rounded-lg hover:bg-slate-50 transition-colors"
              >
                <HelpCircle size={14} strokeWidth={2} />
                How it works
              </button>
          </div>
        </div>

        {/* Unfinished batches still keep their photos: say so loudly */}
        {PHOTOS_DELETED_AFTER_CHECK && (() => {
          const open = batches.filter((b) => (b.status === "done" || b.status === "reviewed") && !b.photos_deleted);
          if (!open.length) return null;
          const bytes = storage?.batches.filter((x) => open.some((b) => b.id === x.id)).reduce((a, x) => a + x.photos_bytes, 0);
          return (
            <div className="mb-6 flex items-start gap-3 rounded-xl border border-amber-300 bg-amber-50 px-5 py-4">
              <AlertTriangle size={20} strokeWidth={2.25} className="mt-0.5 flex-shrink-0 text-amber-600" />
              <div className="min-w-0 flex-1 text-sm text-amber-900">
                <p className="font-semibold">
                  {open.length} batch{open.length !== 1 ? "es are" : " is"} not finished
                  {bytes ? ` · ${fmtBytes(bytes)} of photos still on this computer` : ""}
                </p>
                <p className="mt-0.5 text-amber-800">
                  When you&apos;ve checked a batch, open it and click <span className="font-semibold">Finish batch</span>.
                  That deletes its photos and keeps the counts and report.
                </p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {open.slice(0, 6).map((b) => (
                    <Link
                      key={b.id}
                      href={`/batches/view?id=${b.id}`}
                      className="inline-flex max-w-[240px] items-center gap-1 rounded-lg border border-amber-300 bg-white px-2.5 py-1 text-xs font-semibold text-amber-800 hover:bg-amber-100"
                    >
                      <span className="truncate">{b.name}</span> →
                    </Link>
                  ))}
                  {open.length > 6 && <span className="self-center text-xs text-amber-700">and {open.length - 6} more below</span>}
                </div>
              </div>
            </div>
          );
        })()}

        <div className="grid grid-cols-1 lg:grid-cols-[360px_1fr] gap-6 items-start">

          {/* ── LEFT — New analysis card ──────────────────────────────────── */}
          <div className="bg-white rounded-xl border border-gray-200 shadow-[0_1px_4px_rgba(0,0,0,0.06)] p-6">
            <div className="mb-5">
              <h2 className="text-sm font-semibold text-slate-900 uppercase tracking-wide">
                New analysis
              </h2>
              <p className="text-xs text-slate-400 mt-1">
                Upload images or a ZIP archive to start detection
              </p>
            </div>
            <BatchUpload onDone={(id) => {
              refresh();
              handleDone(id);
            }} />
          </div>

          {/* ── RIGHT — Recent analyses table ────────────────────────────── */}
          <div className="bg-white rounded-xl border border-gray-200 shadow-[0_1px_4px_rgba(0,0,0,0.06)] overflow-hidden">
            <div className="px-5 py-4 border-b border-gray-200 flex items-center justify-between">
              <div>
                <h2 className="text-sm font-semibold text-slate-900 uppercase tracking-wide">
                  Recent analyses
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">{batches.length} total</p>
              </div>
                <button
                  onClick={refresh}
                  className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-slate-600 transition-colors"
                >
                  <RefreshCw size={11} strokeWidth={2} />
                  Refresh
                </button>
            </div>

            {loadingList ? (
              <div className="flex justify-center py-16">
                <div className="h-5 w-5 rounded-full border-2 border-blue-600 border-t-transparent animate-spin" />
              </div>
            ) : batches.length === 0 ? (
              <div className="flex flex-col items-center gap-2 py-16 text-slate-400">
                <span className="text-4xl">🔬</span>
                <p className="text-sm">No analyses yet — start one on the left</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="bg-slate-50 border-b border-gray-200">
                      {["Sample", "Status", "Hookworm EPG", "Trichuris EPG", "Date", ""].map((h, i) => (
                        <th
                          key={i}
                          className="px-5 py-3 text-[10px] font-semibold text-slate-400 uppercase tracking-wider text-left"
                        >
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {batches.map((b) => {
                      const isProcessing = b.status === "processing";
                      const isDone = b.status === "done" || b.status === "reviewed";
                      // Desktop app: a checked batch is "finished" once its photos are deleted
                      const statusCfg = PHOTOS_DELETED_AFTER_CHECK && isDone
                        ? (b.photos_deleted ? FINISHED : NOT_FINISHED)
                        : STATUS_CONFIG[b.status] ?? STATUS_CONFIG.pending;
                      return (
                        <tr
                          key={b.id}
                          onClick={() => router.push(`/batches/view?id=${b.id}`)}
                          className="cursor-pointer hover:bg-slate-50 transition-colors"
                        >
                          {/* Sample */}
                          <td className="px-5 py-3.5">
                            <p className="font-medium text-slate-900 truncate max-w-[200px] text-sm">
                              <InlineEdit
                                value={b.name}
                                onSave={async (name) => {
                                  const updated = await renameBatch(b.id, name);
                                  setBatches((prev) =>
                                    prev.map((x) => x.id === b.id ? { ...x, name: updated.name } : x)
                                  );
                                }}
                                displayClassName="font-medium text-slate-900 text-sm"
                                inputClassName="font-medium text-slate-900 text-sm bg-transparent border-b border-blue-600 focus:outline-none w-full"
                                onClickCapture={(e) => e.stopPropagation()}
                              />
                            </p>
                            <p className="text-xs text-slate-400 mt-0.5">
                              {b.image_count} image{b.image_count !== 1 ? "s" : ""}
                            </p>
                          </td>

                          {/* Status */}
                          <td className="px-5 py-3.5">
                              <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-medium ${statusCfg.cls}`}>
                                {isProcessing && (
                                  <span className="h-1.5 w-1.5 rounded-full bg-blue-500 animate-ping" />
                                )}
                                {statusCfg === NOT_FINISHED && <AlertTriangle size={11} strokeWidth={2.5} />}
                                {statusCfg.label}
                              </span>
                          </td>

                          {/* EPG + WHO intensity, one column per egg type */}
                          {b.species.map((sp) => (
                            <td key={sp.key} className="px-5 py-3.5 whitespace-nowrap">
                              {isDone ? (
                                <div className="flex items-center gap-2">
                                    <span className="tabular-nums font-medium text-slate-900">
                                      {sp.epg.toLocaleString()}
                                    </span>
                                    <span className={`inline-flex px-2 py-0.5 rounded-full text-xs font-medium ${(SEVERITY_CONFIG[sp.severity] ?? SEVERITY_CONFIG.Negative).cls}`}>
                                      {sp.severity}
                                    </span>
                                </div>
                              ) : (
                                <span className="text-slate-300">—</span>
                              )}
                            </td>
                          ))}

                          {/* Date */}
                          <td className="px-5 py-3.5 text-slate-400 text-xs whitespace-nowrap">
                            {formatDate(b.created_at)}
                          </td>

                          {/* Delete */}
                          <td className="px-5 py-3.5 text-right">
                            <Tip text="Delete this analysis: its counts, report and any photos">
                              <button
                                onClick={(e) => { e.stopPropagation(); handleDelete(b.id); }}
                                disabled={deletingId === b.id}
                                className="text-slate-300 hover:text-red-500 transition-colors disabled:opacity-40"
                              >
                                <Trash2 size={14} strokeWidth={1.75} />
                              </button>
                            </Tip>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
