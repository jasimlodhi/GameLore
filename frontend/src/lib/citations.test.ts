import { describe, expect, it } from "vitest";

import { citationNumber, linkCitations } from "./citations";

describe("linkCitations", () => {
  it("turns single, adjacent and grouped citations into cite links", () => {
    expect(linkCitations("Ranni [1]. Radahn [2][3]. Both [1, 3].")).toBe(
      "Ranni [1](#cite-1). Radahn [2](#cite-2)[3](#cite-3). Both [1](#cite-1)[3](#cite-3).",
    );
  });

  it("leaves real Markdown links and non-numeric brackets alone", () => {
    const text = "See [the wiki](https://eldenring.wiki.gg) and [sic] or [a, b].";

    expect(linkCitations(text)).toBe(text);
  });
});

describe("citationNumber", () => {
  it("reads the number from a cite link and rejects anything else", () => {
    expect(citationNumber("#cite-4")).toBe(4);
    expect(citationNumber("#cite-0")).toBeNull();
    expect(citationNumber("#cite-x")).toBeNull();
    expect(citationNumber("https://example.com")).toBeNull();
    expect(citationNumber(undefined)).toBeNull();
  });
});
