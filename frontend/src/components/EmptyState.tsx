// What a first-time visitor sees: one line about EldenLore and example questions.
// On small screens (where the large Tarnished beside the panel is hidden) a smaller
// Tarnished stands above the intro instead.

const EXAMPLES = [
  "Who are Rennala's children?",
  "Where do I find the Black Knife armor set?",
  "What does the Flask of Wondrous Physick do?",
  "Who is Mohg, Lord of Blood?",
  "What is the Scadutree in the Realm of Shadow?",
  "Who was the first Elden Lord?",
];

export function EmptyState({ onPick }: { onPick: (question: string) => void }) {
  return (
    <div className="flex flex-col items-center py-6 text-center sm:py-12">
      <img
        src="/art/tarnished.webp"
        alt=""
        aria-hidden="true"
        className="mb-4 h-48 drop-shadow-[0_0_20px_rgb(0_0_0/0.8)] lg:hidden"
      />
      <p className="font-display text-sm tracking-[0.3em] text-gold-deep uppercase">
        Rise, Tarnished
      </p>
      <p className="mt-3 max-w-md font-serif text-xl leading-relaxed text-ink-soft italic">
        Ask about the lore, items, places and people of the Lands Between. Every answer cites
        the wiki pages it comes from.
      </p>
      <ul className="mt-8 grid w-full max-w-xl gap-2 sm:grid-cols-2">
        {EXAMPLES.map((q) => (
          <li key={q}>
            <button
              type="button"
              onClick={() => onPick(q)}
              className="w-full rounded-lg border border-rule bg-parchment-deep/50 px-3 py-2 text-left font-sans text-sm text-ink-soft transition-colors hover:border-gold-deep hover:text-ink"
            >
              {q}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
