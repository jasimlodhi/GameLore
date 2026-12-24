// A citation like [2] drawn as a small gold chip. Hovering, focusing or tapping it
// opens a popup with the source's wiki page, section and a link.

import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";

import type { Source } from "../lib/chatStream";

export function CitationChip({ n, source }: { n: number; source: Source | undefined }) {
  const [hovered, setHovered] = useState(false);
  const [pinned, setPinned] = useState(false); // opened by click/tap; stays until closed
  const popupId = useId();
  const root = useRef<HTMLSpanElement>(null);
  const open = hovered || pinned;
  const [place, setPlace] = useState({ below: false, align: "center" as "center" | "left" | "right" });

  // Keep the popup inside the scrolling chat area: flip below the chip when there is no
  // room above, and shift sideways near the left/right edges.
  useLayoutEffect(() => {
    if (!open || !root.current) return;
    const chip = root.current.getBoundingClientRect();
    const area = root.current.closest("[data-chat-scroll]")?.getBoundingClientRect();
    if (!area) return;
    const half = 136; // half the popup width (w-64 = 256px) plus a margin
    setPlace({
      below: chip.top - area.top < 130,
      align:
        chip.left + chip.width / 2 - half < area.left
          ? "left"
          : chip.left + chip.width / 2 + half > area.right
            ? "right"
            : "center",
    });
  }, [open]);

  // Close a pinned popup when clicking anywhere else or pressing Escape.
  useEffect(() => {
    if (!pinned) return;
    const onPointer = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setPinned(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setPinned(false);
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [pinned]);

  if (!source) {
    return <span className="text-ink-faint">[{n}]</span>; // cited number with no source
  }

  return (
    <span
      ref={root}
      className="relative inline-block align-baseline"
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      <button
        type="button"
        aria-expanded={open}
        aria-controls={popupId}
        aria-label={`Source ${n}: ${source.title}`}
        onClick={() => setPinned((p) => !p)}
        onFocus={() => setHovered(true)}
        onBlur={(e) => {
          if (!root.current?.contains(e.relatedTarget as Node)) setHovered(false);
        }}
        className="mx-0.5 -translate-y-1 rounded-sm border border-gold-deep/60 bg-gold/10 px-1.5 font-sans text-[0.7rem] leading-4 text-gold transition-colors hover:bg-gold/25 focus-visible:outline-2 focus-visible:outline-gold"
      >
        {n}
      </button>
      {open && (
        <span
          id={popupId}
          className={`absolute z-20 block w-64 rounded-md border border-rule bg-parchment-deep p-3 text-left font-sans text-sm leading-snug shadow-xl shadow-black/50 ${
            place.below ? "top-full mt-2" : "bottom-full mb-2"
          } ${
            place.align === "left"
              ? "left-0"
              : place.align === "right"
                ? "right-0"
                : "left-1/2 -translate-x-1/2"
          }`}
        >
          {source.image && (
            <img
              src={source.image}
              alt=""
              loading="lazy"
              onError={(e) => (e.currentTarget.style.display = "none")}
              className="float-right mb-1 ml-2 size-12 rounded bg-night/60 object-contain"
            />
          )}
          <span className="block font-medium text-ink">{source.title}</span>
          <span className="mt-0.5 block text-xs text-ink-soft">{source.section}</span>
          <a
            href={source.url}
            target="_blank"
            rel="noreferrer"
            onBlur={(e) => {
              if (!root.current?.contains(e.relatedTarget as Node)) setHovered(false);
            }}
            className="mt-2 inline-block text-xs text-gold underline-offset-2 hover:underline"
          >
            Open on the wiki ↗
          </a>
        </span>
      )}
    </span>
  );
}
