// The stage around the chat panel:
//  - Backdrop: the Limgrave artwork, darkened at the edges, slowly shifting with the pointer.
//  - Tarnished: the cut-out figure. On the welcome screen it stands right of the panel;
//    when the chat begins it glides to the left of the panel (CSS transition).
//  - Fog and embers for depth.
//
// Pointer parallax: the pointer position becomes CSS variables --px/--py in [-1, 1]; each
// layer moves by its own depth, so near things move more than far ones. Everything is
// decorative: aria-hidden, no pointer events, and still for reduced-motion users.
//
// Artwork: see public/art/CREDITS.md.

import { useEffect, useRef, type CSSProperties, type ReactNode } from "react";

const TARNISHED_ASPECT = 486 / 1123; // width / height of tarnished.webp

/** Track the pointer as CSS variables --px/--py in [-1, 1] on the given element. */
function useParallax(target: React.RefObject<HTMLElement | null>) {
  useEffect(() => {
    const el = target.current;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!el || reduced) return;

    let goalX = 0;
    let goalY = 0;
    let x = 0;
    let y = 0;
    let frame = 0;

    const onMove = (e: PointerEvent) => {
      goalX = (e.clientX / window.innerWidth) * 2 - 1;
      goalY = (e.clientY / window.innerHeight) * 2 - 1;
      if (!frame) frame = requestAnimationFrame(step);
    };
    // Ease toward the pointer each frame, then stop once close enough (no idle work).
    const step = () => {
      x += (goalX - x) * 0.08;
      y += (goalY - y) * 0.08;
      el.style.setProperty("--px", x.toFixed(4));
      el.style.setProperty("--py", y.toFixed(4));
      frame =
        Math.abs(goalX - x) > 0.001 || Math.abs(goalY - y) > 0.001
          ? requestAnimationFrame(step)
          : 0;
    };

    window.addEventListener("pointermove", onMove, { passive: true });
    return () => {
      window.removeEventListener("pointermove", onMove);
      cancelAnimationFrame(frame);
    };
  }, [target]);
}

function Layer({
  depth,
  className = "",
  style,
  children,
}: {
  depth: number; // pixels moved at the screen edge
  className?: string;
  style?: CSSProperties;
  children: ReactNode;
}) {
  return (
    <div
      aria-hidden="true"
      className={`pointer-events-none absolute will-change-transform ${className}`}
      style={{
        transform: `translate3d(calc(var(--px, 0) * ${-depth}px), calc(var(--py, 0) * ${-depth * 0.5}px), 0)`,
        ...style,
      }}
    >
      {children}
    </div>
  );
}

/** Everything behind the chat panel. `dim` darkens the scene once the chat has begun. */
export function SceneryBack({ dim }: { dim: boolean }) {
  const root = useRef<HTMLDivElement>(null);
  useParallax(root);
  return (
    <div ref={root} className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
      {/* Limgrave. Inset slightly beyond the screen so parallax never shows an edge. */}
      <Layer depth={14} className="inset-[-3%]">
        <div
          className="h-full w-full bg-cover bg-center transition-[filter] duration-[1400ms]"
          style={{
            backgroundImage: "url(/art/limgrave.webp)",
            filter: dim
              ? "brightness(0.42) saturate(0.8) blur(1.5px)"
              : "brightness(0.62) saturate(0.9) blur(0.5px)",
          }}
        />
      </Layer>
      {/* Vignette: dark edges, darker ground, so the panel and figure stand out. */}
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_50%_35%,transparent_30%,rgb(10_9_8/0.75)_85%)]" />
      <div className="absolute inset-x-0 bottom-0 h-1/3 bg-gradient-to-t from-night/90 to-transparent" />

      <Layer depth={30} className="inset-x-[-20%] bottom-[-6vh] h-[30vh]">
        <div className="fog h-full w-full" />
      </Layer>
    </div>
  );
}

/**
 * The Tarnished, in front of the panel on wide screens. Welcome: large, just right of the
 * panel. Chat: smaller, just left of the panel (overlapping only its border). While the
 * sidebar is open over the left side, the figure fades out (it would stand behind it).
 */
export function Tarnished({ chatting, faded = false }: { chatting: boolean; faded?: boolean }) {
  const height = chatting ? 74 : 86; // vh
  const width = height * TARNISHED_ASPECT; // vh
  // The panel is max-w-3xl (768px incl. 16px page padding) and centred, so its border sits
  // at 50% -/+ 368px and its text starts ~28px further in. Parallax adds up to +/-24px.
  const left = chatting ? `calc(50% - 384px - ${width}vh)` : "calc(50% + 352px)";

  const root = useRef<HTMLDivElement>(null);
  useParallax(root);
  return (
    <div ref={root} className="pointer-events-none fixed inset-0 z-20 hidden overflow-hidden lg:block">
      <Layer depth={24} className="inset-0">
        <img
          src="/art/tarnished.webp"
          alt=""
          className="tarnished absolute bottom-[-1vh] max-w-none select-none"
          style={{ left, height: `${height}vh`, opacity: faded ? 0 : 1 }}
          draggable={false}
        />
      </Layer>
      <Embers />
    </div>
  );
}

function Embers() {
  // Fixed positions and timings (no randomness, so renders are stable).
  const embers = [
    [6, 9, 0], [14, 12, 3], [22, 10, 6], [31, 14, 1], [69, 11, 4],
    [76, 13, 2], [83, 9, 7], [90, 12, 5], [95, 15, 8], [3, 13, 9],
  ];
  return (
    <>
      {embers.map(([left, duration, delay], i) => (
        <span
          key={i}
          className="ember"
          style={{ left: `${left}%`, animationDuration: `${duration}s`, animationDelay: `${delay}s` }}
        />
      ))}
    </>
  );
}
