"use client";

import { useCallback, useEffect, useState } from "react";
import { PHOTOS_DELETED_AFTER_CHECK } from "@/lib/api";
import { X } from "lucide-react";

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

// Screenshots of the app with the red marks: frontend/public/guide (made with
// the scripts described in docs/DESKTOP_APP_STATUS.md). The numbers in `marks`
// match the red numbered circles in the picture.
type Shot = { src: string; alt: string; maxW?: number };
type Step = { title: string; intro?: string; shots: Shot[]; marks?: string[]; note?: string };

const STEPS: Step[] = [
  {
    title: "Welcome to KatoScan",
    intro: "KatoScan finds Hookworm and Trichuris eggs in Kato-Katz photos and works out the EPG. "
      + "Everything runs on this laptop: no internet is needed and your photos never leave the computer.",
    shots: [{ src: "/guide/0-welcome.jpg", alt: "A finished batch with its egg counts and EPG" }],
    note: "This guide shows the steps with pictures. Open it again any time with “How it works” at the top right.",
  },
  {
    title: "1. Start an analysis",
    shots: [{ src: "/guide/1-start.jpg", alt: "The New analysis box", maxW: 330 }],
    marks: [
      "Type a sample label, for example the slide or participant ID.",
      "Check the EPG multiplier: 24 is the standard 41.7 mg Kato-Katz template.",
      "Drag the photos, a folder of photos or a ZIP into this box, or click it to choose them.",
      "Click Start analysis.",
    ],
  },
  {
    title: "2. Let it count",
    intro: "The app looks for eggs in every photo. About 200 photos take from under a minute to a few minutes.",
    shots: [
      { src: "/guide/2-counting.jpg", alt: "Progress while the eggs are counted", maxW: 420 },
      { src: "/guide/3-final.jpg", alt: "The green bar: Overlap check finished" },
    ],
    note: "Then it checks for overlapping photos so an egg is only counted once. "
      + "When the green bar says “Overlap check finished”, the totals and EPG are final.",
  },
  {
    title: "3. Check the eggs",
    shots: [{ src: "/guide/4-review.jpg", alt: "Checking a photo" }],
    marks: [
      "Photos with boxes to check are listed first. Click a photo to open it.",
      "Yellow boxes are eggs the app isn't sure about. Click the box.",
      "Click Confirm if it is an egg, switch the egg type, or Remove it if it isn't.",
      "Missed an egg? Click Add box and draw a box around it.",
    ],
    note: "Once every yellow box is confirmed or removed, the photo is done. Hover over the small badges and icons to see what they mean.",
  },
  {
    title: "4. Download the report",
    shots: [{ src: "/guide/5-download.jpg", alt: "The Excel and CSV buttons" }],
    marks: [
      "Excel: the formatted report (counts, EPG and WHO intensity for both egg types, a row per photo).",
      "CSV: the same numbers as a plain table.",
    ],
    note: "The app asks where to save the file.",
  },
];

const FINISH_STEP: Step = {
  title: "5. Finish the batch",
  intro: "The app doesn't keep photos. When you've finished checking and downloaded the report, click the green "
    + "Finish batch button. Until you do, a yellow bar on the main page reminds you, "
    + "and leaving the batch asks you the same question.",
  shots: [
    { src: "/guide/6-finish-button.jpg", alt: "The Finish batch button", maxW: 560 },
    { src: "/guide/6-finish-question.jpg", alt: "The question before the photos are deleted", maxW: 380 },
  ],
  marks: [
    "Yes: the batch's photos are deleted. The counts, EPG and report stay, and you can still download the report.",
    "No: go back and keep checking. Nothing is deleted.",
  ],
  note: "After finishing you can't look at the photos or change the boxes again, so only finish when the checking is done. "
    + "Storage, at the top right of the main page, shows how much space photos take and lets you see that a finished batch's photos are gone.",
};

function Mark({ n }: { n: number }) {
  return (
    <span className="inline-flex h-6 w-6 flex-shrink-0 items-center justify-center rounded-full bg-red-600 text-xs font-bold text-white">
      {n}
    </span>
  );
}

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
    <div className="fixed inset-0 z-[200] flex items-center justify-center bg-slate-900/50 p-4" role="dialog" aria-modal="true">
      <div className="relative flex max-h-[94vh] w-full max-w-4xl flex-col rounded-2xl bg-white shadow-xl">
        <button
          onClick={onClose}
          aria-label="Close"
          className="absolute right-4 top-4 text-slate-400 hover:text-slate-600"
        >
          <X size={20} />
        </button>

        <div className="overflow-y-auto px-7 pt-6 pb-4">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            How it works · {i + 1} of {steps.length}
          </p>
          <h2 className="mt-1 text-2xl font-bold text-slate-900">{step.title}</h2>
          {step.intro && <p className="mt-2 text-sm leading-relaxed text-slate-600">{step.intro}</p>}

          <div className={`mt-4 grid gap-4 ${step.shots.length > 1 ? "items-center" : ""}`}>
            {step.shots.map((s) => (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                key={s.src}
                src={s.src}
                alt={s.alt}
                // short enough that the numbered notes below stay on screen
                style={{ maxWidth: s.maxW ?? "100%", maxHeight: step.shots.length > 1 ? "27vh" : "50vh" }}
                className="mx-auto w-auto rounded-xl border border-gray-200 shadow-sm"
              />
            ))}
          </div>

          {step.marks && (
            <ol className="mt-4 space-y-2">
              {step.marks.map((m, n) => (
                <li key={m} className="flex items-start gap-2.5 text-sm leading-relaxed text-slate-700">
                  <Mark n={n + 1} />
                  <span className="pt-0.5">{m}</span>
                </li>
              ))}
            </ol>
          )}
          {step.note && <p className="mt-3 text-sm leading-relaxed text-slate-500">{step.note}</p>}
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
