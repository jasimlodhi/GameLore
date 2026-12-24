// @vitest-environment jsdom
// The Codex tab and the entry view against a fake /api/codex.

import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CodexBrowser } from "./CodexBrowser";
import { CodexEntry } from "./CodexEntry";
import { fakeCodexApi, MOONVEIL } from "../test/codexFakes";

let requests: string[];
beforeEach(() => {
  requests = [];
  vi.stubGlobal("fetch", vi.fn(fakeCodexApi(requests)));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Codex tab", () => {
  it("shows categories, filters a list and opens an entry", async () => {
    const user = userEvent.setup();
    const onOpenEntry = vi.fn();
    render(<CodexBrowser activeId={null} onOpenEntry={onOpenEntry} />);

    await user.click(await screen.findByRole("button", { name: /Weapons/ }));
    await screen.findByText("Uchigatana");
    // empty groups get no chip
    expect(screen.queryByRole("button", { name: "Bows & Crossbows" })).toBeNull();

    await user.click(screen.getByRole("button", { name: "Melee" }));
    await waitFor(() =>
      expect(requests).toContain("/api/codex/pages?category=weapons&group=melee"),
    );

    await user.click(await screen.findByRole("button", { name: /Moonveil/ }));
    expect(onOpenEntry).toHaveBeenCalledWith(9267);
  });

  it("searches everything from the category screen", async () => {
    const user = userEvent.setup();
    render(<CodexBrowser activeId={null} onOpenEntry={vi.fn()} />);
    await screen.findByRole("button", { name: /Lore/ });

    await user.type(screen.getByRole("searchbox"), "moonvel");

    await waitFor(() => expect(requests).toContain("/api/codex/pages?q=moonvel"));
    expect(await screen.findByText("Uchigatana")).toBeTruthy();
  });
});

describe("Codex entry", () => {
  it("shows the intro, eight facts until asked, sections and the wiki link", async () => {
    const user = userEvent.setup();
    const onAsk = vi.fn();
    render(<CodexEntry id={9267} backLabel="Back" onBack={vi.fn()} onAsk={onAsk} />);

    expect(await screen.findByRole("heading", { name: "Moonveil" })).toBeTruthy();
    expect(screen.getByText("Moonveil is a katana.")).toBeTruthy();
    const facts = screen.getByRole("region", { name: "Facts" });
    expect(within(facts).queryByText("Fact 9")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Show all 10 facts" }));
    expect(within(facts).getByText("Fact 10")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Acquisition" })).toBeTruthy();
    expect(screen.getByRole("listitem").textContent).toBe("Dropped by the Magma Wyrm.");
    expect(screen.getByRole("link", { name: /Read on the wiki/ }).getAttribute("href")).toBe(
      MOONVEIL.url,
    );
    expect(document.title).toBe("Moonveil · EldenLore");

    await user.click(screen.getByRole("button", { name: "Ask about this" }));
    expect(onAsk).toHaveBeenCalledWith("Moonveil");
  });

  it("says so when the entry doesn't exist", async () => {
    render(<CodexEntry id={1} backLabel="Back" onBack={vi.fn()} onAsk={vi.fn()} />);
    expect((await screen.findByRole("alert")).textContent).toMatch(/doesn't exist/);
  });
});
