"use client";

import { Fragment, useState } from "react";
import Image from "next/image";
import { ImageOff } from "lucide-react";
import type { ImageListRow } from "@/lib/types";
import Tip from "@/components/Tip";

/**
 * List thumbnail. Loads the small JPEG the backend makes at upload
 * (uploads/<batch>/thumbs/<stem>.jpg, a few KB) instead of the 4 MB original.
 * Falls back to the original (batches uploaded before thumbnails existed),
 * then to an icon when the file is unreadable.
 */
function Thumbnail({ img }: { img: ImageListRow }) {
  const original = `/uploads/${img.batch_id}/${img.filename}`;
  const thumb = `/uploads/${img.batch_id}/thumbs/${img.filename.replace(/\.[^.]+$/, "")}.jpg`;
  const [failed, setFailed] = useState<{ key: string; count: number } | null>(null);
  const misses = failed?.key === original ? failed.count : 0;  // resets when the image changes
  const src = misses === 0 ? thumb : original;
  const setFailedSrc = () => setFailed({ key: original, count: misses + 1 });
  return (
    <div className="relative h-10 w-10 flex-shrink-0 rounded-md overflow-hidden bg-slate-100">
      {misses >= 2 ? (
        <Tip text="This photo couldn't be loaded. Open it to try again." className="h-full w-full items-center justify-center">
          <ImageOff size={16} strokeWidth={1.75} className="text-slate-400" />
        </Tip>
      ) : (
        <Image
          src={src}
          alt={img.filename}
          fill
          className="object-cover"
          unoptimized
          onError={setFailedSrc}
        />
      )}
    </div>
  );
}

interface Props {
  images: ImageListRow[];
  currentIndex: number;
  onSelect: (index: number) => void;
}

// ── section helpers ────────────────────────────────────────────────────────────

// A photo is reviewed once none of its boxes needs checking (confirmed,
// relabelled or removed). There is no separate "mark reviewed" step.
type Section = "review" | "done";

const imageSection = (img: ImageListRow): Section => (img.needs_review ? "review" : "done");

const SECTION_HEADER: Record<Section, { label: string; className: string; tip: string }> = {
  review: { label: "⚠ Needs review",     className: "text-amber-600", tip: "These photos have amber boxes to confirm or remove" },
  done:   { label: "✓ Nothing to check", className: "text-green-600", tip: "Every box in these photos is counted, or was checked by you" },
};

export default function ImageListPanel({ images, currentIndex, onSelect }: Props) {
  const reviewCount   = images.filter((img) =>  img.needs_review).length;
  const reviewedCount = images.filter((img) => !img.needs_review).length;

  return (
    <div className="flex flex-col h-full overflow-hidden">

      {/* Header summary */}
      <div className="px-3 py-3 border-b border-gray-200 flex-shrink-0">
        <div className="flex items-center justify-between mb-2">
          <p className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider">
            {images.length} image{images.length !== 1 ? "s" : ""}
          </p>
          {reviewCount > 0 ? (
              <span className="text-[10px] font-medium text-amber-600 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded-full">
                ⚠ {reviewCount} need review
              </span>
          ) : (
              <span className="text-[10px] font-medium text-green-700 bg-green-50 px-2 py-0.5 rounded-full">
                ✓ All clear
              </span>
          )}
        </div>
        {/* Progress bar */}
        <div>
        <div className="w-full bg-slate-100 rounded-full h-1">
          <div
            className="bg-green-600 h-1 rounded-full transition-all duration-300"
            style={{
              width: images.length > 0
                ? `${Math.round((reviewedCount / images.length) * 100)}%`
                : "0%",
            }}
          />
        </div>
        <p className="text-[10px] text-slate-400 mt-1">
          {images.length > 0
            ? `${Math.round((reviewedCount / images.length) * 100)}%`
            : "0%"}{" "}
          reviewed
        </p>
        </div>
      </div>

      {/* Image list with section labels */}
      <div className="flex-1 overflow-y-auto">
        {(() => {
          let lastSection: Section | null = null;

          return images.map((img, idx) => {
            const section = imageSection(img);
            const showHeader = section !== lastSection;
            lastSection = section;
            const hdr = SECTION_HEADER[section];

            return (
              <Fragment key={img.id}>
                {/* Section label / divider */}
                {showHeader && (
                  <div className={`flex items-center gap-2 px-3 ${idx === 0 ? "pt-2.5 pb-1" : "pt-3 pb-1"}`}>
                    {idx > 0 && <div className="flex-1 h-px bg-gray-200" />}
                      <span className={`text-[9px] font-bold uppercase tracking-wider ${hdr.className}`}>
                        {hdr.label}
                      </span>
                    {idx > 0 && <div className="flex-1 h-px bg-gray-200" />}
                  </div>
                )}

                {/* Image row */}
                <button
                  onClick={() => onSelect(idx)}
                  className={`w-full flex items-center gap-2.5 px-3 py-2.5 text-left transition-colors ${
                    idx === currentIndex
                      ? "bg-blue-50 border-l-2 border-blue-600"
                      : "hover:bg-slate-50 border-l-2 border-transparent"
                  }`}
                >
                  {/* Thumbnail */}
                  <Thumbnail img={img} />

                  {/* Info */}
                  <div className="flex-1 min-w-0">
                    <p className="text-xs font-medium text-slate-700 truncate">{img.filename}</p>
                    <div className="flex items-center gap-1.5 mt-0.5 flex-wrap">
                      <Tip text={`${img.hookworm_count} Hookworm`}>
                        <span
                          className={`text-[10px] px-1.5 py-px rounded font-medium tabular-nums ${
                            img.hookworm_count > 0 ? "text-green-700 bg-green-50" : "text-slate-400 bg-slate-50"
                          }`}
                        >
                          HW {img.hookworm_count}
                        </span>
                      </Tip>
                      <Tip text={`${img.trichuris_count} Trichuris`}>
                        <span
                          className={`text-[10px] px-1.5 py-px rounded font-medium tabular-nums ${
                            img.trichuris_count > 0 ? "text-cyan-700 bg-cyan-50" : "text-slate-400 bg-slate-50"
                          }`}
                        >
                          TT {img.trichuris_count}
                        </span>
                      </Tip>
                      {img.needs_review && (
                        <Tip text={`${img.review_count} yellow box${img.review_count !== 1 ? "es" : ""} to check`}>
                          <span className="text-[10px] text-amber-600 bg-amber-50 border border-amber-200 px-1.5 py-px rounded font-medium tabular-nums">
                            ⚠ {img.review_count}
                          </span>
                        </Tip>
                      )}
                      {img.overlap_count > 0 && (
                        <Tip text={`Overlaps with ${img.overlap_count} other photo${img.overlap_count !== 1 ? "s" : ""}`}>
                          <span className="text-[10px] text-violet-600 bg-violet-50 border border-violet-200 px-1.5 py-px rounded font-medium tabular-nums">
                            ⧉ {img.overlap_count}
                          </span>
                        </Tip>
                      )}
                      {img.duplicate_count > 0 && (
                        <Tip text={`${img.duplicate_count} egg${img.duplicate_count !== 1 ? "s" : ""} also in an overlapping photo: counted there, not here`}>
                          <span className="text-[10px] text-slate-500 bg-slate-100 px-1.5 py-px rounded font-medium tabular-nums">
                            {img.duplicate_count} dup
                          </span>
                        </Tip>
                      )}
                      {img.inference_failed && (
                        <Tip text="The app couldn't read this photo, so nothing was counted in it">
                          <span className="text-[10px] text-red-700 bg-red-50 border border-red-200 px-1.5 py-px rounded font-medium">
                            Could not process
                          </span>
                        </Tip>
                      )}
                    </div>
                  </div>
                </button>
              </Fragment>
            );
          });
        })()}
      </div>
    </div>
  );
}
