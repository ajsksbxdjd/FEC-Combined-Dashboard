"use client";

import { CheckCircle2, FolderOpen, X } from "lucide-react";
import { revealSavedFile } from "@/lib/api";

/**
 * After a report is saved (desktop app): where it went, and a button that
 * opens File Explorer / Finder with the file selected. Stays until closed.
 */
export default function SavedReportNote({ path, onClose }: { path: string; onClose: () => void }) {
  const windows = path.includes("\\");
  const cut = Math.max(path.lastIndexOf("\\"), path.lastIndexOf("/"));
  const folder = path.slice(0, cut + 1);
  const file = path.slice(cut + 1);
  return (
    <div
      role="status"
      className="fixed bottom-5 left-1/2 z-[150] flex w-[min(640px,calc(100vw-2rem))] -translate-x-1/2 items-start gap-3 rounded-xl border border-green-200 bg-white px-4 py-3 shadow-lg"
    >
      <CheckCircle2 size={20} strokeWidth={2.25} className="mt-0.5 flex-shrink-0 text-green-600" />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold text-slate-900">Report saved</p>
        <p className="mt-0.5 break-all text-xs text-slate-500">
          {folder}<span className="font-semibold text-slate-800">{file}</span>
        </p>
        <button
          onClick={() => revealSavedFile(path)}
          className="mt-2 inline-flex items-center gap-1.5 rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
        >
          <FolderOpen size={14} strokeWidth={2} />
          Show in {windows ? "File Explorer" : "Finder"}
        </button>
      </div>
      <button onClick={onClose} aria-label="Close" className="flex-shrink-0 text-slate-400 hover:text-slate-600">
        <X size={18} />
      </button>
    </div>
  );
}
