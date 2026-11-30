"use client";

import { Loader2 } from "lucide-react";
import { EPG_FACTOR_DEFAULT, fmtFactor, type Severity, type SpeciesSummary } from "@/lib/types";
import { COLOR_ACCEPTED } from "@/components/ImageAnnotator";

const INTENSITY_CONFIG: Record<
  Severity,
  { label: string; emoji: string; bg: string; text: string; border: string; bar: string; ring: string }
> = {
  Negative: { label: "Negative (no eggs)",  emoji: "⚪", bg: "bg-slate-50", text: "text-slate-600", border: "border-slate-200", bar: "bg-slate-500", ring: "ring-slate-400" },
  Light:    { label: "Light infection",     emoji: "🟢", bg: "bg-green-50", text: "text-green-700", border: "border-green-200", bar: "bg-green-600", ring: "ring-green-400" },
  Moderate: { label: "Moderate infection",  emoji: "🟡", bg: "bg-amber-50", text: "text-amber-700", border: "border-amber-200", bar: "bg-amber-600", ring: "ring-amber-400" },
  Heavy:    { label: "Heavy infection",     emoji: "🔴", bg: "bg-red-50",   text: "text-red-700",   border: "border-red-200",   bar: "bg-red-600",   ring: "ring-red-400"   },
};

/**
 * Needle position on the WHO scale, piecewise so each band has a fixed width:
 * Light 0–50 %, Moderate 50–75 %, Heavy 75–100 % (Heavy runs to 2× its start).
 */
function scalePos(epg: number, moderate: number, heavy: number): number {
  let pct: number;
  if (epg < moderate) pct = (epg / moderate) * 50;
  else if (epg < heavy) pct = 50 + ((epg - moderate) / (heavy - moderate)) * 25;
  else pct = 75 + Math.min(1, (epg - heavy) / heavy) * 25;
  return Math.min(Math.max(pct, 1), 98);
}

interface Props {
  species: SpeciesSummary;
  /** This batch's EPG multiplier (eggs x factor). */
  factor?: number;
  /** Overlap check still running: counts may go down. */
  updating?: boolean;
}

export default function SpeciesPanel({ species: sp, factor = EPG_FACTOR_DEFAULT, updating = false }: Props) {
  const ic = INTENSITY_CONFIG[sp.severity] ?? INTENSITY_CONFIG.Negative;
  const fmt = (n: number) => n.toLocaleString();
  const bands: { key: Severity; text: string }[] = [
    { key: "Light",    text: `Light 1–${fmt(sp.moderate_from - 1)}` },
    { key: "Moderate", text: `Moderate ${fmt(sp.moderate_from)}–${fmt(sp.heavy_from - 1)}` },
    { key: "Heavy",    text: `Heavy ≥ ${fmt(sp.heavy_from)}` },
  ];

  return (
    <div className={`border rounded-xl px-5 py-4 ${ic.bg} ${ic.border}`}>
      {/* Title row */}
      <div className="flex items-center gap-2 mb-3">
        <span className="inline-block w-3 h-3 rounded-sm" style={{ background: COLOR_ACCEPTED[sp.key] }} />
        <h2 className="text-sm font-bold text-slate-900 uppercase tracking-wide">{sp.label}</h2>
        {updating && (
          <span
            title="May still go down while the overlap check runs"
            className="ml-auto inline-flex items-center gap-1 text-[10px] font-medium text-blue-700 bg-blue-50 border border-blue-200 px-1.5 py-px rounded-full"
          >
            <Loader2 size={10} strokeWidth={2.5} className="animate-spin" />
            updating
          </span>
        )}
      </div>

      <div className="flex items-end justify-between gap-6 flex-wrap">
        {/* Numbers */}
        <div className="flex items-end gap-6">
          <div>
            <p className="text-[10px] font-semibold text-slate-500 uppercase tracking-wider">Eggs</p>
            <p className="text-[32px] font-bold text-slate-900 tabular-nums leading-none mt-1">{fmt(sp.total_eggs)}</p>
          </div>
          <div>
            <p className="text-[10px] font-semibold text-slate-500 uppercase tracking-wider">EPG (×{fmtFactor(factor)})</p>
            <p className="text-[32px] font-bold text-slate-900 tabular-nums leading-none mt-1">{fmt(sp.epg)}</p>
          </div>
        </div>

        {/* Intensity */}
        <div className="text-right">
          <p className={`text-[10px] font-semibold uppercase tracking-wider opacity-70 ${ic.text}`}>WHO intensity</p>
          <p className={`text-lg font-bold mt-0.5 ${ic.text}`}>{ic.emoji} {ic.label}</p>
          <p className={`text-xs opacity-80 tabular-nums ${ic.text}`}>
            {sp.positive_count} positive image{sp.positive_count !== 1 ? "s" : ""}
            {sp.review_count > 0 && (
              <span className="ml-2 text-amber-700 font-semibold">
                · ⚠ {sp.review_count} to review
              </span>
            )}
          </p>
        </div>
      </div>

      {/* Scale bar */}
      <div className="mt-4">
        <div className="relative h-3 rounded-full bg-white/70 overflow-hidden border border-white/40">
          <div className="absolute inset-y-0 left-0 w-1/2 bg-green-500/30" />
          <div className="absolute inset-y-0 left-1/2 w-1/4 bg-amber-400/30" />
          <div className="absolute inset-y-0 left-3/4 right-0 bg-red-500/30" />
          {sp.epg > 0 && (
            <div
              className={`absolute top-0 h-full w-1 rounded-full ${ic.bar} shadow`}
              style={{ left: `${scalePos(sp.epg, sp.moderate_from, sp.heavy_from)}%`, transform: "translateX(-50%)" }}
            />
          )}
        </div>
        <div className="relative h-4 mt-1 text-[10px] text-slate-500 tabular-nums">
          <span className="absolute left-0">0</span>
          <span className="absolute left-1/2 -translate-x-1/2">{fmt(sp.moderate_from)}</span>
          <span className="absolute left-3/4 -translate-x-1/2">{fmt(sp.heavy_from)}</span>
        </div>
      </div>

      {/* Band legend */}
      <div className={`mt-2 pt-2 border-t ${ic.border} grid grid-cols-3 gap-2 text-[11px] ${ic.text}`}>
        {bands.map((b) => (
          <div
            key={b.key}
            className={`px-2 py-1 rounded-md tabular-nums ${
              sp.severity === b.key ? `bg-white/60 font-bold ring-1 ${ic.ring}` : "opacity-60"
            }`}
          >
            {b.text}
          </div>
        ))}
      </div>
    </div>
  );
}
