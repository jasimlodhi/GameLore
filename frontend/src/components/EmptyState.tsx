// What a first-time visitor sees: one line about GameLore and example questions.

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
    <div className="flex flex-col items-center py-10 text-center sm:py-16">
      <p className="max-w-md font-serif text-xl leading-relaxed text-ink-soft italic">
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
