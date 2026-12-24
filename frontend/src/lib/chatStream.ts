// Client for POST /api/chat, which answers with a Server-Sent Events stream.
//
// The browser's EventSource only does GET, so we use fetch() and read the body
// ourselves. Events look like:
//
//   event: token
//   data: {"text": "Hello"}
//   <blank line>
//
// Network chunks can end anywhere (even mid-line), so SseParser keeps the
// unfinished tail of the buffer until the next chunk completes it.

import { API_BASE_URL } from "./api";
import { authHeaders } from "./supabase";

export interface Source {
  n: number;
  title: string;
  section: string;
  url: string;
  similarity: number;
  image?: string | null; // thumbnail on the wiki
  kind?: string | null; // infobox type, e.g. "weapon", "character"
  facts?: [string, string][]; // a few infobox facts (label, value)
}

export type ChatEvent =
  | { type: "sources"; sources: Source[] }
  | { type: "token"; text: string }
  | {
      type: "done";
      cited: number[];
      finishReason: string | null;
      /** Set when the exchange was saved (signed-in users). */
      conversationId: string | null;
    }
  | { type: "error"; message: string; retryAfter: number | null };

export interface RawEvent {
  event: string;
  data: string;
}

export class SseParser {
  private buffer = "";

  /** Add a chunk of text; return every event that is now complete. */
  feed(chunk: string): RawEvent[] {
    this.buffer += chunk.replace(/\r\n?/g, "\n");
    const events: RawEvent[] = [];
    let end: number;
    while ((end = this.buffer.indexOf("\n\n")) !== -1) {
      const block = this.buffer.slice(0, end);
      this.buffer = this.buffer.slice(end + 2);
      const parsed = parseBlock(block);
      if (parsed) events.push(parsed);
    }
    return events;
  }
}

function parseBlock(block: string): RawEvent | null {
  let event = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith(":")) continue; // comment / keep-alive
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    const value = colon === -1 ? "" : line.slice(colon + 1).replace(/^ /, "");
    if (field === "event") event = value;
    else if (field === "data") data.push(value);
  }
  return data.length ? { event, data: data.join("\n") } : null;
}

export function toChatEvent(raw: RawEvent): ChatEvent | null {
  const data = JSON.parse(raw.data);
  switch (raw.event) {
    case "sources":
      return { type: "sources", sources: data as Source[] };
    case "token":
      return { type: "token", text: String(data.text ?? "") };
    case "done":
      return {
        type: "done",
        cited: data.cited ?? [],
        finishReason: data.finish_reason ?? null,
        conversationId: data.conversation_id ?? null,
      };
    case "error":
      return {
        type: "error",
        message: String(data.message ?? "Something went wrong."),
        retryAfter: data.retry_after ?? null,
      };
    default:
      return null; // unknown events are ignored, so the server can add new ones safely
  }
}

/** An HTTP error before the stream started (bad input, rate limit, not configured, DB down). */
export class ChatHttpError extends Error {
  readonly status: number;
  /** Seconds to wait before retrying (from a 429's Retry-After header), if given. */
  readonly retryAfter: number | null;

  constructor(status: number, message: string, retryAfter: number | null = null) {
    super(message);
    this.name = "ChatHttpError";
    this.status = status;
    this.retryAfter = retryAfter;
  }
}

function retryAfterSeconds(response: Response): number | null {
  const value = Number(response.headers.get("Retry-After"));
  return Number.isFinite(value) && value > 0 ? value : null;
}

export async function* streamChat(
  question: string,
  signal?: AbortSignal,
  conversationId: string | null = null,
): AsyncGenerator<ChatEvent> {
  const response = await fetch(`${API_BASE_URL}/api/chat`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
      ...(await authHeaders()), // signed-in users: their answers are saved
    },
    body: JSON.stringify(
      conversationId ? { question, conversation_id: conversationId } : { question },
    ),
    signal,
  });

  if (!response.ok || !response.body) {
    throw new ChatHttpError(
      response.status,
      await errorMessage(response),
      retryAfterSeconds(response),
    );
  }

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  const parser = new SseParser();
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      for (const raw of parser.feed(value)) {
        const event = toChatEvent(raw);
        if (event) yield event;
      }
    }
  } finally {
    reader.releaseLock();
  }
}

async function errorMessage(response: Response): Promise<string> {
  try {
    const body = await response.json();
    // FastAPI: {"detail": "text"} for HTTPException, {"detail": [{msg: ...}]} for validation.
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail) && body.detail[0]?.msg) return String(body.detail[0].msg);
  } catch {
    // not JSON (e.g. a proxy error page)
  }
  // A 5xx with no JSON body comes from a proxy in front of the API (Vite in development,
  // a load balancer or CDN in production): the API itself is down or unreachable.
  if (response.status >= 500) {
    return "The GameLore server is not reachable right now. Try again in a moment.";
  }
  return `The request failed (${response.status}).`;
}
