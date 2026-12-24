// The message box. Enter sends, Shift+Enter adds a line. While an answer is
// streaming, the send button becomes a Stop button. A `draft` (e.g. from a codex entry's
// "Ask about this") replaces the text and focuses the box, but is never sent by itself.

import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

export const MAX_QUESTION = 500; // same limit as the backend

export function Composer({
  busy,
  onSend,
  onStop,
  draft = null,
}: {
  busy: boolean;
  onSend: (question: string) => void;
  onStop: () => void;
  draft?: { text: string; nonce: number } | null; // nonce: the same text can be drafted twice
}) {
  const [text, setText] = useState("");
  const box = useRef<HTMLTextAreaElement>(null);
  const tooLong = text.length > MAX_QUESTION;

  useEffect(() => {
    if (!draft) return;
    setText(draft.text);
    const el = box.current;
    if (el) {
      el.focus();
      requestAnimationFrame(() => el.setSelectionRange(draft.text.length, draft.text.length));
    }
  }, [draft]);

  // Grow with the text up to ~6 lines, then scroll.
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [text]);

  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (busy || tooLong || !text.trim()) return;
    onSend(text);
    setText("");
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
  };

  return (
    <form onSubmit={submit} className="space-y-1">
      <div className="flex items-end gap-2 rounded-xl border border-rule bg-parchment-deep/80 p-2 pl-4 focus-within:border-gold-deep">
        <label htmlFor="question" className="sr-only">
          Ask about Elden Ring
        </label>
        <textarea
          id="question"
          ref={box}
          rows={1}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Ask about a boss, item, place or character…"
          className="max-h-40 flex-1 resize-none bg-transparent py-1.5 font-sans text-[0.95rem] text-ink placeholder:text-ink-faint focus:outline-none"
        />
        {busy ? (
          <button
            type="button"
            onClick={onStop}
            className="rounded-lg border border-rule px-3 py-1.5 font-sans text-sm text-ink-soft transition-colors hover:border-gold-deep hover:text-ink"
          >
            Stop
          </button>
        ) : (
          <button
            type="submit"
            aria-label="Send question"
            disabled={!text.trim() || tooLong}
            className="flex size-9 items-center justify-center rounded-lg bg-gold text-night transition-colors hover:bg-[#d9b670] disabled:bg-rule disabled:text-ink-faint"
          >
            <svg viewBox="0 0 24 24" className="size-5" aria-hidden="true">
              <path d="M12 19V5M5 12l7-7 7 7" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        )}
      </div>
      <p className={`text-right font-sans text-xs ${tooLong ? "text-blood" : "text-ink-faint"}`}>
        {text.length}/{MAX_QUESTION}
      </p>
    </form>
  );
}
