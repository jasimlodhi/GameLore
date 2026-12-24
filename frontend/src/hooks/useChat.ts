// Chat state: a list of question/answer exchanges, filled in as the stream arrives.
//
// Each answer moves through: searching -> streaming -> done
// (or "stopped" when the user presses Stop, or "error").

import { useCallback, useRef, useState } from "react";

import { ChatHttpError, streamChat, type Source } from "../lib/chatStream";

export type AnswerStatus = "searching" | "streaming" | "done" | "stopped" | "error";

export interface Exchange {
  id: string;
  question: string;
  answer: string;
  sources: Source[];
  cited: number[];
  status: AnswerStatus;
  finishReason: string | null;
  error: { message: string; retryAfter: number | null } | null;
}

export function useChat() {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [busy, setBusy] = useState(false);
  const controller = useRef<AbortController | null>(null);

  const update = useCallback((id: string, change: (e: Exchange) => Partial<Exchange>) => {
    setExchanges((all) => all.map((e) => (e.id === id ? { ...e, ...change(e) } : e)));
  }, []);

  const ask = useCallback(
    async (question: string) => {
      const text = question.trim();
      if (!text || controller.current) return; // one question at a time

      const id = crypto.randomUUID();
      setExchanges((all) => [
        ...all,
        {
          id,
          question: text,
          answer: "",
          sources: [],
          cited: [],
          status: "searching",
          finishReason: null,
          error: null,
        },
      ]);
      const abort = new AbortController();
      controller.current = abort;
      setBusy(true);

      try {
        for await (const event of streamChat(text, abort.signal)) {
          switch (event.type) {
            case "sources":
              update(id, () => ({ sources: event.sources }));
              break;
            case "token":
              update(id, (e) => ({ answer: e.answer + event.text, status: "streaming" }));
              break;
            case "done":
              update(id, () => ({
                status: "done",
                cited: event.cited,
                finishReason: event.finishReason,
              }));
              break;
            case "error":
              update(id, () => ({
                status: "error",
                error: { message: event.message, retryAfter: event.retryAfter },
              }));
              break;
          }
        }
        // Stream ended without "done" or "error" (e.g. the connection dropped).
        update(id, (e) =>
          e.status === "searching" || e.status === "streaming"
            ? {
                status: "error",
                error: { message: "The answer was cut off. Try again.", retryAfter: null },
              }
            : {},
        );
      } catch (err) {
        if (abort.signal.aborted) {
          update(id, () => ({ status: "stopped" }));
        } else {
          update(id, () => ({
            status: "error",
            error: { message: describeError(err), retryAfter: null },
          }));
        }
      } finally {
        controller.current = null;
        setBusy(false);
      }
    },
    [update],
  );

  const stop = useCallback(() => controller.current?.abort(), []);

  /** Remove a failed exchange and ask its question again. */
  const retry = useCallback(
    (id: string) => {
      const failed = exchanges.find((e) => e.id === id);
      if (!failed || controller.current) return;
      setExchanges((all) => all.filter((e) => e.id !== id));
      void ask(failed.question);
    },
    [exchanges, ask],
  );

  const clear = useCallback(() => {
    controller.current?.abort();
    setExchanges([]);
  }, []);

  return { exchanges, busy, ask, stop, retry, clear };
}

function describeError(err: unknown): string {
  if (err instanceof ChatHttpError) return err.message;
  if (err instanceof TypeError) return "Could not reach the GameLore server. Is it running?";
  return err instanceof Error ? err.message : "Something went wrong.";
}
