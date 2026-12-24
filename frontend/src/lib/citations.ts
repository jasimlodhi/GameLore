// Turn the answer's citations ([1], [2][3], [1, 3]) into Markdown links with a
// special "#cite-N" target. The Markdown renderer then draws those links as
// citation chips with a hover popup (see CitationChip).
//
// The backend already cleans gpt-oss's own citation style, and it never sends a
// half-finished "[1" mid-stream, so a simple pattern is enough here.

const CITATION = /\[(\d+(?:\s*,\s*\d+)*)\](?!\()/g;

export const CITE_PREFIX = "#cite-";

export function linkCitations(markdown: string): string {
  return markdown.replace(CITATION, (_match, group: string) =>
    group
      .split(",")
      .map((n) => `[${n.trim()}](${CITE_PREFIX}${n.trim()})`)
      .join(""),
  );
}

/** "#cite-3" -> 3; anything else -> null. */
export function citationNumber(href: string | undefined): number | null {
  if (!href?.startsWith(CITE_PREFIX)) return null;
  const n = Number(href.slice(CITE_PREFIX.length));
  return Number.isInteger(n) && n > 0 ? n : null;
}
