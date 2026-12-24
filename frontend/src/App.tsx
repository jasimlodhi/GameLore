import { useEffect, useRef } from "react";

import { ExchangeView } from "./components/Answer";
import { CodexCard, featuredSource } from "./components/CodexCard";
import { Composer } from "./components/Composer";
import { EmptyState } from "./components/EmptyState";
import { SceneryBack, Tarnished } from "./components/Scenery";
import { useChat } from "./hooks/useChat";

export default function App() {
  const { exchanges, busy, ask, stop, retry, clear } = useChat();
  const scroller = useRef<HTMLDivElement>(null);
  const chatting = exchanges.length > 0;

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

  // The codex card follows the latest answer that has sources.
  const latest = [...exchanges].reverse().find((e) => e.sources.length > 0);
  const featured = latest && featuredSource(latest.sources, latest.cited);

  return (
    <div className="relative h-dvh overflow-hidden">
      <SceneryBack dim={chatting} />

      <div className="relative z-10 mx-auto flex h-full max-w-3xl flex-col px-2 py-2 sm:px-4 sm:py-5">
        <main className="parchment flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-rule shadow-2xl shadow-black/70">
          <header className="px-5 pt-3 sm:px-7">
            <div className="flex items-center justify-between gap-4 pb-3">
              <div className="flex items-baseline gap-3">
                <h1 className="font-display text-2xl tracking-[0.14em] text-gold">EldenLore</h1>
                <span className="hidden font-serif text-sm italic text-ink-soft sm:inline">
                  a companion for the lore of the Lands Between
                </span>
              </div>
              {chatting && (
                <button
                  type="button"
                  onClick={clear}
                  className="rounded-md border border-rule px-3 py-1 font-sans text-xs text-ink-soft transition-colors hover:border-gold-deep hover:text-ink"
                >
                  New chat
                </button>
              )}
            </div>
            <div className="gold-rule" />
          </header>

          <div
            ref={scroller}
            data-chat-scroll
            className="min-h-0 flex-1 overflow-y-auto px-5 py-6 sm:px-7"
          >
            {chatting ? (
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
            ) : (
              <EmptyState onPick={ask} />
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
              (CC BY-SA 4.0) and can be wrong; each question is answered on its own. Fan project,
              not affiliated with FromSoftware or Bandai Namco.{" "}
              <a
                href="/art/CREDITS.md"
                target="_blank"
                className="underline underline-offset-2 hover:text-ink-soft"
              >
                Art credits
              </a>
            </p>
          </div>
        </main>
      </div>

      {/* Codex card: wide screens only, right of the panel, once an answer has a subject. */}
      {chatting && featured && (
        <div
          className="fixed top-[14vh] z-10 hidden w-[17rem] xl:block"
          style={{ left: "calc(50% + 404px)" }}
        >
          <CodexCard source={featured} />
        </div>
      )}

      <Tarnished chatting={chatting} />
    </div>
  );
}
