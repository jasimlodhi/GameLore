// Parallax scenery: original ink-wash silhouettes in layers behind and in front of
// the chat panel. Moving the mouse shifts each layer by an amount proportional to
// its depth (far layers barely move, near ones move most), which reads as 3D depth.
//
// All artwork here is drawn from scratch in SVG; no game assets are used.
// Layers never take clicks (pointer-events: none) and stay off the text.

import { useEffect, useRef, type CSSProperties, type ReactNode } from "react";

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

/** Everything behind the chat panel. */
export function SceneryBack() {
  const root = useRef<HTMLDivElement>(null);
  useParallax(root);
  return (
    <div ref={root} className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
      {/* Dim golden haze high in the sky */}
      <Layer depth={4} className="inset-0">
        <div className="absolute top-[-15%] left-1/2 h-[70vh] w-[70vh] -translate-x-1/2 rounded-full bg-[radial-gradient(circle,rgb(202_165_94/0.16),rgb(202_165_94/0.05)_45%,transparent_70%)]" />
      </Layer>

      {/* Mountains and a ruined castle on the horizon */}
      <Layer depth={10} className="inset-x-[-40px] bottom-0 h-[42vh]">
        <Skyline className="h-full w-full" />
      </Layer>

      {/* Two giants on the right, half lost in the haze (the knight holds the left) */}
      <Layer depth={14} className="right-[17%] bottom-[16vh] hidden h-[30vh] md:block">
        <Giant className="h-full opacity-35 blur-[2px]" />
      </Layer>
      <Layer depth={22} className="right-[3%] bottom-[6vh] hidden h-[56vh] md:block">
        <Giant className="h-full -scale-x-100 opacity-55 blur-[1px]" />
      </Layer>

      {/* Drifting fog */}
      <Layer depth={30} className="inset-x-[-20%] bottom-[-6vh] h-[30vh]">
        <div className="fog h-full w-full" />
      </Layer>
    </div>
  );
}

/** Things in front of the chat panel. Only on wide screens, kept off the text. */
export function SceneryFront() {
  const root = useRef<HTMLDivElement>(null);
  useParallax(root);
  return (
    <div ref={root} className="pointer-events-none fixed inset-0 z-20 hidden overflow-hidden lg:block">
      {/* The knight stands just outside the panel's lower-left edge. */}
      <Layer depth={48} className="bottom-[-2vh] h-[78vh]" style={{ right: "calc(50% + 372px)" }}>
        <WolfKnight className="h-full drop-shadow-[0_0_30px_rgb(0_0_0/0.9)]" />
      </Layer>

      {/* A dead branch reaching over the panel's top-right corner. */}
      <Layer depth={60} className="top-[-4vh] h-[46vh]" style={{ left: "calc(50% + 370px)" }}>
        <Branch className="h-full" />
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

/* ---------- Artwork (original SVG silhouettes) ---------- */

function Skyline({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 1600 400" preserveAspectRatio="xMidYMax slice" className={className}>
      {/* far mountains */}
      <path
        fill="#1c1b19"
        d="M0 260 L90 190 L160 230 L260 140 L340 210 L430 170 L520 235 L640 150 L720 205 L800 120 L880 200 L990 160 L1090 230 L1190 150 L1280 210 L1380 170 L1480 225 L1600 180 L1600 400 L0 400 Z"
      />
      {/* ruined castle: towers with broken battlements, a fallen arch */}
      <path
        fill="#141312"
        d="M0 330 L560 320 L560 250 L572 250 L572 240 L584 240 L584 250 L596 250 L596 236 L606 222 L612 250 L626 250 L626 205 L636 205 L636 192 L648 192 L648 205 L656 205 L660 180 L668 205 L680 205 L680 300 L730 300 C730 262, 790 262, 790 300 L800 300 L800 268 L812 268 L812 258 L824 258 L824 268 L834 268 L834 300 L900 300 L900 230 L910 230 L910 216 L922 216 L922 230 L932 230 L936 214 L944 230 L960 230 L960 312 L1600 322 L1600 400 L0 400 Z"
      />
      {/* a lone broken spire farther right */}
      <path fill="#171614" d="M1210 330 L1216 230 L1222 212 L1228 236 L1234 222 L1240 330 Z" />
    </svg>
  );
}

function Giant({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 320 700" className={className}>
      <g fill="#2a2824">
        {/* curled horns and a heavy head, bowed forward */}
        <path d="M132 92 C100 60 104 24 132 18 C120 40 128 62 150 74 Z" />
        <path d="M188 92 C220 60 216 24 188 18 C200 40 192 62 170 74 Z" />
        <ellipse cx="160" cy="98" rx="30" ry="34" />
        {/* broad shoulders and a ragged mantle */}
        <path d="M70 150 C100 124 220 124 250 150 L262 300 L236 420 L84 420 L58 300 Z" />
        <path d="M84 410 L236 410 L246 470 L222 462 L206 482 L186 464 L160 486 L136 464 L114 482 L98 462 L74 470 Z" />
        {/* legs, planted wide */}
        <path d="M100 440 L150 440 L136 690 L96 690 Z M170 440 L220 440 L226 690 L186 690 Z" />
        {/* arms: one hanging, one gripping a tall staff */}
        <path d="M72 160 L52 170 L36 380 L62 384 L80 220 Z" />
        <path d="M248 160 L270 170 L282 300 L258 306 L246 220 Z" />
        <rect x="266" y="40" width="10" height="650" rx="4" />
        <path d="M256 40 L286 40 L292 24 L271 6 L250 24 Z" />
      </g>
    </svg>
  );
}

function WolfKnight({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 300 640" className={className}>
      <defs>
        {/* one gradient over the whole figure: near-black with a faint gold rim on the right */}
        <linearGradient id="rim" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="300" y2="0">
          <stop offset="0" stopColor="#0a0908" />
          <stop offset="0.72" stopColor="#0d0c0b" />
          <stop offset="1" stopColor="#2e271d" />
        </linearGradient>
      </defs>
      <g fill="url(#rim)">
        {/* tattered cloak */}
        <path d="M112 102 C66 200 44 380 22 600 L58 588 L78 612 L108 590 L140 616 L170 594 L200 612 L230 588 L234 300 L206 108 Z" />
        {/* legs */}
        <path d="M128 256 L160 256 L152 604 L122 604 Z M166 256 L204 256 L200 604 L170 604 Z" />
        {/* torso */}
        <path d="M118 108 L208 108 L218 262 L110 262 Z" />
        {/* pauldrons */}
        <ellipse cx="124" cy="122" rx="44" ry="26" />
        <ellipse cx="202" cy="118" rx="40" ry="24" />
        {/* helm with two wolf-ear crests and a long visor */}
        <path d="M140 46 L150 8 L160 44 Z M168 44 L184 10 L188 50 Z" />
        <ellipse cx="164" cy="66" rx="27" ry="31" />
        <path d="M182 58 L210 72 L186 86 Z" />
        {/* arm reaching down to the sword */}
        <path d="M196 118 L224 116 L248 300 L224 306 Z" />
        {/* planted greatsword: pommel, grip, crossguard, blade */}
        <circle cx="238" cy="266" r="8" />
        <path d="M233 272 L244 272 L246 314 L235 314 Z" />
        <path d="M204 318 L274 306 L276 318 L206 330 Z" />
        <path d="M229 326 L250 322 L264 628 L257 640 L250 628 Z" />
      </g>
      {/* thin highlight along the blade */}
      <path d="M246 326 L258 620" stroke="#5a4a30" strokeWidth="1.2" opacity="0.6" />
      {/* ground under the knight */}
      <ellipse cx="150" cy="634" rx="150" ry="14" fill="#0a0908" />
    </svg>
  );
}

function Branch({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 320 420" className={className}>
      <g fill="none" stroke="#0b0a09" strokeLinecap="round">
        <path d="M320 0 C250 60 190 120 120 150 C80 168 40 200 6 250" strokeWidth="14" />
        <path d="M230 78 C210 120 212 170 236 220" strokeWidth="8" />
        <path d="M168 128 C140 110 118 80 110 40" strokeWidth="7" />
        <path d="M96 168 C90 210 98 250 120 290" strokeWidth="6" />
        <path d="M52 212 C30 214 14 226 0 244" strokeWidth="4" />
        <path d="M236 220 L252 262 M236 220 L218 250 M120 290 L132 330 M110 40 L96 14 M110 40 L126 18" strokeWidth="3" />
      </g>
    </svg>
  );
}
