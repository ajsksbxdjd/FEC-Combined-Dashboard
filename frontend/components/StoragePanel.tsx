"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { CheckCircle2, FolderOpen, HardDrive, Trash2, X } from "lucide-react";
import {
  fileBrowserName,
  fmtBytes,
  getStorage,
  openDataFolder,
  uninstallApp,
  type StorageInfo,
} from "@/lib/api";

/**
 * "Storage": where the app keeps its data, how much space each batch's photos
 * take (and proof that a finished batch's photos are gone), and Uninstall.
 */
export default function StoragePanel({ onClose }: { onClose: () => void }) {
  const [info, setInfo] = useState<StorageInfo | null>(null);
  const [error, setError] = useState("");
  const [confirmUninstall, setConfirmUninstall] = useState(false);
  const [uninstalling, setUninstalling] = useState<"" | "busy" | "done">("");

  useEffect(() => {
    getStorage().then(setInfo).catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !uninstalling) onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, uninstalling]);

  const browser = fileBrowserName(info?.platform);
  const open = (opts: { batchId?: number; photos?: boolean } = {}) =>
    openDataFolder(opts).catch((e) => setError(e instanceof Error ? e.message : String(e)));

  const doUninstall = async () => {
    setUninstalling("busy");
    setError("");
    try {
      await uninstallApp();
      setUninstalling("done");
    } catch (e) {
      setUninstalling("");
      setError(e instanceof Error ? e.message.replace(/^\d+: /, "").replace(/^\{"detail":"(.*)"\}$/, "$1") : String(e));
    }
  };

  const unfinished = info?.batches.filter((b) => !b.photos_deleted && b.folder_exists) ?? [];

  return (
    <div className="fixed inset-0 z-[200] flex items-center justify-center bg-slate-900/50 p-4" role="dialog" aria-modal="true">
      <div className="relative flex max-h-[92vh] w-full max-w-3xl flex-col rounded-2xl bg-white shadow-xl">
        {!uninstalling && (
          <button onClick={onClose} aria-label="Close" className="absolute right-4 top-4 text-slate-400 hover:text-slate-600">
            <X size={20} />
          </button>
        )}

        <div className="overflow-y-auto px-7 pt-6 pb-6 space-y-5">
          <div className="flex items-center gap-2">
            <HardDrive size={22} strokeWidth={2} className="text-slate-500" />
            <h2 className="text-2xl font-bold text-slate-900">Storage on this computer</h2>
          </div>

          {uninstalling === "done" ? (
            <div className="rounded-xl border border-green-200 bg-green-50 p-5 text-sm text-green-900 space-y-1">
              <p className="font-semibold">Uninstalling. The app will close in a moment.</p>
              <p>Its data folder is deleted once it has closed. Nothing else needs doing.</p>
            </div>
          ) : !info ? (
            error ? <p className="text-sm text-red-600">{error}</p> : (
              <div className="flex justify-center py-10">
                <div className="h-6 w-6 rounded-full border-2 border-blue-600 border-t-transparent animate-spin" />
              </div>
            )
          ) : (
            <>
              {/* Where the data is */}
              <div className="rounded-xl border border-gray-200 bg-slate-50 p-4 space-y-3">
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">The app&apos;s data folder</p>
                  <p className="mt-1 break-all font-mono text-xs text-slate-800 select-all">{info.data_folder}</p>
                  <p className="mt-1 text-xs text-slate-500">
                    The batches list, counts and boxes (fec.db) and, until a batch is finished, its photos
                    (storage/uploads, one folder per batch). Everything together: {fmtBytes(info.total_bytes)}.
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    onClick={() => open()}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-white text-slate-700 border border-gray-300 rounded-lg hover:bg-slate-100"
                  >
                    <FolderOpen size={14} strokeWidth={2} />
                    Show the data folder in {browser}
                  </button>
                  <button
                    onClick={() => open({ photos: true })}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-white text-slate-700 border border-gray-300 rounded-lg hover:bg-slate-100"
                  >
                    <FolderOpen size={14} strokeWidth={2} />
                    Show the photos folders
                  </button>
                </div>
              </div>

              {/* Batch by batch */}
              <div>
                <div className="flex items-baseline justify-between">
                  <h3 className="text-sm font-semibold text-slate-900 uppercase tracking-wide">Photos kept, batch by batch</h3>
                  <p className="text-xs text-slate-500 tabular-nums">{fmtBytes(info.photos_bytes)} of photos in all</p>
                </div>
                {unfinished.length > 0 && (
                  <p className="mt-1 text-xs text-amber-700">
                    {unfinished.length} batch{unfinished.length !== 1 ? "es still keep their" : " still keeps its"} photos.
                    Open {unfinished.length !== 1 ? "each one" : "it"} and click Finish batch when the checking is done.
                  </p>
                )}
                {info.batches.length === 0 ? (
                  <p className="mt-3 text-sm text-slate-400">No batches yet.</p>
                ) : (
                  <table className="mt-2 w-full text-sm">
                    <thead>
                      <tr className="border-b border-gray-200 text-left text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                        <th className="py-2 pr-3">Batch</th>
                        <th className="py-2 pr-3">Photos</th>
                        <th className="py-2 pr-3 text-right">Space</th>
                        <th className="py-2" />
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-100">
                      {info.batches.map((b) => (
                        <tr key={b.id}>
                          <td className="py-2 pr-3">
                            <p className="font-medium text-slate-900 truncate max-w-[220px]">{b.name}</p>
                            <p className="font-mono text-[10px] text-slate-400 break-all">{b.photos_folder}</p>
                          </td>
                          <td className="py-2 pr-3 whitespace-nowrap">
                            {b.folder_exists ? (
                                <span className="inline-flex px-2 py-0.5 rounded-full text-xs font-medium bg-amber-50 text-amber-700 border border-amber-200">
                                  Kept
                                </span>
                            ) : (
                                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium bg-green-50 text-green-700 border border-green-200">
                                  <CheckCircle2 size={12} strokeWidth={2.25} />
                                  Deleted
                                </span>
                            )}
                          </td>
                          <td className="py-2 pr-3 text-right tabular-nums text-slate-700 whitespace-nowrap">
                            {b.folder_exists ? fmtBytes(b.photos_bytes) : "0"}
                          </td>
                          <td className="py-2 text-right whitespace-nowrap">
                            {b.folder_exists ? (
                              <Link
                                href={`/batches/view?id=${b.id}`}
                                onClick={onClose}
                                className="text-xs font-semibold text-blue-600 hover:underline"
                              >
                                Open to finish →
                              </Link>
                            ) : (
                                <button
                                  onClick={() => open({ batchId: b.id })}
                                  className="text-xs font-semibold text-slate-500 hover:text-slate-700 hover:underline"
                                >
                                  Check in {browser}
                                </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>

              {/* Uninstall */}
              <div className="rounded-xl border border-red-200 p-4 space-y-3">
                <div>
                  <h3 className="text-sm font-semibold text-slate-900 uppercase tracking-wide">Uninstall</h3>
                  <p className="mt-1 text-xs text-slate-600">
                    Removes the app and everything it stored on this computer: all batches, counts and photos.
                    Download the Excel reports you need first.
                  </p>
                </div>
                {!confirmUninstall ? (
                  <button
                    onClick={() => { setConfirmUninstall(true); setError(""); }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-white text-red-600 border border-red-300 rounded-lg hover:bg-red-50"
                  >
                    <Trash2 size={14} strokeWidth={2} />
                    Uninstall the app…
                  </button>
                ) : (
                  <div className="rounded-lg bg-red-50 p-3 space-y-3">
                    <p className="text-sm text-red-900">
                      <span className="font-semibold">Delete the app and all {info.batches.length} batch{info.batches.length !== 1 ? "es" : ""}?</span>{" "}
                      This can&apos;t be undone. The app closes when it&apos;s done.
                    </p>
                    <div className="flex flex-wrap gap-2">
                      <button
                        onClick={doUninstall}
                        disabled={uninstalling === "busy"}
                        className="px-4 py-2 text-sm font-semibold bg-red-600 text-white rounded-lg hover:bg-red-700 disabled:opacity-60"
                      >
                        {uninstalling === "busy" ? "Uninstalling…" : "Yes, uninstall and delete everything"}
                      </button>
                      <button
                        onClick={() => setConfirmUninstall(false)}
                        disabled={uninstalling === "busy"}
                        className="px-4 py-2 text-sm font-semibold bg-white text-slate-700 border border-gray-300 rounded-lg hover:bg-slate-50"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}
              </div>
              {error && <p className="text-sm text-red-600">{error}</p>}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
