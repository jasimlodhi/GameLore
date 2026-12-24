// Saved chats (signed-in users): GET/PATCH/DELETE /api/conversations.

import type { Exchange } from "../hooks/useChat";
import { API_BASE_URL } from "./api";
import type { Source } from "./chatStream";
import { authHeaders } from "./supabase";

export interface ConversationSummary {
  id: string;
  title: string;
  updated_at: string;
}

export interface StoredMessage {
  role: "user" | "assistant";
  content: string;
  sources: Source[];
  cited: number[];
  created_at: string | null;
}

export interface ConversationDetail extends ConversationSummary {
  created_at: string;
  messages: StoredMessage[];
}

export class ConversationError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ConversationError";
    this.status = status;
  }
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE_URL}/api/conversations${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(await authHeaders()), ...init.headers },
  });
  if (!response.ok) {
    let message =
      response.status >= 500
        ? "The server is not reachable right now. Try again in a moment."
        : `Request failed (${response.status}).`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      // not JSON
    }
    throw new ConversationError(response.status, message);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export const listConversations = () => call<ConversationSummary[]>("");

export const getConversation = (id: string) =>
  call<ConversationDetail>(`/${encodeURIComponent(id)}`);

export const renameConversation = (id: string, title: string) =>
  call<ConversationSummary>(`/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });

export const deleteConversation = (id: string) =>
  call<void>(`/${encodeURIComponent(id)}`, { method: "DELETE" });

/** Stored messages (user, assistant, user, assistant, ...) -> finished exchanges. */
export function toExchanges(messages: StoredMessage[]): Exchange[] {
  const exchanges: Exchange[] = [];
  for (const message of messages) {
    if (message.role === "user") {
      exchanges.push({
        id: crypto.randomUUID(),
        question: message.content,
        answer: "",
        sources: [],
        cited: [],
        status: "done",
        finishReason: null,
        error: null,
      });
    } else {
      const last = exchanges.at(-1);
      if (!last || last.answer) continue; // an answer without its question: skip
      last.answer = message.content;
      last.sources = message.sources;
      last.cited = message.cited;
      last.finishReason = "stop";
    }
  }
  return exchanges;
}

/** "Today 14:05", "Yesterday", "3 Dec" for the sidebar. */
export function relativeDay(iso: string, now = new Date()): string {
  const date = new Date(iso);
  const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((startOfDay(now) - startOfDay(date)) / 86_400_000);
  if (days <= 0)
    return date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  if (days === 1) return "Yesterday";
  if (days < 7) return date.toLocaleDateString(undefined, { weekday: "long" });
  return date.toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    ...(date.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}),
  });
}
