// Chat state: a list of question/answer exchanges, filled in as the stream arrives.
//
// Each answer moves through: searching -> streaming -> done
// (or "stopped" when the user presses Stop, or "error").
//
// Signed-in users: the first answer creates a saved chat; its id comes back in "done" and
// later questions are added to the same chat. `open` loads a saved chat into the thread.

import { useCallback, useRef, useState } from "react";

import { ChatHttpError, streamChat, type Source } from "../lib/chatStream";
import { getConversation, toExchanges } from "../lib/conversations";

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

export function useChat(onSaved?: (conversationId: string) => void) {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [busy, setBusy] = useState(false);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const controller = useRef<AbortController | null>(null);
  // The id is also kept in a ref so an answer that finishes after "New chat" can't
  // attach itself to the next conversation.
  const current = useRef<string | null>(null);
  const savedCallback = useRef(onSaved);
  savedCallback.current = onSaved;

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
        const startedIn = current.current;
        for await (const event of streamChat(text, abort.signal, startedIn)) {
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
              if (event.conversationId && current.current === startedIn) {
                current.current = event.conversationId;
                setConversationId(event.conversationId);
                savedCallback.current?.(event.conversationId);
              }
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
            error: {
              message: describeError(err),
              retryAfter: err instanceof ChatHttpError ? err.retryAfter : null,
            },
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
    current.current = null;
    setConversationId(null);
    setExchanges([]);
  }, []);

  /** Load a saved chat into the thread. Returns an error message, or null. */
  const open = useCallback(async (id: string): Promise<string | null> => {
    controller.current?.abort();
    setLoading(true);
    try {
      const conversation = await getConversation(id);
      current.current = conversation.id;
      setConversationId(conversation.id);
      setExchanges(toExchanges(conversation.messages));
      return null;
    } catch (err) {
      return err instanceof Error ? err.message : "Could not open the chat.";
    } finally {
      setLoading(false);
    }
  }, []);

  return { exchanges, busy, loading, conversationId, ask, stop, retry, clear, open };
}

function describeError(err: unknown): string {
  if (err instanceof ChatHttpError) return err.message;
  if (err instanceof TypeError) return "Could not reach the GameLore server. Is it running?";
  return err instanceof Error ? err.message : "Something went wrong.";
}
