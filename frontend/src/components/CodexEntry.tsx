// An encyclopedia entry in the main panel: image, facts, then the page's sections.
// Everything comes from our own database (no LLM). "Ask about this" hands the subject
// to the chat by putting a question in the message box, without sending it.

import { useEffect, useState } from "react";

import { CodexError, getEntry, textBlocks, type CodexEntry as Entry } from "../lib/codex";

const FACTS_SHOWN = 8; // more facts fold away behind "Show all"
const LONG_SECTION = 900; // characters; longer sections start folded

export function CodexEntry({
  id,
  onBack,
  onAsk,
  backLabel,
}: {
  id: number;
  onBack: () => void;
  onAsk: (title: string) => void;
  backLabel: string;
}) {
  const [entry, setEntry] = useState<Entry | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setEntry(null);
    setError(null);
    getEntry(id, controller.signal)
      .then(setEntry)
      .catch((err) => {
        if (controller.signal.aborted) return;
        setError(
          err instanceof CodexError && err.status === 404
            ? "This entry doesn't exist (any more)."
            : err instanceof Error
              ? err.message
              : "Could not open this entry.",
        );
      });
    return () => controller.abort();
  }, [id]);

  // The browser tab shows the entry's name while it is open.
  useEffect(() => {
    if (!entry) return;
    const previous = document.title;
    document.title = `${entry.title} · EldenLore`;
    return () => {
      document.title = previous;
    };
  }, [entry]);

  return (
    <article aria-label={entry ? `Codex entry: ${entry.title}` : "Codex entry"} className="codex-in">
      <div className="mb-5 flex items-center justify-between gap-3">
        <button
          type="button"
          onClick={onBack}
          className="font-sans text-sm text-ink-soft transition-colors hover:text-gold"
        >
          ← {backLabel}
        </button>
        {entry && (
          <button
            type="button"
            onClick={() => onAsk(entry.title)}
            className="rounded-md border border-gold-deep bg-gold-deep/20 px-3 py-1.5 font-sans text-sm text-ink transition-colors hover:bg-gold-deep/35"
          >
            Ask about this
          </button>
        )}
      </div>

      {error ? (
        <p role="alert" className="py-10 text-center font-serif text-ember italic">
          {error}
        </p>
      ) : !entry ? (
        <p className="py-12 text-center font-serif text-ink-soft italic">Opening the codex…</p>
      ) : (
        <EntryBody entry={entry} />
      )}
    </article>
  );
}

function EntryBody({ entry }: { entry: Entry }) {
  const [imageFailed, setImageFailed] = useState(false);
  const [allFacts, setAllFacts] = useState(false);
  const facts = allFacts ? entry.facts : entry.facts.slice(0, FACTS_SHOWN);
  const lead = entry.sections.find((s) => !s.heading);
  const rest = entry.sections.filter((s) => s !== lead);
  const showImage = entry.image_url && !imageFailed;

  return (
    <>
      <header className="flex flex-col gap-5 sm:flex-row sm:items-start">
        {showImage && (
          <div className="flex h-52 shrink-0 items-center justify-center rounded-lg border border-rule bg-night/50 p-3 sm:w-52">
            <img
              src={entry.image_url!}
              alt={entry.title}
              onError={() => setImageFailed(true)}
              className="max-h-full max-w-full object-contain drop-shadow-[0_4px_12px_rgb(0_0_0/0.7)]"
            />
          </div>
        )}
        <div className="min-w-0 flex-1">
          <h2 className="font-display text-2xl leading-tight text-gold">{entry.title}</h2>
          {entry.kind && (
            <p className="mt-1 font-sans text-xs tracking-[0.15em] text-ink-faint uppercase">
              {entry.kind}
            </p>
          )}
          {lead && (
            <div className="mt-3 font-serif text-[1.05rem] leading-relaxed text-ink">
              <Text text={lead.text} />
            </div>
          )}
        </div>
      </header>

      {entry.facts.length > 0 && (
        <section aria-label="Facts" className="mt-6">
          <div className="gold-rule mb-4" />
          <dl className="grid grid-cols-1 gap-x-6 gap-y-2.5 sm:grid-cols-2">
            {facts.map((fact, i) => (
              <div key={`${fact.label}-${i}`} className="min-w-0">
                <dt className="font-sans text-[0.68rem] tracking-wider text-ink-faint uppercase">
                  {fact.label}
                </dt>
                <dd className="font-serif text-[0.98rem] break-words text-ink">{fact.value}</dd>
              </div>
            ))}
          </dl>
          {entry.facts.length > FACTS_SHOWN && (
            <button
              type="button"
              onClick={() => setAllFacts((a) => !a)}
              className="mt-3 font-sans text-xs text-gold hover:underline"
            >
              {allFacts ? "Show fewer facts" : `Show all ${entry.facts.length} facts`}
            </button>
          )}
        </section>
      )}

      {rest.map((section, i) => (
        <Section key={`${section.heading}-${i}`} heading={section.heading} text={section.text} />
      ))}

      <footer className="mt-8 border-t border-rule pt-3 font-sans text-xs text-ink-faint">
        <a
          href={entry.url}
          target="_blank"
          rel="noreferrer"
          className="text-gold underline-offset-2 hover:underline"
        >
          Read on the wiki ↗
        </a>
        <p className="mt-1">
          Text and image from Eldenpedia ({entry.license}).
          {entry.is_stub && " The wiki marks this page as incomplete."}
        </p>
      </footer>
    </>
  );
}

function Section({ heading, text }: { heading: string; text: string }) {
  const long = text.length > LONG_SECTION;
  const [open, setOpen] = useState(!long);
  return (
    <section className="mt-6">
      <h3 className="font-display text-lg tracking-wide text-gold">{heading}</h3>
      <div
        className={`mt-2 font-serif text-[1.02rem] leading-relaxed text-ink ${
          open ? "" : "max-h-48 overflow-hidden [mask-image:linear-gradient(to_bottom,black_55%,transparent)]"
        }`}
      >
        <Text text={text} />
      </div>
      {long && (
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
          className="mt-1 font-sans text-xs text-gold hover:underline"
        >
          {open ? "Show less" : `Show all of ${heading}`}
        </button>
      )}
    </section>
  );
}

function Text({ text }: { text: string }) {
  return (
    <div className="space-y-2.5">
      {textBlocks(text).map((block, i) =>
        block.type === "ul" ? (
          <ul key={i} className="list-disc space-y-1 pl-5 marker:text-gold-deep">
            {block.items.map((item, j) => (
              <li key={j}>{item}</li>
            ))}
          </ul>
        ) : (
          <p key={i}>
            {block.lines.map((line, j) => (
              <span key={j}>
                {j > 0 && <br />}
                {line}
              </span>
            ))}
          </p>
        ),
      )}
    </div>
  );
}
