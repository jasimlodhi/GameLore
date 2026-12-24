// The codex: browse and read stored wiki pages (GET /api/codex/...). Public, no sign-in.

import { API_BASE_URL } from "./api";

export interface CodexGroup {
  key: string;
  label: string;
  count: number;
}

export interface CodexCategory extends CodexGroup {
  groups: CodexGroup[];
}

export interface PageSummary {
  id: number;
  title: string;
  kind: string | null;
  category: string | null;
  image_url: string | null;
}

export interface PageList {
  items: PageSummary[];
  next_offset: number | null;
}

export interface CodexEntry extends PageSummary {
  url: string;
  license: string;
  is_stub: boolean;
  facts: { label: string; value: string }[];
  sections: { heading: string; level: number; text: string }[];
}

export class CodexError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "CodexError";
    this.status = status;
  }
}

async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/api/codex${path}`, { signal });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new CodexError(0, "The server is not reachable right now. Try again in a moment.");
  }
  if (!response.ok) {
    let message =
      response.status >= 500
        ? "The codex is unavailable right now. Try again in a moment."
        : `Request failed (${response.status}).`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      // not JSON
    }
    throw new CodexError(response.status, message);
  }
  return (await response.json()) as T;
}

export const getCategories = (signal?: AbortSignal) =>
  get<CodexCategory[]>("/categories", signal);

export function listPages(
  query: { category?: string | null; group?: string | null; q?: string; offset?: number },
  signal?: AbortSignal,
): Promise<PageList> {
  const params = new URLSearchParams();
  if (query.category) params.set("category", query.category);
  if (query.category && query.group) params.set("group", query.group);
  if (query.q?.trim()) params.set("q", query.q.trim());
  if (query.offset) params.set("offset", String(query.offset));
  const qs = params.toString();
  return get<PageList>(`/pages${qs ? `?${qs}` : ""}`, signal);
}

export const getEntry = (id: number, signal?: AbortSignal) =>
  get<CodexEntry>(`/pages/${id}`, signal);

// ---- links: an open entry lives in the URL hash (#/codex/123) --------------------------
// A hash route needs no router library and no server rewrite rules (works on S3 as is),
// and the browser's Back button closes the entry.

export function entryIdFromHash(hash: string): number | null {
  const match = /^#\/codex\/(\d{1,12})$/.exec(hash);
  return match ? Number(match[1]) : null;
}

export const entryHash = (id: number) => `#/codex/${id}`;

// ---- page text -> display blocks ---------------------------------------------------------

export type TextBlock = { type: "p"; lines: string[] } | { type: "ul"; items: string[] };

/**
 * Cleaned wiki text -> paragraphs and bullet lists. Blank lines separate blocks; lines that
 * start with "- " are list items (one level, as the cleaner writes them).
 */
export function textBlocks(text: string): TextBlock[] {
  const blocks: TextBlock[] = [];
  for (const chunk of text.split(/\n\s*\n/)) {
    for (const raw of chunk.split("\n")) {
      const line = raw.trim();
      if (!line) continue;
      const last = blocks.at(-1);
      if (/^[-*•] /.test(line)) {
        const item = line.replace(/^[-*•] /, "");
        if (last?.type === "ul") last.items.push(item);
        else blocks.push({ type: "ul", items: [item] });
      } else if (last?.type === "p") {
        last.lines.push(line);
      } else {
        blocks.push({ type: "p", lines: [line] });
      }
    }
    // a blank line ends the current paragraph or list
    blocks.push({ type: "p", lines: [] });
  }
  return blocks.filter((b) => (b.type === "p" ? b.lines.length > 0 : b.items.length > 0));
}

/** The question the "Ask about this" button puts in the message box. */
export const askAbout = (title: string) => `Tell me about ${title}.`;
