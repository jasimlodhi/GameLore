// @vitest-environment jsdom
// The whole app, signed in (auth mocked) against a fake saved-chats API.

import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { fakeCodexApi } from "./test/codexFakes";

vi.mock("./hooks/useAuth", () => ({
  useAuth: () => ({
    user: SIGNED_IN,
    ready: true,
    available: true,
    signIn: vi.fn(),
    signUp: vi.fn(),
    signOut: vi.fn(),
  }),
}));
vi.mock("./lib/supabase", () => ({ authHeaders: async () => ({ Authorization: "Bearer t" }) }));

const SIGNED_IN = { id: "u1", email: "tarnished@example.com" };

let chats: { id: string; title: string; updated_at: string }[];
const requests: string[] = [];

beforeEach(() => {
  chats = [
    { id: "c1", title: "Who is Rennala?", updated_at: "2026-12-24T10:00:00Z" },
    { id: "c2", title: "Moonveil", updated_at: "2026-12-24T09:00:00Z" },
  ];
  requests.length = 0;
  // jsdom lacks these browser APIs.
  window.matchMedia ??= ((query: string) => ({
    matches: false,
    media: query,
    addEventListener() {},
    removeEventListener() {},
  })) as unknown as typeof window.matchMedia;
  HTMLDialogElement.prototype.showModal ??= function () {};
  HTMLDialogElement.prototype.close ??= function () {};

  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const method = init.method ?? "GET";
      if (url.includes("/api/codex/")) return fakeCodexApi([])(url);
      requests.push(`${method} ${url}`);
      const id = url.split("/api/conversations/")[1];
      if (method === "GET" && url.endsWith("/api/conversations")) return json(chats);
      if (method === "PATCH" && id) {
        const chat = chats.find((c) => c.id === id)!;
        chat.title = JSON.parse(init.body as string).title;
        return json(chat);
      }
      if (method === "DELETE" && id) {
        chats = chats.filter((c) => c.id !== id);
        return new Response(null, { status: 204 });
      }
      return new Response("{}", { status: 404 });
    }),
  );
});

afterEach(() => {
  cleanup();
  window.history.replaceState(null, "", "/");
  vi.unstubAllGlobals();
});

function json(body: unknown) {
  return new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
}

async function openSidebar() {
  const user = userEvent.setup();
  render(<App />);
  await user.click(screen.getByRole("button", { name: /open sidebar/i }));
  const sidebar = screen.getByRole("complementary", { name: "Sidebar" });
  await within(sidebar).findByText("Moonveil");
  return { user, sidebar };
}

describe("App with the sidebar, signed in", () => {
  it("renames a saved chat through the API", async () => {
    const { user, sidebar } = await openSidebar();

    await user.click(within(sidebar).getByRole("button", { name: 'Rename "Moonveil"' }));
    const input = within(sidebar).getByRole("textbox", { name: "Chat title" });
    await user.clear(input);
    await user.type(input, "Moonveil katana{Enter}");

    await within(sidebar).findByText("Moonveil katana");
    expect(requests).toContain("PATCH /api/conversations/c2");
  });

  it("deletes a saved chat through the API", async () => {
    const { user, sidebar } = await openSidebar();

    await user.click(within(sidebar).getByRole("button", { name: 'Delete "Moonveil"' }));
    await user.click(within(sidebar).getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(within(sidebar).queryByText("Moonveil")).toBeNull());
    expect(requests).toContain("DELETE /api/conversations/c2");
  });

  it("the same fixed button opens and closes the sidebar", async () => {
    const { user } = await openSidebar();

    await user.click(screen.getByRole("button", { name: "Close sidebar", expanded: true }));

    const sidebar = screen.getByRole("complementary", { hidden: true });
    expect(sidebar.getAttribute("aria-hidden")).toBe("true");
    expect(screen.getByRole("button", { name: /open sidebar/i }).getAttribute("aria-expanded")).toBe(
      "false",
    );
  });

  it("opens a codex entry, then Ask about this fills in the question without sending", async () => {
    const { user, sidebar } = await openSidebar();

    await user.click(within(sidebar).getByRole("tab", { name: "Codex" }));
    await user.click(await within(sidebar).findByRole("button", { name: /Weapons/ }));
    await user.click(await within(sidebar).findByRole("button", { name: /Moonveil/ }));

    expect(await screen.findByRole("heading", { name: "Moonveil" })).toBeTruthy();
    expect(window.location.hash).toBe("#/codex/9267");

    await user.click(screen.getByRole("button", { name: "Ask about this" }));

    await waitFor(() => expect(screen.queryByRole("article")).toBeNull());
    const box = screen.getByRole("textbox", { name: "Ask about Elden Ring" }) as HTMLTextAreaElement;
    expect(box.value).toBe("Tell me about Moonveil.");
    expect(document.activeElement).toBe(box);
    expect(requests.some((r) => r.includes("/api/chat"))).toBe(false);
  });
});
