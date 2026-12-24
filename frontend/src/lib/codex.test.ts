import { afterEach, describe, expect, it, vi } from "vitest";

import { askAbout, entryHash, entryIdFromHash, listPages, textBlocks } from "./codex";

describe("entry links", () => {
  it("round-trips an id through the hash", () => {
    expect(entryIdFromHash(entryHash(9267))).toBe(9267);
  });

  it("ignores anything else", () => {
    for (const hash of ["", "#", "#/codex/", "#/codex/abc", "#/codex/12/x", "#/chat/1"]) {
      expect(entryIdFromHash(hash)).toBeNull();
    }
  });
});

describe("textBlocks", () => {
  it("splits paragraphs, keeps line breaks and groups bullets", () => {
    const text = "Guaranteed Drop: Gael Tunnel\n- Dropped by the Magma Wyrm.\n- Once.\n\nTwo\nlines";
    expect(textBlocks(text)).toEqual([
      { type: "p", lines: ["Guaranteed Drop: Gael Tunnel"] },
      { type: "ul", items: ["Dropped by the Magma Wyrm.", "Once."] },
      { type: "p", lines: ["Two", "lines"] },
    ]);
  });

  it("a blank line separates two lists and blank text gives nothing", () => {
    expect(textBlocks("- a\n\n- b")).toEqual([
      { type: "ul", items: ["a"] },
      { type: "ul", items: ["b"] },
    ]);
    expect(textBlocks(" \n\n ")).toEqual([]);
  });
});

describe("listPages", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("builds the query string and drops what is not needed", async () => {
    const fetch = vi.fn(
      async (_url: string) => new Response(JSON.stringify({ items: [], next_offset: null })),
    );
    vi.stubGlobal("fetch", fetch);

    await listPages({ category: "weapons", group: "melee", q: " moon ", offset: 60 });
    await listPages({ group: "melee", q: "  " }); // a group without a category is dropped

    expect(fetch.mock.calls.map((c) => c[0])).toEqual([
      "/api/codex/pages?category=weapons&group=melee&q=moon&offset=60",
      "/api/codex/pages",
    ]);
  });

  it("turns API errors into readable messages", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("oops", { status: 502 })));
    await expect(listPages({})).rejects.toThrow("The codex is unavailable right now.");
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("network"); }));
    await expect(listPages({})).rejects.toThrow("The server is not reachable right now.");
  });
});

it("asks about a title", () => {
  expect(askAbout("Moonveil")).toBe("Tell me about Moonveil.");
});
