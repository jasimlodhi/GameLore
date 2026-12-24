import { useEffect, useRef } from "react";

import { ExchangeView } from "./components/Answer";
import { Composer } from "./components/Composer";
import { EmptyState } from "./components/EmptyState";
import { SceneryBack, SceneryFront } from "./components/Scenery";
import { useChat } from "./hooks/useChat";

export default function App() {
  const { exchanges, busy, ask, stop, retry, clear } = useChat();
  const scroller = useRef<HTMLDivElement>(null);

  // A new question always jumps to the bottom. While an answer streams, follow it only
  // if the reader is near the bottom (so scrolling up to reread isn't interrupted).
  const count = exchanges.length;
  const lastCount = useRef(count);
  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const newQuestion = count > lastCount.current;
    lastCount.current = count;
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 160;
    if (newQuestion || nearBottom) el.scrollTop = el.scrollHeight;
  }, [exchanges, count]);

  return (
    <div className="relative h-dvh overflow-hidden">
      <SceneryBack />

      <div className="relative z-10 mx-auto flex h-full max-w-3xl flex-col px-2 py-2 sm:px-4 sm:py-5">
        <main className="parchment flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-rule shadow-2xl shadow-black/70 backdrop-blur-[2px]">
          <header className="flex items-center justify-between gap-4 border-b border-rule px-5 py-3 sm:px-7">
            <div className="flex items-baseline gap-3">
              <h1 className="font-display text-2xl tracking-[0.12em] text-gold">GameLore</h1>
              <span className="hidden font-serif text-sm italic text-ink-soft sm:inline">
                an Elden Ring lore companion
              </span>
            </div>
            {exchanges.length > 0 && (
              <button
                type="button"
                onClick={clear}
                className="rounded-md border border-rule px-3 py-1 font-sans text-xs text-ink-soft transition-colors hover:border-gold-deep hover:text-ink"
              >
                New chat
              </button>
            )}
          </header>

          <div ref={scroller} data-chat-scroll className="min-h-0 flex-1 overflow-y-auto px-5 py-6 sm:px-7">
            {exchanges.length === 0 ? (
              <EmptyState onPick={ask} />
            ) : (
              <div className="space-y-10">
                {exchanges.map((exchange) => (
                  <ExchangeView
                    key={exchange.id}
                    exchange={exchange}
                    onRetry={retry}
                    canRetry={!busy}
                  />
                ))}
              </div>
            )}
          </div>

          <div className="border-t border-rule px-4 pt-3 pb-2 sm:px-6">
            <Composer busy={busy} onSend={ask} onStop={stop} />
            <p className="pb-1 text-center font-sans text-[0.7rem] leading-snug text-ink-faint">
              Answers come from{" "}
              <a
                href="https://eldenring.wiki.gg"
                target="_blank"
                rel="noreferrer"
                className="underline underline-offset-2 hover:text-ink-soft"
              >
                Eldenpedia
              </a>{" "}
              (CC BY-SA 4.0) and can be wrong. Each question is answered on its own; follow-ups
              aren't understood yet. Fan project, not affiliated with FromSoftware or Bandai Namco.
            </p>
          </div>
        </main>
      </div>

      <SceneryFront />
    </div>
  );
}
