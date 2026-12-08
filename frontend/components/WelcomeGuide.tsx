"use client";

import { useCallback, useEffect, useState } from "react";
import { PHOTOS_DELETED_AFTER_CHECK } from "@/lib/api";
import {
  CheckCircle2, Download, FlaskConical, Laptop, Search, UploadCloud, X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

const SEEN_KEY = "fec-welcome-guide-seen";

/** Opens the guide by itself the first time the desktop app starts; "How it works" reopens it. */
export function useWelcomeGuide() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    try {
      if (PHOTOS_DELETED_AFTER_CHECK && !localStorage.getItem(SEEN_KEY)) setOpen(true);
    } catch { /* no storage: just don't auto-open */ }
  }, []);
  const close = useCallback(() => {
    setOpen(false);
    try { localStorage.setItem(SEEN_KEY, "1"); } catch { /* ignore */ }
  }, []);
  const show = useCallback(() => setOpen(true), []);
  return { open, close, show };
}

type Step = { Icon: LucideIcon; title: string; points: string[] };

const STEPS: Step[] = [
  {
    Icon: Laptop,
    title: "Welcome to FEC Combined",
    points: [
      "FEC Combined finds hookworm and Trichuris eggs in Kato-Katz photos and works out the EPG.",
      "Everything runs on this laptop. No internet is needed and your photos never leave the computer.",
      "This short guide shows the five steps. You can open it again any time with “How it works”.",
    ],
  },
  {
    Icon: UploadCloud,
    title: "1. Start an analysis",
    points: [
      "Under New analysis, type a sample label (for example the slide or participant ID).",
      "Check the EPG multiplier: 24 is the standard 41.7 mg Kato-Katz template.",
      "Drag the photos (or a ZIP of photos) into the box, or click it to choose them. Then click Start analysis.",
    ],
  },
  {
    Icon: FlaskConical,
    title: "2. Let it count",
    points: [
      "The app looks for eggs in every photo. A batch of about 200 photos takes from under a minute to a few minutes.",
      "Next it checks for overlapping photos, so an egg seen twice is only counted once.",
      "When the green bar says “Overlap check finished”, the totals and EPG are final.",
    ],
  },
  {
    Icon: Search,
    title: "3. Check the results",
    points: [
      "The list on the left shows every photo; photos with boxes to review come first.",
      "Amber boxes are eggs the app isn't sure about: click one, then ✓ Confirm or ✕ Remove.",
      "Missed an egg? Use Add box and draw it. Mark each photo as reviewed when you're done with it.",
    ],
  },
  {
    Icon: Download,
    title: "4. Download the report",
    points: [
      "Click Excel (formatted) or CSV at the top of the batch. The app asks where to save the file.",
      "The report has the egg counts, EPG and WHO intensity for both egg types, and a row per photo.",
    ],
  },
];

const FINISH_STEP: Step = {
  Icon: CheckCircle2,
  title: "5. Finish the batch",
  points: [
    "The app doesn't keep photos. When you've finished checking, click Finish batch (or just leave the batch: the app asks you).",
    "Finishing deletes the batch's photos to save space. The counts, EPG and report stay, and you can still download the report later.",
    "After that you can't look at the photos or change the boxes again, so only finish when the checking is really done.",
  ],
};

export default function WelcomeGuide({ onClose }: { onClose: () => void }) {
  const steps = PHOTOS_DELETED_AFTER_CHECK ? [...STEPS, FINISH_STEP] : STEPS;
  const [i, setI] = useState(0);
  const step = steps[i];
  const last = i === steps.length - 1;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowRight") setI((n) => Math.min(n + 1, steps.length - 1));
      if (e.key === "ArrowLeft") setI((n) => Math.max(n - 1, 0));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, steps.length]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" role="dialog" aria-modal="true">
      <div className="relative w-full max-w-lg rounded-2xl bg-white shadow-xl">
        <button
          onClick={onClose}
          aria-label="Close"
          className="absolute right-4 top-4 text-slate-400 hover:text-slate-600"
        >
          <X size={18} />
        </button>

        <div className="p-7 pb-5 min-h-[300px]">
          <div className="mb-4 inline-flex h-11 w-11 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <step.Icon size={22} />
          </div>
          <h2 className="text-xl font-bold text-slate-900 mb-3">{step.title}</h2>
          <ul className="space-y-2.5">
            {step.points.map((p) => (
              <li key={p} className="flex gap-2.5 text-sm text-slate-600 leading-relaxed">
                <span className="mt-[7px] h-1.5 w-1.5 rounded-full bg-blue-500 flex-shrink-0" />
                <span>{p}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="flex items-center justify-between border-t border-gray-100 px-7 py-4">
          <div className="flex gap-1.5">
            {steps.map((_, n) => (
              <button
                key={n}
                onClick={() => setI(n)}
                aria-label={`Step ${n + 1}`}
                className={`h-2 rounded-full transition-all ${n === i ? "w-5 bg-blue-600" : "w-2 bg-slate-200 hover:bg-slate-300"}`}
              />
            ))}
          </div>
          <div className="flex gap-2">
            {i > 0 && (
              <button
                onClick={() => setI(i - 1)}
                className="px-3 py-1.5 text-sm font-semibold text-slate-600 rounded-lg hover:bg-slate-50"
              >
                Back
              </button>
            )}
            <button
              onClick={last ? onClose : () => setI(i + 1)}
              className="px-4 py-1.5 text-sm font-semibold bg-blue-600 text-white rounded-lg hover:bg-blue-700"
            >
              {last ? "Get started" : i === 0 ? "Show me" : "Next"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
