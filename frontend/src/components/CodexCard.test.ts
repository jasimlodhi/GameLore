import { describe, expect, it } from "vitest";

import type { Source } from "../lib/chatStream";
import { featuredSource } from "./CodexCard";

function source(n: number, extra: Partial<Source> = {}): Source {
  return { n, title: `Page ${n}`, section: "Intro", url: "u", similarity: 0.5, ...extra };
}

describe("featuredSource", () => {
  const sources = [
    source(1), // no image, no facts
    source(2, { image: "https://img/2.png" }),
    source(3, { facts: [["Type", "Katana"]] }),
  ];

  it("prefers the first cited source that has an image or facts", () => {
    expect(featuredSource(sources, [1, 3, 2])?.n).toBe(3);
  });

  it("uses the top retrieved useful source while nothing is cited yet", () => {
    expect(featuredSource(sources, [])?.n).toBe(2);
  });

  it("falls back to any useful source when the cited ones have nothing to show", () => {
    expect(featuredSource(sources, [1])?.n).toBe(2);
  });

  it("returns undefined when no source has an image or facts", () => {
    expect(featuredSource([source(1), source(2)], [1])).toBeUndefined();
  });
});
