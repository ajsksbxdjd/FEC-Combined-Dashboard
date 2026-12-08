"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

/**
 * Hover hint, the same everywhere in the app: a small dark label that appears
 * at once above (or below, near the top of the window) whatever it wraps.
 * Drawn on top of the page so scroll areas and dialogs never cut it off.
 * Use it instead of the `title` attribute, whose look and delay vary by system.
 */
export default function Tip({
  text,
  children,
  className = "",
  block = false,
}: {
  text: ReactNode;
  children: ReactNode;
  className?: string;
  /** wrap a block element (a card, a bar) instead of an inline one */
  block?: boolean;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  const [pos, setPos] = useState<{ x: number; y: number; below: boolean } | null>(null);

  const show = () => {
    const r = ref.current?.getBoundingClientRect();
    if (!r) return;
    const below = r.top < 56;
    const half = 140;   // half the widest label: keep it inside the window
    const x = Math.min(Math.max(r.left + r.width / 2, half + 8), window.innerWidth - half - 8);
    setPos({ x, y: below ? r.bottom + 6 : r.top - 6, below });
  };
  const hide = () => setPos(null);

  // a stale label would float in the wrong place once the page scrolls
  useEffect(() => {
    if (!pos) return;
    window.addEventListener("scroll", hide, true);
    return () => window.removeEventListener("scroll", hide, true);
  }, [pos]);

  const Wrapper = block ? "div" : "span";
  return (
    <Wrapper
      ref={ref as never}
      onMouseEnter={show}
      onMouseLeave={hide}
      onMouseDown={hide}
      onFocus={show}
      onBlur={hide}
      className={`${block ? "" : "inline-flex"} ${className}`}
    >
      {children}
      {pos && typeof document !== "undefined" &&
        createPortal(
          <span
            role="tooltip"
            style={{
              position: "fixed",
              left: pos.x,
              top: pos.y,
              transform: pos.below ? "translateX(-50%)" : "translate(-50%, -100%)",
            }}
            className="pointer-events-none z-[300] w-max max-w-[280px] rounded-md bg-slate-900 px-2.5 py-1.5 text-[11px] font-medium leading-snug text-white shadow-lg"
          >
            {text}
          </span>,
          document.body,
        )}
    </Wrapper>
  );
}
