// One question and its answer, in whatever state the answer is in.

import { useEffect, useState } from "react";
import Markdown, { type Components } from "react-markdown";

import type { Exchange } from "../hooks/useChat";
import { citationNumber, linkCitations } from "../lib/citations";
import { CitationChip } from "./CitationChip";

export function ExchangeView({
  exchange,
  onRetry,
  canRetry,
}: {
  exchange: Exchange;
  onRetry: (id: string) => void;
  canRetry: boolean;
}) {
  const { question, answer, sources, status, error, finishReason } = exchange;

  // Markdown links: "#cite-N" become citation chips, real links open in a new tab.
  // (react-markdown does not render raw HTML, so model output can't inject markup.)
  const components: Components = {
    a: ({ href, children }) => {
      const n = citationNumber(href);
      if (n !== null) return <CitationChip n={n} source={sources.find((s) => s.n === n)} />;
      return (
        <a href={href} target="_blank" rel="noreferrer" className="text-gold underline">
          {children}
        </a>
      );
    },
  };

  return (
    <article className="space-y-4">
      <div className="flex justify-end">
        <p className="max-w-[85%] rounded-lg border border-rule bg-parchment-deep/70 px-4 py-2 font-sans text-[0.95rem] text-ink whitespace-pre-wrap">
          {question}
        </p>
      </div>

      <div aria-live="polite" aria-busy={status === "searching" || status === "streaming"}>
        {status === "searching" && (
          <p className="flex items-center gap-2 font-serif text-lg italic text-ink-soft">
            <span className="inline-block size-2 animate-pulse rounded-full bg-gold" />
            {sources.length
              ? `Consulting ${sources.length} wiki excerpts…`
              : "Searching the wiki…"}
          </p>
        )}

        {answer && (
          <div className="answer">
            <Markdown components={components}>{linkCitations(answer)}</Markdown>
            {status === "streaming" && <span className="cursor" aria-hidden="true" />}
          </div>
        )}

        {status === "done" && finishReason === "length" && (
          <p className="mt-2 font-sans text-xs text-ink-faint">The answer reached its length limit.</p>
        )}
        {status === "stopped" && (
          <p className="mt-2 font-sans text-xs text-ink-faint">Stopped.</p>
        )}
        {status === "error" && error && (
          <ErrorNote
            message={error.message}
            retryAfter={error.retryAfter}
            onRetry={() => onRetry(exchange.id)}
            canRetry={canRetry}
          />
        )}
      </div>
    </article>
  );
}

function ErrorNote({
  message,
  retryAfter,
  onRetry,
  canRetry,
}: {
  message: string;
  retryAfter: number | null;
  onRetry: () => void;
  canRetry: boolean;
}) {
  // Count down the rate-limit wait before offering a retry.
  const [wait, setWait] = useState(Math.ceil(retryAfter ?? 0));
  useEffect(() => {
    if (wait <= 0) return;
    const timer = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(timer);
  }, [wait]);

  return (
    <div className="mt-3 flex flex-wrap items-center gap-3 rounded-md border border-blood/40 bg-blood/10 px-3 py-2 font-sans text-sm text-blood">
      <span>{message}</span>
      <button
        type="button"
        onClick={onRetry}
        disabled={wait > 0 || !canRetry}
        className="rounded border border-blood/50 px-2 py-0.5 text-xs text-ink transition-colors hover:bg-blood/20 disabled:cursor-not-allowed disabled:opacity-60"
      >
        {wait > 0 ? `Retry in ${wait} s` : "Try again"}
      </button>
    </div>
  );
}
