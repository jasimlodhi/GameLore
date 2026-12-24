// The "codex" card beside the chat on wide screens: the main page behind the latest answer
// (image from the wiki, kind, a few infobox facts), styled like an in-game item description.

import { useState } from "react";

import type { Source } from "../lib/chatStream";

export function CodexCard({ source }: { source: Source }) {
  const [imageFailed, setImageFailed] = useState(false);
  const showImage = source.image && !imageFailed;

  return (
    // key on the title so a new subject replays the entrance animation
    <aside
      key={source.title}
      aria-label={`Codex: ${source.title}`}
      className="codex-in parchment w-full rounded-lg border border-rule p-4 shadow-2xl shadow-black/60"
    >
      {showImage && (
        <div className="mb-3 flex h-44 items-center justify-center rounded bg-night/50">
          <img
            src={source.image!}
            alt={source.title}
            loading="lazy"
            onError={() => setImageFailed(true)}
            className="max-h-40 max-w-full object-contain drop-shadow-[0_4px_12px_rgb(0_0_0/0.7)]"
          />
        </div>
      )}
      <h2 className="font-display text-lg leading-snug text-gold">{source.title}</h2>
      {source.kind && (
        <p className="mt-0.5 font-sans text-[0.7rem] tracking-[0.15em] text-ink-faint uppercase">
          {source.kind}
        </p>
      )}
      <div className="gold-rule my-3" />
      {source.facts && source.facts.length > 0 && (
        <dl className="space-y-2 font-serif text-[0.95rem] leading-snug">
          {source.facts.map(([label, value]) => (
            <div key={label}>
              <dt className="font-sans text-[0.68rem] tracking-wider text-ink-faint uppercase">
                {label}
              </dt>
              <dd className="text-ink">{value}</dd>
            </div>
          ))}
        </dl>
      )}
      <a
        href={source.url}
        target="_blank"
        rel="noreferrer"
        className="mt-4 inline-block font-sans text-xs text-gold underline-offset-2 hover:underline"
      >
        Read on the wiki ↗
      </a>
      {showImage && (
        <p className="mt-1 font-sans text-[0.65rem] text-ink-faint">Image: Eldenpedia</p>
      )}
    </aside>
  );
}

/**
 * Which source to feature for an answer: once the answer is done, the first *cited* source
 * that has an image or facts; while it streams, the top retrieved one.
 */
export function featuredSource(sources: Source[], cited: number[]): Source | undefined {
  const useful = (s: Source) => Boolean(s.image) || (s.facts?.length ?? 0) > 0;
  const citedFirst = cited.length
    ? cited.map((n) => sources.find((s) => s.n === n)).filter((s): s is Source => !!s)
    : sources;
  return citedFirst.find(useful) ?? sources.find(useful);
}
